import json
import shutil
import sqlite3

import pytest
from ocpp.messages import MessageType, get_validator

from cfi import cases
from cfi.csms import rebuild
from cfi.csms.server import validator

# DESIGN.md, "SQLite contract".
CONTRACT = {
    "meta": "key value",
    "stations": "station_id site_id model firmware rated_kw module_count connectors",
    "messages": "id station_id ts received_ts direction action payload",
    "status": "message_id station_id connector_id ts status",
    "sessions": "session_id station_id connector_id vehicle_model start_ts end_ts stop_reason energy_kwh peak_kw "
                "soc_start soc_end first_message_id last_message_id",
    "telemetry": "message_id station_id connector_id session_id ts measure value unit",
    "events": "message_id station_id ts component variable value severity",
}
MEASURES = {"power_kw", "power_requested_kw", "voltage_v", "current_a", "soc_pct", "module_temp_c",
            "connector_temp_c", "ambient_temp_c", "humidity_pct"}


@pytest.fixture(scope="module")
def path(tmp_path_factory):
    root = tmp_path_factory.mktemp("csms")
    record = cases.build_case("dev", "backend_link_flapping", 1, root)
    return root / "cases" / "dev" / f"{record['case_id']}.db"


def test_schema_matches_design(path):
    db = sqlite3.connect(path)
    tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    assert sorted(tables) == sorted(CONTRACT)
    for table, columns in CONTRACT.items():
        assert [r[1] for r in db.execute(f"PRAGMA table_info({table})")] == columns.split()
    assert {r[0] for r in db.execute("SELECT DISTINCT measure FROM telemetry")} == MEASURES
    bad = db.execute("SELECT COUNT(*) FROM messages WHERE ts NOT LIKE '%Z' OR received_ts NOT LIKE '%Z'").fetchone()
    assert bad == (0,)
    db.close()


def test_every_stored_message_is_schema_valid_in_full(path):
    db = sqlite3.connect(path)
    for direction, action, payload in db.execute("SELECT direction, action, payload FROM messages"):
        kind = MessageType.Call if direction == "in" else MessageType.CallResult
        validator(kind, action).validate(json.loads(payload))
    db.close()


def test_inlined_validator_agrees_with_the_package():
    bad = {"timestamp": "2026-01-01T00:00:00Z", "connectorStatus": "Sleeping", "evseId": 1, "connectorId": 1}
    for check in (validator(MessageType.Call, "StatusNotification"),
                  get_validator(MessageType.Call, "StatusNotification", "2.0.1")):
        assert not check.is_valid(bad)
        assert check.is_valid({**bad, "connectorStatus": "Available"})


def test_rebuild_gives_identical_rows(path, tmp_path):
    copy = tmp_path / "copy.db"
    shutil.copy(path, copy)
    db = sqlite3.connect(copy)
    before = {t: db.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall() for t in CONTRACT}
    for table in ("status", "sessions", "telemetry", "events"):
        db.execute(f"DELETE FROM {table}")
    db.commit()
    rebuild.rebuild(db)
    after = {t: db.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall() for t in CONTRACT}
    db.close()
    assert after == before
    assert all(before[t] for t in CONTRACT)


def test_derived_rows_cite_messages(path):
    db = sqlite3.connect(path)
    for table, column in (("status", "message_id"), ("telemetry", "message_id"), ("events", "message_id"),
                          ("sessions", "first_message_id"), ("sessions", "last_message_id")):
        missing = db.execute(f"SELECT COUNT(*) FROM {table} t LEFT JOIN messages m ON m.id=t.{column} "
                             "AND m.station_id=t.station_id WHERE m.id IS NULL").fetchone()
        assert missing == (0,), (table, column)
    db.close()
