"""Builds and checks case databases.

    python -m cfi.cases build --split dev [--per-cause N] [--jobs N]
    python -m cfi.cases check --split dev
"""

import argparse
import asyncio
import hashlib
import json
import random
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from cfi.csms import store
from cfi.csms.rebuild import rebuild
from cfi.csms.server import serving
from cfi.labels import CAUSES, LEAK_TERMS
from cfi.sim.faults import visible
from cfi.sim.messages import iso
from cfi.sim.transport import InFlight, replay
from cfi.sim.world import END_MIN, Outgoing, World, simulate

DATA = Path(__file__).resolve().parent.parent / "data"
PER_CAUSE = {"dev": 8, "test": 6}
MIN_UPTIME = 97.0
MAX_REDRAWS = 50

# Complaints are in a driver's or host's words; each phrase is shared by several causes.
SLOW = ("Charging here felt much slower than it should.", "I only got a fraction of the speed I expected.")
FAILED = ("I couldn't get a charge out of this unit.", "It stopped on me and my car was nowhere near done.")
GENERAL = ("Something is off with this charger, please take a look.",
           "Drivers keep telling us this one is unreliable.")
POOLS = {
    "cooling_degraded": SLOW, "power_module_lost": SLOW, "connector_temp_sensor_drift": SLOW,
    "vehicle_side_limit": SLOW, "site_power_limit": SLOW, "ccs_comms_intermittent": FAILED,
    "contactor_not_closing": FAILED, "isolation_monitor_false_trip": FAILED, "payment_auth_timeout": FAILED,
    "backend_link_flapping": SLOW + FAILED, "no_fault": SLOW + FAILED,
}


def seed_for(split: str, cause: str, index: int) -> str:
    return f"{split}:{CAUSES.index(cause)}:{index}"


def case_id_for(split: str, cause: str, index: int) -> str:
    return hashlib.sha256(f"case/{seed_for(split, cause, index)}".encode()).hexdigest()[:12]


def draw_case(split: str, cause: str, index: int) -> tuple[World, list[Outgoing], int]:
    """The first draw whose fault is visible, its messages in arrival order, and how many draws were passed over.

    Sub-seed 0 is the case's own seed; the next ones append their number to it.
    """
    seed = seed_for(split, cause, index)
    for redraws in range(MAX_REDRAWS + 1):
        world, items = simulate(f"{seed}/{redraws}" if redraws else seed, split, cause)
        if visible(cause, world.effects):
            return world, items, redraws
    raise RuntimeError(f"{seed}: still below the floor after {MAX_REDRAWS} redraws, last effects {world.effects}")


def build_case(split: str, cause: str, index: int, root: Path = DATA) -> dict[str, Any]:
    """Write one case database and return its truth record."""
    seed, case_id = seed_for(split, cause, index), case_id_for(split, cause, index)
    world, items, redraws = draw_case(split, cause, index)

    folder = root / "cases" / split
    folder.mkdir(parents=True, exist_ok=True)
    db = store.create(folder / f"{case_id}.db")
    db.execute("PRAGMA synchronous=OFF")
    pool = POOLS[cause] + GENERAL
    meta = {
        "case_id": case_id,
        "station_in_question": world.target.station_id,
        "window_start": iso(world.when(0)),
        "window_end": iso(world.when(END_MIN)),
        "complaint": random.Random(f"{seed}/complaint").choice(pool),
    }
    db.executemany("INSERT INTO meta VALUES (?,?)", meta.items())
    db.executemany("INSERT INTO stations VALUES (?,?,?,?,?,?,?)", [
        (s.station_id, s.site, s.model, s.firmware, s.rated_kw, s.modules, len(s.connectors))
        for s in world.stations])

    async def run() -> None:
        in_flight: dict[str, InFlight] = {}
        async with serving(db, in_flight) as url:
            await replay(url, items, in_flight)

    # The selector loop is quicker than the Windows default for many small messages.
    asyncio.run(run(), loop_factory=asyncio.SelectorEventLoop)
    db.commit()
    rebuild(db)
    db.close()
    return truth_record(case_id, world, redraws)


