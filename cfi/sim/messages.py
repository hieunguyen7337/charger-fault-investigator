"""OCPP 2.0.1 requests as (action, payload) with wire (camelCase) keys.

Actions are named after the ocpp.v201 request classes. Their snake_case dataclasses are not used to build the
payloads: the package's key renaming alone cost more than the whole time budget for a case.
"""

from datetime import datetime
from typing import Any

from ocpp.v201 import call

# (component, variable) a station uses for each reading that has no meter measurand.
READINGS: dict[str, tuple[str, str, str]] = {
    "power_requested_kw": ("ConnectedEV", "PowerRequested", "kW"),
    "module_temp_c": ("ACDCConverter", "Temperature", "Celsius"),
    "connector_temp_c": ("Connector", "Temperature", "Celsius"),
    "ambient_temp_c": ("ChargingStation", "Temperature", "Celsius"),
    "humidity_pct": ("ChargingStation", "Humidity", "Percent"),
}
MEASURANDS = {
    "power_kw": ("Power.Active.Import", "kW"),
    "current_a": ("Current.Import", "A"),
    "voltage_v": ("Voltage", "V"),
    "soc_pct": ("SoC", "Percent"),
}


def iso(when: datetime) -> str:
    return when.isoformat(timespec="milliseconds")[:23] + "Z"


Request = tuple[str, dict[str, Any]]


def meter_value(ts: datetime, values: dict[str, float], energy_wh: float) -> dict[str, Any]:
    sampled: list[dict[str, Any]] = [
        {"value": round(v, 1), "measurand": MEASURANDS[k][0], "unitOfMeasure": {"unit": MEASURANDS[k][1]}}
        for k, v in values.items()
    ]
    sampled.append({"value": round(energy_wh), "measurand": "Energy.Active.Import.Register"})
    return {"timestamp": iso(ts), "sampledValue": sampled}


def event(event_id: int, ts: datetime, component: str, variable: str, value: str, *, unit: str = "",
          evse: int | None = None, tx: str | None = None, alert: bool = False) -> dict[str, Any]:
    comp: dict[str, Any] = {"name": component}
    if evse is not None:
        comp["evse"] = {"id": evse}
    data: dict[str, Any] = {
        "eventId": event_id,
        "timestamp": iso(ts),
        "trigger": "Alerting" if alert else "Periodic",
        "actualValue": value,
        "eventNotificationType": "HardWiredNotification" if alert else "HardWiredMonitor",
        "component": comp,
        "variable": {"name": variable},
    }
    if unit:
        data["techInfo"] = unit
    if tx:
        data["transactionId"] = tx
    return data


def reading(event_id: int, ts: datetime, measure: str, value: float, evse: int | None = None,
            tx: str | None = None) -> dict[str, Any]:
    component, variable, unit = READINGS[measure]
    return event(event_id, ts, component, variable, f"{value:.1f}", unit=unit, evse=evse, tx=tx)


def notify(ts: datetime, seq: int, data: list[dict[str, Any]]) -> Request:
    return call.NotifyEvent.__name__, {"generatedAt": iso(ts), "seqNo": seq, "eventData": data}


def status(ts: datetime, evse: int, value: str) -> Request:
    return call.StatusNotification.__name__, {
        "timestamp": iso(ts), "connectorStatus": value, "evseId": evse, "connectorId": 1}


def _token(token: str) -> dict[str, str]:
    return {"idToken": token, "type": "ISO14443"}


def authorize(token: str) -> Request:
    return call.Authorize.__name__, {"idToken": _token(token)}


def heartbeat() -> Request:
    return call.Heartbeat.__name__, {}


def transaction(kind: str, ts: datetime, trigger: str, seq: int, tx: str, state: str, evse: int,
                *, reason: str | None = None, token: str | None = None,
                meter: list[dict[str, Any]] | None = None) -> Request:
    info = {"transactionId": tx, "chargingState": state}
    if reason:
        info["stoppedReason"] = reason
    payload: dict[str, Any] = {
        "eventType": kind, "timestamp": iso(ts), "triggerReason": trigger, "seqNo": seq,
        "transactionInfo": info, "evse": {"id": evse, "connectorId": 1},
    }
    if meter:
        payload["meterValue"] = meter
    if token:
        payload["idToken"] = _token(token)
    return call.TransactionEvent.__name__, payload


def boot(model: str, firmware: str, serial: str) -> Request:
    return call.BootNotification.__name__, {
        "chargingStation": {"vendorName": "Voltaris", "model": model, "firmwareVersion": firmware,
                            "serialNumber": serial},
        "reason": "PowerUp",
    }
