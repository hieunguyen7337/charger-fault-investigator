"""The central system side of one live charger. A charger dials in; this class reads from it and, once a person has agreed, changes it.

Reads use GetVariables, TriggerMessage and GetLog. Changes use Reset, UnlockConnector and ChangeAvailability. All are OCPP 2.0.1
messages, checked against the standard's own schemas by the `ocpp` package, so a real 2.0.1 charger answers the same questions.
"""
from __future__ import annotations

import asyncio
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import websockets
from ocpp.routing import on
from ocpp.v201 import ChargePoint, call, call_result
from ocpp.v201.datatypes import (ComponentType, EVSEType, GetVariableDataType, LogParametersType, VariableType)

from cfi.sim.messages import iso

# action a model may propose: the message that would be sent
ACTIONS = {
    "reset_when_idle": lambda: call.Reset(type="OnIdle"),
    "reset_now": lambda: call.Reset(type="Immediate"),
    "unlock_connector": lambda: call.UnlockConnector(evse_id=1, connector_id=1),
    "take_out_of_service": lambda: call.ChangeAvailability(operational_status="Inoperative"),
    "put_back_in_service": lambda: call.ChangeAvailability(operational_status="Operative"),
}
APPROVAL_LIFE_S = 600  # an approval is for the charger as it was when the person looked
MAX_LOG_BYTES = 1_000_000
CALL_TIMEOUT_S = 10


class NotConnected(RuntimeError):
    pass


class Proposals:
    """Kept in a file, because the person approves from another terminal (`python -m cfi.live.approve`)."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY, charger TEXT, action TEXT, reason TEXT, "
                        "state TEXT DEFAULT 'waiting', decided REAL, answer TEXT)")

    def add(self, charger: str, action: str, reason: str) -> int:
        return self.db.execute("INSERT INTO proposals (charger, action, reason) VALUES (?,?,?)", (charger, action, reason)).lastrowid

    def get(self, number: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM proposals WHERE id = ?", (number,)).fetchone()

    def waiting(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM proposals WHERE state = 'waiting' ORDER BY id").fetchall()

    def decide(self, number: int, yes: bool) -> bool:
        return self.db.execute("UPDATE proposals SET state = ?, decided = ? WHERE id = ? AND state = 'waiting'",
                               ("approved" if yes else "refused", time.time(), number)).rowcount == 1

    def take(self, number: int) -> bool:
        """True once only, and only for a fresh approval, so one approval can never send two messages."""
        self.db.execute("UPDATE proposals SET state = 'expired' WHERE id = ? AND state = 'approved' AND decided < ?",
                        (number, time.time() - APPROVAL_LIFE_S))
        return self.db.execute("UPDATE proposals SET state = 'sent' WHERE id = ? AND state = 'approved'", (number,)).rowcount == 1

    def finish(self, number: int, answer: str) -> None:
        self.db.execute("UPDATE proposals SET state = 'done', answer = ? WHERE id = ?", (answer, number))


class Link(ChargePoint):
    """One charger's connection."""

    def __init__(self, name: str, ws: Any, desk: "Desk") -> None:
        super().__init__(name, ws, response_timeout=CALL_TIMEOUT_S)
        self.desk = desk

    def _note(self, action: str, **payload: Any) -> None:
        self.desk.heard.append({"at": iso(datetime.now(timezone.utc)), "action": action, **payload})
        del self.desk.heard[:-200]
        self.desk.news.set()

    @on("BootNotification")
    def boot(self, charging_station: dict, reason: str, **_: Any) -> Any:
        self.desk.about = charging_station
        self._note("BootNotification", reason=reason)
        return call_result.BootNotification(current_time=iso(datetime.now(timezone.utc)), interval=300, status="Accepted")

    @on("StatusNotification")
    def status(self, **payload: Any) -> Any:
        self._note("StatusNotification", **payload)
        return call_result.StatusNotification()

    @on("LogStatusNotification")
    def log_status(self, **payload: Any) -> Any:
        self._note("LogStatusNotification", **payload)
        return call_result.LogStatusNotification()

    @on("Heartbeat")
    def heartbeat(self) -> Any:
        return call_result.Heartbeat(current_time=iso(datetime.now(timezone.utc)))

    @on("NotifyEvent")
    def event(self, **payload: Any) -> Any:
        self._note("NotifyEvent", event_data=payload.get("event_data"))
        return call_result.NotifyEvent()


