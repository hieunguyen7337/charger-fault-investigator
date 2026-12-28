from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

from fixtures_mcp import make_db
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from cfi.mcp.db import CaseDB
from cfi.mcp.server import DESCRIPTIONS, build_server

REPO = Path(__file__).resolve().parents[1]

CALLS = [
    ("fleet_overview", {}),
    ("uptime_report", {"station_id": "S1"}),
    ("list_sessions", {"station_id": "S1", "connector_id": 1}),
    ("session_detail", {"session_id": "S1-0000"}),
    ("telemetry_summary", {"station_id": "S1", "measure": "power_kw"}),
    ("compare_with_peers", {"metric": "peak_kw", "group_by": "neighbours_busy"}),
    ("list_events", {"station_id": "S1"}),
    ("search_messages", {"station_id": "S1", "action": "Authorize"}),
    ("submit_diagnosis", {"cause": "no_fault", "confidence": 0.5, "evidence_message_ids": [1], "reasoning": "quiet"}),
]


def session(db: Path, out: Path, calls: list[tuple[str, dict]]) -> list[tuple[bool, str]]:
    async def go():
        async with Client(build_server(db, out)) as client:
            results = [await client.call_tool(name, args) for name, args in calls]
        return [(bool(r.is_error), "".join(c.text for c in r.content)) for r in results]

    return asyncio.run(go())


@pytest.fixture
def case(tmp_path: Path) -> tuple[Path, Path]:
    return make_db(tmp_path / "abc123.db"), tmp_path / "diagnosis.json"


def test_stdio_session_lists_and_calls_every_tool(case):
    db, out = case
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cfi.mcp", "--db", str(db), "--out", str(out)],
        env={"PYTHONPATH": str(REPO)},
        cwd=db.parent,
    )

    async def go():
        async with Client(stdio_client(params)) as client:
            listed = [t.name for t in (await client.list_tools()).tools]
            return listed, [(name, await client.call_tool(name, args)) for name, args in CALLS]

    listed, results = asyncio.run(go())
    assert sorted(listed) == sorted(DESCRIPTIONS) == sorted(name for name, _ in CALLS)
    for name, result in results:
        assert not result.is_error, (name, result.content)
        assert result.content[0].text
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["cause"] == "no_fault" and saved["peers_compared"] == ["S1", "S2", "S3"]


def test_descriptions_and_schemas_name_no_cause(case):
    from cfi import labels

    async def go():
        async with Client(build_server(*case)) as client:
            return (await client.list_tools()).tools

    text = " ".join(f"{t.description} {json.dumps(t.input_schema)}" for t in asyncio.run(go())).lower()
    for term in getattr(labels, "LEAK_TERMS", labels.CAUSES):
        assert term not in text


def test_database_is_read_only(case):
    db, out = case
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    session(db, out, CALLS)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        CaseDB(db).rows("DELETE FROM messages")
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_truth_directory_is_refused(tmp_path):
    folder = tmp_path / "data" / "truth"
    folder.mkdir(parents=True)
    with pytest.raises(ValueError):
        CaseDB(make_db(folder / "x.db"))


def test_second_submission_refused(case):
    db, out = case
    args = {"cause": "no_fault", "confidence": 1, "evidence_message_ids": [], "reasoning": "x"}
    first, second = session(db, out, [("submit_diagnosis", args),
                                      ("submit_diagnosis", {**args, "cause": "cooling_degraded"})])
    assert not first[0] and second[0] and "already submitted" in second[1]
    assert session(db, out, [("submit_diagnosis", args)])[0][0]  # also after a restart
    assert json.loads(out.read_text(encoding="utf-8"))["cause"] == "no_fault"


@pytest.mark.parametrize("change, message", [
    ({"evidence_message_ids": [1, 999999]}, "unknown message ids: 999999"),
    ({"evidence_message_ids": [10**30]}, "unknown message ids"),
    ({"cause": "gremlins"}, "unknown cause"),
    ({"confidence": 1.5}, "between 0 and 1"),
    ({"reasoning": " "}, "reasoning"),
])
def test_bad_submission_refused_and_nothing_saved(case, change, message):
    db, out = case
    args = {"cause": "no_fault", "confidence": 0.5, "evidence_message_ids": [1], "reasoning": "x", **change}
    [(error, text)] = session(db, out, [("submit_diagnosis", args)])
    assert error and message in text
    assert not out.exists()


@pytest.mark.parametrize("name, args, message", [
    ("list_sessions", {"station_id": "nope"}, "unknown station_id"),
    ("list_sessions", {"station": "S1"}, "unknown argument"),
    ("list_sessions", {"limit": 0}, "limit"),
    ("list_sessions", {"start": "yesterday"}, "ISO 8601"),
    ("session_detail", {"session_id": "'; DROP TABLE x;--"}, "unknown session_id"),
    ("telemetry_summary", {"station_id": "S1", "measure": "nope"}, "unknown measure"),
    ("compare_with_peers", {"metric": "power_kw", "group_by": "colour"}, "group_by"),
    ("search_messages", {"message_id": 10**6}, "no message"),
    ("list_events", {"component": "z" * 5000}, "unknown component"),
    ("x" * 5000, {}, "Unknown tool"),
])
def test_bad_arguments_get_short_errors(case, name, args, message):
    [(error, text)] = session(*case, [(name, args)])
    assert error and message in text
    assert len(text.encode()) < 1000


def test_output_stays_under_limit_and_says_what_was_cut(tmp_path):
    db = make_db(tmp_path / "big.db", sessions_per_station=80, payload_pad=9000)
    calls = [
        ("list_sessions", {"limit": 100}), ("search_messages", {"limit": 100}), ("search_messages", {"message_id": 1}),
        ("list_events", {}), ("uptime_report", {"station_id": "S1"}), ("session_detail", {"session_id": "S1-0001"}),
        ("telemetry_summary", {"station_id": "S1", "measure": "power_kw", "bins": 60}),
        ("compare_with_peers", {"metric": "power_kw", "group_by": "hour_of_day"}), ("fleet_overview", {}),
    ]
    results = session(db, tmp_path / "d.json", calls)
    for (name, _), (error, text) in zip(calls, results):
        assert not error, (name, text)
        assert len(text.encode()) <= 4096, name
    assert "not shown, use offset=" in results[0][1] and "not shown, use offset=" in results[1][1]
    assert "characters cut; use payload_offset=" in results[2][1]
