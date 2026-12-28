"""Derives status, sessions, telemetry and events from `messages` alone."""

import json
import sqlite3
import sys
from typing import Any

from cfi.csms.store import DERIVED
from cfi.sim.messages import MEASURANDS, READINGS

MEASURE_BY_MEASURAND = {name: (measure, unit) for measure, (name, unit) in MEASURANDS.items()}
MEASURE_BY_VARIABLE = {(c, v): (measure, unit) for measure, (c, v, unit) in READINGS.items()}
# eventData has no severity in OCPP 2.0.1, so it is read off the trigger (0 is the most severe).
SEVERITY = {"Alerting": 4, "Periodic": 8, "Delta": 8}


def rebuild(db: sqlite3.Connection) -> None:
    for table, statement in DERIVED.items():
        db.execute(f"DROP TABLE IF EXISTS {table}")
        db.execute(statement)
    status: list[tuple] = []
    telemetry: list[tuple] = []
    events: list[tuple] = []
    sessions: dict[str, dict[str, Any]] = {}
    rows = db.execute("SELECT id, station_id, action, payload FROM messages WHERE direction='in' ORDER BY id")
    for mid, station, action, text in rows:
        p = json.loads(text)
        if action == "StatusNotification":
            status.append((mid, station, p["evseId"], p["timestamp"], p["connectorStatus"]))
        elif action == "TransactionEvent":
            _transaction(sessions, telemetry, mid, station, p)
        elif action == "NotifyEvent":
            for e in p["eventData"]:
                component, variable = e["component"]["name"], e["variable"]["name"]
                connector = e["component"].get("evse", {}).get("id")
                tx = e.get("transactionId")
                reading = MEASURE_BY_VARIABLE.get((component, variable))
                if reading:
                    telemetry.append((mid, station, connector, tx, e["timestamp"], reading[0],
                                      float(e["actualValue"]), reading[1]))
                    continue
                events.append((mid, station, e["timestamp"], component, variable, e["actualValue"],
                               SEVERITY.get(e["trigger"])))
                if (component, variable) == ("ConnectedEV", "Model") and tx in sessions:
                    sessions[tx]["vehicle_model"] = e["actualValue"]
                    sessions[tx]["last_message_id"] = max(sessions[tx]["last_message_id"], mid)
    db.executemany("INSERT INTO status VALUES (?,?,?,?,?)", status)
    db.executemany("INSERT INTO telemetry VALUES (?,?,?,?,?,?,?,?)", telemetry)
    db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?)", events)
    columns = [c[1] for c in db.execute("PRAGMA table_info(sessions)")]
    db.executemany(f"INSERT INTO sessions VALUES ({','.join('?' * len(columns))})",
                   [tuple(s[c] for c in columns) for s in sessions.values()])
    db.commit()


def _transaction(sessions: dict, telemetry: list, mid: int, station: str, p: dict) -> None:
    info = p["transactionInfo"]
    tx = info["transactionId"]
    connector = p["evse"]["id"]
    s = sessions.get(tx)
    if s is None:
        s = sessions[tx] = dict(
            session_id=tx, station_id=station, connector_id=connector, vehicle_model=None, start_ts=p["timestamp"],
            end_ts=None, stop_reason=None, energy_kwh=0.0, peak_kw=0.0, soc_start=None, soc_end=None,
            first_message_id=mid, last_message_id=mid)
    s["last_message_id"] = mid
    if p["eventType"] == "Ended":
        s["end_ts"], s["stop_reason"] = p["timestamp"], info.get("stoppedReason")
    for mv in p.get("meterValue", []):
        for sample in mv["sampledValue"]:
            value = float(sample["value"])
            if sample["measurand"] == "Energy.Active.Import.Register":
                s["energy_kwh"] = max(s["energy_kwh"], round(value / 1000, 3))
                continue
            measure, unit = MEASURE_BY_MEASURAND[sample["measurand"]]
            telemetry.append((mid, station, connector, tx, mv["timestamp"], measure, value, unit))
            if measure == "power_kw":
                s["peak_kw"] = max(s["peak_kw"], value)
            elif measure == "soc_pct":
                if s["soc_start"] is None:
                    s["soc_start"] = value
                s["soc_end"] = value


def main() -> None:
    db = sqlite3.connect(sys.argv[1])
    rebuild(db)
    db.close()


if __name__ == "__main__":
    main()
