"""Minute readings from a real 172.5 kW station (EPFL-DESL, MIT licence), as measured and with one fault added.

There is one station, so five other weeks of the same station stand in for its peers. The added fault is a lost
power module: from its onset the station never delivers more than (N-1)/N of its rating, shared between its plugs.
"""
from __future__ import annotations

import csv
import hashlib
import random
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from cfi.real.casefile import COMPLAINT, write
from cfi.real.sources import RAW
from cfi.sim.messages import iso, meter_value, notify, reading, transaction
from cfi.sim.physics import share

RATED_KW, MODULES = 172.5, 6  # the module count is not published; six is an assumption, see the plan
FILES = (RAW / "epfl" / "Measurement.csv", RAW / "epfl" / "Measurement2.csv")
MIN_SESSIONS, PEERS = 30, 5
MIN_SHORT = 20  # minutes the added fault must really cut by a tenth, or the week gets no faulty case
YEARS = {"dev": 2022, "test": 2023}


@dataclass(frozen=True)
class Minute:
    at: datetime
    plug: int
    session: str
    kw: float
    asked_kw: float
    set_kw: float
    soc: float


def when(serial: str) -> datetime:
    """The spreadsheet's day number, to the minute."""
    return datetime(1899, 12, 30) + timedelta(minutes=round(float(serial) * 1440))


def load(files: tuple[Path, ...] = FILES) -> list[Minute]:
    out = []
    for path in files:
        with path.open(newline="") as handle:
            for x in csv.reader(handle):
                if len(x) < 11 or not x[2] or x[2] == "Session":
                    continue
                value = lambda i: float(x[i] or 0)
                # Each plug numbers its own sessions, so the number alone would join two cars.
                out.append(Minute(when(x[0]), int(x[1][-1]), f"{x[1]}-{x[2]}", value(3) / 1000, value(5) / 1000, value(4) / 1000,
                                  value(10)))
    return sorted(out, key=lambda m: (m.at, m.plug))


def by_week(minutes: list[Minute], year: int) -> dict[date, list[Minute]]:
    """Whole weeks by the start of each session, with at least MIN_SESSIONS of them."""
    first: dict[str, datetime] = {}
    for m in minutes:
        first.setdefault(m.session, m.at)
    groups: dict[date, list[Minute]] = defaultdict(list)
    for m in minutes:
        day = first[m.session].date()
        if day.year == year:
            groups[day - timedelta(days=day.weekday())].append(m)
    return {w: v for w, v in sorted(groups.items()) if len({m.session for m in v}) >= MIN_SESSIONS}


def held_ratios(minutes: list[Minute]) -> list[float]:
    """Measured power over the station's own set point, in the 2022 minutes when the full rating was the limit.

    Real power wobbles below a limit. A fault that holds power at one exact figure would give itself away. Minutes
    more than a tenth below the set point are left out: there the car, not the station, was the limit.
    """
    out = []
    for a, b in zip(minutes, minutes[1:]):
        steady = a.session == b.session and all(abs(m.set_kw - RATED_KW) < 0.1 and m.asked_kw > RATED_KW for m in (a, b))
        if steady and b.at.year == YEARS["dev"] and b.kw >= 0.9 * b.set_kw:
            out.append(b.kw / b.set_kw)
    return sorted(out)


def lose_module(minutes: list[Minute], onset: datetime, ratios: list[float], rng: random.Random) -> list[Minute]:
    """Share what is left between the plugs. EPFL describes equal shares, with what one car leaves going to the other."""
    limit = RATED_KW * (MODULES - 1) / MODULES
    at: dict[datetime, list[Minute]] = defaultdict(list)
    for m in minutes:
        at[m.at].append(m)
    out = []
    for when, group in at.items():
        had = [m.kw for m in group]
        given = share(had, limit * rng.choice(ratios)) if when >= onset else had
        out += [replace(m, kw=kw) for m, kw in zip(group, given)]
    return sorted(out, key=lambda m: (m.at, m.plug))


def short_minutes(before: list[Minute], after: list[Minute]) -> int:
    return sum(b.kw < 0.9 * a.kw for a, b in zip(before, after))


def _messages(name: str, minutes: list[Minute], shift: timedelta) -> list[tuple[datetime, str, Any]]:
    sessions: dict[str, list[Minute]] = defaultdict(list)
    for m in minutes:
        sessions[m.session].append(m)
    out, event_id = [], 0
    for number, group in sessions.items():
        tx = hashlib.sha256(f"{name}/{number}".encode()).hexdigest()[:16]
        plug, wh = group[0].plug, 0.0
        begun = group[0].at + shift
        out.append((begun, name, transaction("Started", begun, "Authorized", 0, tx, "Charging", plug)))
        for i in range(0, len(group), 10):
            block, meters, asked = group[i:i + 10], [], []
            for m in block:
                wh += m.kw * 1000 / 60
                meters.append(meter_value(m.at + shift, {"power_kw": m.kw, "soc_pct": m.soc}, wh))
                event_id += 1
                asked.append(reading(event_id, m.at + shift, "power_requested_kw", m.asked_kw, plug, tx))
            sent = block[-1].at + shift
            last = i + 10 >= len(group)
            out.append((sent, name, transaction("Ended" if last else "Updated", sent,
                                                "ChargingStateChanged" if last else "MeterValuePeriodic",
                                                i // 10 + 1, tx, "Idle" if last else "Charging", plug, meter=meters)))
            out.append((sent, name, notify(sent, i // 10, asked)))
    return out


def build(split: str, folder: Path) -> list[dict[str, Any]]:
    """Two cases per week: as measured (`no_fault`) and with the lost module added, if that changes enough."""
    everything = load()
    all_weeks, ratios = by_week(everything, YEARS[split]), held_ratios(everything)
    truths = []
    for monday, minutes in all_weeks.items():
        rng = random.Random(f"epfl/{monday}")
        peers = rng.sample([w for w in all_weeks if w != monday], PEERS)
        onset = datetime.combine(monday, datetime.min.time()) + timedelta(days=1)
        for cause in ("no_fault", "power_module_lost"):
            cid = hashlib.sha256(f"epfl/{monday}/{cause}".encode()).hexdigest()[:12]
            mine = minutes
            if cause != "no_fault":
                mine = lose_module(minutes, onset, ratios, random.Random(f"wobble/{monday}"))
                if short_minutes(minutes, mine) < MIN_SHORT:
                    continue
            names = [f"CH-{101 + i}" for i in range(PEERS + 1)]
            random.Random(f"names/{cid}").shuffle(names)
            messages = _messages(names[0], mine, timedelta())
            for name, w in zip(names[1:], peers):
                messages += _messages(name, all_weeks[w], monday - w)
            start = datetime.combine(monday, datetime.min.time())
            meta = {"case_id": cid, "station_in_question": names[0], "window_start": iso(start),
                    "window_end": iso(start + timedelta(days=7)), "complaint": COMPLAINT}
            # Each stands alone: a site of its own, because the weeks were not really side by side.
            stations = [(n, f"SITE-{n[-1]}", "-", "-", RATED_KW, MODULES, 2) for n in sorted(names)]
            write(folder / f"{cid}.db", meta, stations, messages)
            truths.append({"case_id": cid, "station": names[0], "cause": cause, "source": "epfl",
                           "monday": monday.isoformat(), "short_minutes": short_minutes(minutes, mine)})
    return truths
