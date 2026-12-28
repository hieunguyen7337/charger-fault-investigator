"""Small hand-made case databases that follow the SQLite contract in DESIGN.md."""
from __future__ import annotations

import json
import sqlite3
import sys
import types
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import cfi.labels  # noqa: F401
except ModuleNotFoundError as exc:
    if exc.name != "cfi.labels":
        raise
    stub = types.ModuleType("cfi.labels")
    stub.CAUSES = (
        "cooling_degraded", "power_module_lost", "ccs_comms_intermittent", "contactor_not_closing",
        "isolation_monitor_false_trip", "connector_temp_sensor_drift", "backend_link_flapping",
        "payment_auth_timeout", "vehicle_side_limit", "site_power_limit", "no_fault",
    )
    sys.modules["cfi.labels"] = stub

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE stations(station_id TEXT PRIMARY KEY, site_id TEXT, model TEXT, firmware TEXT, rated_kw REAL,
  module_count INT, connectors INT);
CREATE TABLE messages(id INTEGER PRIMARY KEY, station_id TEXT, ts TEXT, received_ts TEXT, direction TEXT,
  action TEXT, payload TEXT);
CREATE TABLE status(message_id INT, station_id TEXT, connector_id INT, ts TEXT, status TEXT);
CREATE TABLE sessions(session_id TEXT PRIMARY KEY, station_id TEXT, connector_id INT, vehicle_model TEXT,
  start_ts TEXT, end_ts TEXT, stop_reason TEXT, energy_kwh REAL, peak_kw REAL, soc_start REAL, soc_end REAL,
  first_message_id INT, last_message_id INT);
CREATE TABLE telemetry(message_id INT, station_id TEXT, connector_id INT, session_id TEXT, ts TEXT, measure TEXT,
  value REAL, unit TEXT);
CREATE TABLE events(message_id INT, station_id TEXT, ts TEXT, component TEXT, variable TEXT, value TEXT, severity INT);
"""

T0 = datetime(2026, 3, 2, tzinfo=timezone.utc)


def stamp(minutes: float) -> str:
    return (T0 + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_db(path: Path, fault: str = "none", sessions_per_station: int = 8, payload_pad: int = 0) -> Path:
    """Station S1 is in question. `fault` is none, capped (S1 limited to 3/4 power) or late (S1 messages delayed)."""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO meta VALUES (?,?)", [
            ("case_id", path.stem), ("station_in_question", "S1"), ("window_start", stamp(0)),
            ("window_end", stamp(7 * 1440)), ("complaint", "Charging felt slow.")])
        db.executemany("INSERT INTO stations VALUES (?,?,?,?,?,?,?)",
                       [(s, site, "M1", "1.0", 100.0, 4, 2) for s, site in (("S1", "A"), ("S2", "A"), ("S3", "B"))])
        next_id = 0

        def message(station: str, minute: float, action: str, payload: dict, delay: float = 1) -> int:
            nonlocal next_id
            next_id += 1
            if payload_pad:
                payload = {**payload, "pad": "x" * payload_pad}
            db.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?)",
                       (next_id, station, stamp(minute), stamp(minute + delay / 60), "in", action, json.dumps(payload)))
            return next_id

        for index, station in enumerate(("S1", "S2", "S3")):
            delay = 600 if fault == "late" and station == "S1" else 1
            power = 75.0 if fault == "capped" and station == "S1" else 100.0
            for n in range(sessions_per_station):
                start, connector, sid = 60 + n * 120 + index * 7, 1 + n % 2, f"{station}-{n:04d}"
                auth = message(station, start - 1, "Authorize", {"idToken": {"idToken": sid}}, delay)
                status = message(station, start, "StatusNotification", {"status": "Occupied"}, delay)
                db.execute("INSERT INTO status VALUES (?,?,?,?,?)", (status, station, connector, stamp(start), "Occupied"))
                last = auth
                for step in range(0, 30, 5):
                    last = message(station, start + step, "TransactionEvent", {"seq": step}, delay)
                    for measure, value, unit in (("power_kw", power, "kW"), ("power_requested_kw", 100.0, "kW"),
                                                 ("soc_pct", 20.0 + step, "%"), ("module_temp_c", 40.0, "C")):
                        db.execute("INSERT INTO telemetry VALUES (?,?,?,?,?,?,?,?)",
                                   (last, station, connector, sid, stamp(start + step), measure, value, unit))
                db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (sid, station, connector, "Vole 40", stamp(start), stamp(start + 30), "Local",
                            power / 2, power, 20.0, 45.0, auth, last))
        for minute, value in ((3000, "Faulted"), (3030, "Available")):
            status = message("S1", minute, "StatusNotification", {"status": value})
            db.execute("INSERT INTO status VALUES (?,?,?,?,?)", (status, "S1", 1, stamp(minute), value))
        event = message("S1", 3001, "NotifyEvent", {"component": "Connector"})
        db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?)",
                   (event, "S1", stamp(3001), "Connector", "Problem", "true", 4))
    return path
