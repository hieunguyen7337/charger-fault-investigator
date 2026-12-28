"""A virtual fast charger with one hidden problem. It dials in like a real one and answers the same OCPP 2.0.1 requests.

    python -m cfi.live.charger --problem car_link_hung

The names of components and variables are the standard's. The log lines and the problems are ours, not a real maker's.
"""
from __future__ import annotations

import argparse
import asyncio
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

import websockets
from ocpp.routing import after, on
from ocpp.v201 import ChargePoint, call, call_result
from ocpp.v201.datatypes import ChargingStationType

from cfi.sim.messages import iso

PROBLEMS = ("none", "car_link_hung", "contactor_stuck_open")




class VirtualCharger:
    """What stays the same when the connection drops: the hardware and its log."""

    def __init__(self, problem: str = "none", name: str = "CH-900") -> None:
        self.problem, self.name = problem, name
        self.in_service, self.boots = True, 0
        self.lines: list[str] = []
        now = datetime.now(timezone.utc)
        for k in range(12):
            self._session(now - timedelta(minutes=30 * (12 - k)), works=problem == "none" or k < 5)

    def log(self, at: datetime, text: str) -> None:
        self.lines.append(f"{iso(at)} {text}")

    def _session(self, at: datetime, works: bool) -> None:
        step = lambda s, text: self.log(at + timedelta(seconds=s), text)
        step(0, "connector 1: plugged in")
        if not works and self.problem == "car_link_hung":
            step(1, "iso15118: waiting for modem")
            step(21, "iso15118: modem gave no answer in 20 s, buffer count 512 of 512")
            step(22, "session ended before power, 0.00 kWh")
            return
        step(3, "iso15118: link up, car asks for 400 V")
        step(8, "insulation check passed")
        step(11, "contactor: close command")
        if not works and self.problem == "contactor_stuck_open":
            step(12, "contactor: feedback still open 1000 ms after close command")
            step(13, "contactor: retry failed")
            step(14, "session ended before power, 0.00 kWh")
            return
        step(11, "contactor: feedback closed after 40 ms")
        step(1500, "session ended by car, 28.40 kWh")

    def variables(self) -> dict[str, str]:
        hung, stuck = self.problem == "car_link_hung", self.problem == "contactor_stuck_open"
        return {
            "ChargingStation.AvailabilityState": "Available" if self.in_service else "Unavailable",  # as in the field: looks fine
            "ISO15118Ctrlr.Active": "false" if hung else "true",
            "ISO15118Ctrlr.Problem": "false",
            "PowerContactor.Active": "false",
            "PowerContactor.Tripped": "false",
            "PowerContactor.Problem": "true" if stuck else "false",
            "TemperatureSensor.Temperature": "31.0",
            "Controller.FirmwareVersion": "1.4.2",
        }

    def restart(self) -> None:
        self.boots += 1
        self.log(datetime.now(timezone.utc), "restarted on request")
        if self.problem == "car_link_hung":  # a hung program comes back with a restart, a stuck part does not
            self.problem = "none"
            self.log(datetime.now(timezone.utc), "iso15118: modem ready")

    async def run(self, url: str, pause: float = 1.0) -> None:
        """Dials in until it is stopped, as a charger does."""
        while True:
            try:
                async with websockets.connect(f"{url}/{self.name}", subprotocols=["ocpp2.0.1"]) as ws:
                    line = _Line(self, ws)
                    reading = asyncio.create_task(line.start())
                    try:
                        await line.call(call.BootNotification(reason="RemoteReset" if self.boots else "PowerUp",
                                        charging_station=ChargingStationType(vendor_name="Virtual", model="V-150", firmware_version="1.4.2")))
                        done, _ = await asyncio.wait({reading, asyncio.create_task(line.leaving.wait())}, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        reading.cancel()
                    if line.leaving.is_set():
                        self.restart()
            except (OSError, websockets.WebSocketException, asyncio.TimeoutError):
                pass
            await asyncio.sleep(pause)


class _Line(ChargePoint):
    def __init__(self, body: VirtualCharger, ws: Any) -> None:
        super().__init__(body.name, ws)
        self.body = body
        self.leaving = asyncio.Event()

    @on("GetVariables")
    def get_variables(self, get_variable_data: list[dict], **_: Any) -> Any:
        known, out = self.body.variables(), []
        parts = {k.split(".")[0] for k in known}
        for item in get_variable_data:
            name = f"{item['component']['name']}.{item['variable']['name']}"
            answer = {"component": item["component"], "variable": item["variable"]}
            if name in known:
                answer |= {"attribute_status": "Accepted", "attribute_value": known[name]}
            else:
                answer["attribute_status"] = "UnknownVariable" if item["component"]["name"] in parts else "UnknownComponent"
            out.append(answer)
        return call_result.GetVariables(get_variable_result=out)

    @on("TriggerMessage")
    def trigger(self, requested_message: str, **_: Any) -> Any:
        return call_result.TriggerMessage(status="Accepted" if requested_message == "StatusNotification" else "NotImplemented")

    @after("TriggerMessage")
    async def triggered(self, requested_message: str, **_: Any) -> None:
        if requested_message == "StatusNotification":
            await self.call(call.StatusNotification(timestamp=iso(datetime.now(timezone.utc)), evse_id=1, connector_id=1,
                                                    connector_status="Available" if self.body.in_service else "Unavailable"))

    @on("GetLog")
    def get_log(self, **_: Any) -> Any:
        return call_result.GetLog(status="Accepted", filename="diagnostics.txt")

    @after("GetLog")
    async def upload(self, log: dict, request_id: int, **_: Any) -> None:
        request = urllib.request.Request(log["remote_location"], "\n".join(self.body.lines).encode(), method="PUT")
        try:
            await asyncio.to_thread(lambda: urllib.request.urlopen(request, timeout=10).close())
            status = "Uploaded"
        except OSError:
            status = "UploadFailure"
        await self.call(call.LogStatusNotification(status=status, request_id=request_id))

    @on("Reset")
    def reset(self, **_: Any) -> Any:
        return call_result.Reset(status="Accepted")

    @after("Reset")
    async def leave(self, **_: Any) -> None:
        self.leaving.set()

    @on("UnlockConnector")
    def unlock(self, **_: Any) -> Any:
        return call_result.UnlockConnector(status="Unlocked")

    @on("ChangeAvailability")
    def availability(self, operational_status: str, **_: Any) -> Any:
        self.body.in_service = operational_status == "Operative"
        return call_result.ChangeAvailability(status="Accepted")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.live.charger")
    parser.add_argument("--url", default="ws://127.0.0.1:9201")
    parser.add_argument("--problem", choices=PROBLEMS, default="none")
    args = parser.parse_args()
    try:
        asyncio.run(VirtualCharger(args.problem).run(args.url))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