def truth_record(case_id: str, world: World, redraws: int) -> dict[str, Any]:
    fault = world.fault
    record: dict[str, Any] = {"case_id": case_id, "station": world.target.station_id, "cause": fault.cause,
                              "windows": [], "parameters": {}, "effects": world.effects, "redraws": redraws}
    if fault.cause == "no_fault":
        return record
    record["windows"] = [[iso(world.when(fault.onset_min)), iso(world.when(END_MIN))]]
    params: dict[str, Any] = dict(fault.params, onset_day=round(fault.onset_min / 1440, 2))
    if fault.cause in ("ccs_comms_intermittent", "contactor_not_closing", "connector_temp_sensor_drift"):
        params["connector_id"] = fault.connector
    if fault.cause == "vehicle_side_limit":
        params["vehicle_model"] = fault.vehicle
    if fault.cause == "power_module_lost":
        params["modules"] = world.target.modules
    if fault.cause == "site_power_limit":
        params["site_id"] = world.target.site
    record["parameters"] = params
    return record


def _build_one(args: tuple[str, str, int, str]) -> tuple[dict[str, Any], float]:
    split, cause, index, root = args
    began = time.perf_counter()
    record = build_case(split, cause, index, Path(root))
    return record, time.perf_counter() - began


def work_causes() -> tuple[str, ...]:
    return CAUSES


def build(split: str, per_cause: int, jobs: int, root: Path = DATA) -> list[dict[str, Any]]:
    for old in (root / "cases" / split).glob("*.db"):
        old.unlink()
    work = [(split, cause, i, str(root)) for cause in work_causes() for i in range(per_cause)]
    # Built in case-id order, so neither file times nor the truth file group cases by cause.
    work.sort(key=lambda w: case_id_for(w[0], w[1], w[2]))
    if jobs > 1:
        with ProcessPoolExecutor(jobs) as pool:
            done = list(pool.map(_build_one, work))
    else:
        done = [_build_one(w) for w in work]
    records = [r for r, _ in done]
    truth = root / "truth" / f"{split}.jsonl"
    truth.parent.mkdir(parents=True, exist_ok=True)
    truth.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    seconds = [s for _, s in done]
    print(f"built {len(records)} cases; seconds per case: max {max(seconds):.1f}, "
          f"mean {sum(seconds) / len(seconds):.1f}")
    return records


def uptime(db: sqlite3.Connection, station: str) -> float:
    """Percent of the window in which no connector of the station reports Faulted or Unavailable."""
    meta = dict(db.execute("SELECT key, value FROM meta"))
    parse = datetime.fromisoformat
    start, end = parse(meta["window_start"]), parse(meta["window_end"])
    down: set[int] = set()
    since: dict[int, datetime] = {}
    spans = []
    for connector, ts, value in db.execute(
            "SELECT connector_id, ts, status FROM status WHERE station_id=? ORDER BY ts, message_id", (station,)):
        if value in ("Faulted", "Unavailable"):
            if not down:
                since[0] = parse(ts)
            down.add(connector)
        elif connector in down:
            down.discard(connector)
            if not down:
                spans.append((parse(ts) - since[0]).total_seconds())
    if down:
        spans.append((end - since[0]).total_seconds())
    return 100 * (1 - sum(spans) / (end - start).total_seconds())


def leaks(db: sqlite3.Connection) -> list[str]:
    text = "\n".join(db.iterdump()).lower()
    return [term for term in LEAK_TERMS if term in text]


def check(split: str, root: Path = DATA) -> bool:
    paths = sorted((root / "cases" / split).glob("*.db"))
    ok = bool(paths)
    print("case_id       messages sessions uptime% size_MB leaks")
    for path in paths:
        db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        station = db.execute("SELECT value FROM meta WHERE key='station_in_question'").fetchone()[0]
        count = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        sessions = db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        up, found = uptime(db, station), leaks(db)
        size = path.stat().st_size / 1e6
        db.close()
        ok = ok and up >= MIN_UPTIME and not found and size < 25
        print(f"{path.stem} {count:8d} {sessions:8d} {up:7.2f} {size:7.1f} {','.join(found) or 'none'}")
    print(f"{len(paths)} cases: {'OK' if ok else 'FAILED'}")
    return ok


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.cases")
    parser.add_argument("command", choices=("build", "check"))
    parser.add_argument("--split", choices=tuple(PER_CAUSE), required=True)
    parser.add_argument("--per-cause", type=int)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--root", type=Path, default=DATA)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.command == "build":
        build(args.split, args.per_cause or PER_CAUSE[args.split], args.jobs, root)
    elif not check(args.split, root):
        sys.exit(1)


if __name__ == "__main__":
    main()