class Desk:
    def __init__(self, store: Path, port: int = 0) -> None:
        self.proposals = Proposals(store)
        self.port = port
        self.link: Link | None = None
        self.about: dict[str, Any] = {}
        self.heard: list[dict[str, Any]] = []
        self.news = asyncio.Event()
        self.logs: dict[int, bytes] = {}
        self.log_port = 0
        self.requests = 0

    @asynccontextmanager
    async def running(self) -> AsyncIterator["Desk"]:
        uploads = await asyncio.start_server(self._receive_log, "127.0.0.1", 0)
        self.log_port = uploads.sockets[0].getsockname()[1]
        async with uploads, websockets.serve(self._charger, "127.0.0.1", self.port, subprotocols=["ocpp2.0.1"]) as server:
            self.port = server.sockets[0].getsockname()[1]
            yield self

    async def _charger(self, ws: Any) -> None:
        if self.link is not None:  # one charger at a time; a second one must not take over the first one's approvals
            await ws.close(1008, "busy")
            return
        self.link = Link(ws.request.path.rstrip("/").rsplit("/", 1)[-1], ws, self)
        try:
            await self.link.start()
        except websockets.ConnectionClosed:
            pass
        finally:
            self.link = None

    async def _receive_log(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Takes one HTTP PUT of /log/<request id>, the only thing a charger may upload."""
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
            first, *lines = head.split("\r\n")
            size = next((int(x.split(":")[1]) for x in lines if x.lower().startswith("content-length:")), 0)
            number = int(first.split(" ")[1].rsplit("/", 1)[-1])
            good = first.startswith("PUT /log/") and number == self.requests and size <= MAX_LOG_BYTES
            if good:
                self.logs[number] = await reader.readexactly(size)
                self.news.set()
            writer.write(b"HTTP/1.1 %s\r\nContent-Length: 0\r\nConnection: close\r\n\r\n" % (b"201 Created" if good else b"403 Forbidden"))
            await writer.drain()
        except (ValueError, IndexError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()

    async def ask(self, message: Any) -> Any:
        if self.link is None:
            raise NotConnected("no charger is connected right now; it may be restarting")
        return await self.link.call(message, suppress=False)

    async def _until(self, ready: Any, seconds: float) -> bool:
        limit = time.monotonic() + seconds
        while not ready():
            self.news.clear()
            try:
                await asyncio.wait_for(self.news.wait(), max(0.01, min(1.0, limit - time.monotonic())))
            except asyncio.TimeoutError:
                if time.monotonic() >= limit:
                    return False
        return True

    async def status(self) -> list[dict[str, Any]]:
        before = len(self.heard) and self.heard[-1]
        await self.ask(call.TriggerMessage(requested_message="StatusNotification", evse=EVSEType(id=1, connector_id=1)))
        await self._until(lambda: self.heard and self.heard[-1] is not before, CALL_TIMEOUT_S)
        return [m for m in self.heard if m["action"] in ("BootNotification", "StatusNotification", "NotifyEvent")][-10:]

    async def variables(self, names: list[str]) -> dict[str, str]:
        wanted = [n.split(".", 1) for n in names]
        got = await self.ask(call.GetVariables(get_variable_data=[
            GetVariableDataType(component=ComponentType(name=c), variable=VariableType(name=v)) for c, v in wanted]))
        return {f"{r['component']['name']}.{r['variable']['name']}": r.get("attribute_value", r["attribute_status"])
                for r in got.get_variable_result}

    async def log(self) -> str:
        self.requests += 1
        number = self.requests
        answer = await self.ask(call.GetLog(log=LogParametersType(remote_location=f"http://127.0.0.1:{self.log_port}/log/{number}"),
                                            log_type="DiagnosticsLog", request_id=number))
        if answer.status == "Rejected":
            return "the charger refused to send its log"
        if not await self._until(lambda: number in self.logs, 20):
            return "the charger accepted, but no log arrived"
        return self.logs.pop(number).decode("utf-8", "replace")

    async def outcome(self, number: int, wait_s: float) -> str:
        """Sends the action if a person has approved it. Otherwise says where it stands."""
        limit = time.monotonic() + wait_s
        while True:
            row = self.proposals.get(number)
            if row is None:
                return f"there is no proposal {number}"
            if row["state"] == "approved" and self.link is None:
                raise NotConnected("approved, but no charger is connected right now; ask again shortly")
            if row["state"] == "approved" and row["charger"] != self.link.id:
                return "not sent: another charger is connected now than the one the person approved this for"
            if self.proposals.take(number):
                try:
                    got = await self.ask(ACTIONS[row["action"]]())
                    answer = f"sent; the charger answered {got.status}"
                except Exception as exc:  # sent or not is unknown, so never send it again by itself
                    answer = f"no clear answer from the charger ({type(exc).__name__}); check its status before proposing again"
                self.proposals.finish(number, answer)
                return answer
            state = self.proposals.get(number)["state"]
            if state != "waiting" or time.monotonic() >= limit:
                return row["answer"] or {"waiting": "still waiting for a person", "refused": "a person refused this action",
                                         "expired": "the approval is too old; propose again"}.get(state, state)
            await asyncio.sleep(0.2)
