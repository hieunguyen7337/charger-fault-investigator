"""The case database schema (DESIGN.md, "SQLite contract")."""

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE stations(station_id TEXT PRIMARY KEY, site_id TEXT, model TEXT, firmware TEXT, rated_kw REAL,
    module_count INT, connectors INT);
CREATE TABLE messages(id INTEGER PRIMARY KEY, station_id TEXT, ts TEXT, received_ts TEXT, direction TEXT,
    action TEXT, payload TEXT);
"""
DERIVED = {
    "status": "CREATE TABLE status(message_id INT, station_id TEXT, connector_id INT, ts TEXT, status TEXT)",
    "sessions": "CREATE TABLE sessions(session_id TEXT PRIMARY KEY, station_id TEXT, connector_id INT, "
                "vehicle_model TEXT, start_ts TEXT, end_ts TEXT, stop_reason TEXT, energy_kwh REAL, peak_kw REAL, "
                "soc_start REAL, soc_end REAL, first_message_id INT, last_message_id INT)",
    "telemetry": "CREATE TABLE telemetry(message_id INT, station_id TEXT, connector_id INT, session_id TEXT, "
                 "ts TEXT, measure TEXT, value REAL, unit TEXT)",
    "events": "CREATE TABLE events(message_id INT, station_id TEXT, ts TEXT, component TEXT, variable TEXT, "
              "value TEXT, severity INT)",
}


def create(path: Path) -> sqlite3.Connection:
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    for statement in DERIVED.values():
        db.execute(statement)
    return db
