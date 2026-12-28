"""Writes recorded sessions as a case database, so the agent reads them through the same tools as simulated ones.

The operators recorded only start, end and energy. The OCPP messages here are our conversion of those records, not
messages captured from the chargers. Nothing in a case says how the operator labelled a session.
"""
from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cfi.csms import store
from cfi.csms.rebuild import rebuild
from cfi.real.sources import Record
from cfi.real.weeks import Week
from cfi.sim.messages import Request, iso, meter_value, transaction

COMPLAINT = "Drivers say this charger is unreliable. Please check it."


def case_id(week: Week) -> str:
    return hashlib.sha256(f"real/{week.key}".encode()).hexdigest()[:12]


def _session(record: Record, tx: str) -> list[tuple[datetime, Request]]:
    meter = lambda at, wh: [meter_value(at, {}, wh)]
    return [
        (record.start, transaction("Started", record.start, "Authorized", 0, tx, "Charging", 1,
                                   meter=meter(record.start, 0))),
        (record.end, transaction("Ended", record.end, "ChargingStateChanged", 1, tx, "Idle", 1,
                                 meter=meter(record.end, record.kwh * 1000))),
    ]


def write(path: Path, meta: dict[str, str], stations: list[tuple], messages: list[tuple[datetime, str, Request]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = store.create(path)
    db.executemany("INSERT INTO meta VALUES (?,?)", meta.items())
    db.executemany("INSERT INTO stations VALUES (?,?,?,?,?,?,?)", stations)
    messages.sort(key=lambda m: m[0])
    db.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?,?)", [
        (i, station, iso(at), iso(at), "in", action, json.dumps(payload))
        for i, (at, station, (action, payload)) in enumerate(messages, 1)])
    rebuild(db)
    # No power reading was recorded, so "no reading" must not show as a peak of 0 kW.
    db.execute("UPDATE sessions SET peak_kw = NULL WHERE session_id NOT IN "
               "(SELECT DISTINCT session_id FROM telemetry WHERE measure = 'power_kw')")
    db.commit()
    db.close()


def write_week(week: Week, folder: Path) -> dict[str, Any]:
    """Write one case and return its truth record. Station names are shuffled so their order says nothing."""
    cid = case_id(week)
    rng = random.Random(f"names/{cid}")
    names = [f"CH-{101 + i}" for i in range(1 + len(week.peers))]
    rng.shuffle(names)
    messages = []
    for name, records in zip(names, (week.records, *week.peers)):
        for n, record in enumerate(records):
            tx = hashlib.sha256(f"{cid}/{name}/{n}".encode()).hexdigest()[:16]
            messages += [(at, name, request) for at, request in _session(record, tx)]
    start = datetime.combine(week.monday, datetime.min.time())
    end = start + timedelta(days=7)
    meta = {"case_id": cid, "station_in_question": names[0], "window_start": iso(start), "window_end": iso(end),
            "complaint": COMPLAINT}
    stations = [(name, "-", "-", "-", None, None, 1) for name in sorted(names)]
    write(folder / f"{cid}.db", meta, stations, messages)
    return {"case_id": cid, "station": names[0], "cause": week.label, "source": week.source, "post": week.post,
            "monday": week.monday.isoformat()}
