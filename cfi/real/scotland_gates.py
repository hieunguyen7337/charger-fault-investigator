"""Is the Scottish data good enough? Gates 5 and 6 of docs/SCOTLAND_PLAN.md and the hand check sheet, on the practice part. No method is scored here.

    .tools/mlenv/bin/python -m cfi.real.scotland_gates
"""
from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Iterable

import numpy as np

from cfi.eval.common import REPO, write_json
from cfi.real.rule import DEAD_KWH, DEAD_MIN
from cfi.real.scotland import HOME

MACHINE = {"CPS Fault - Connector broken/malfunction", "CPS Fault - Power Supply Issue", "CPS Fault- No Current M&W", "CPS Fault - Screen malfunction or broken", "CPS Fault - Card reader fault (RFID)"}
BORDERLINE = {"CPS Fault", "CPS Fault - Transmission/Communication error", "CPS Stuck Cable", "CPS Fault - Emergency Stop pushed", "CPS Reboot", ""}
RAPID = {"rapid", "ultra-rapid", "ultra rapid", "ccs", "chademo"}
THIN, DOUBLE, AROUND, EARLIER, BACK, USUAL, PEERS, DRAWS = 0.25, 1.6, 10, 4, 8, 15, 5, 2000
FIRST_WEEK, END = date(2022, 11, 7), date(2024, 10, 1)
WEEK = timedelta(days=7)


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def group(cause: str) -> str:
    return "machine" if cause in MACHINE else "borderline" if cause in BORDERLINE else "other"


@dataclass
class Tally:
    """One charger's week in figures."""
    n: int = 0
    dead: int = 0
    spells: list[tuple[datetime, datetime]] = field(default_factory=list)

    def quiet(self, start: date) -> float:
        at, most = datetime.combine(start, datetime.min.time()), 0.0
        end = at + WEEK
        for a, b in sorted(self.spells):
            most, at = max(most, (a - at).total_seconds() / 3600), max(at, b)
        return max(most, (end - at).total_seconds() / 3600)


def load() -> tuple[dict[str, dict[date, Tally]], Counter, set[str], int]:
    """Weeks per charger, sessions per day, the rapid chargers, and how many repeated rows were removed."""
    weeks: dict[str, dict[date, Tally]] = defaultdict(lambda: defaultdict(Tally))
    days, kinds, seen, repeats = Counter(), defaultdict(Counter), set(), 0
    with (HOME / "tidy" / "sessions.csv").open(encoding="utf-8", newline="") as handle:
        for r in csv.DictReader(handle):
            key = r["charger"], r["connector"], r["start"], r["kwh"], r["seconds"]
            if key in seen:
                repeats += 1
                continue
            seen.add(key)
            start = datetime.fromisoformat(r["start"])
            days[start.date()] += 1
            if r["type"]:
                kinds[r["charger"]][r["type"].lower() in RAPID] += 1
            long = float(r["seconds"] or 0)
            t = weeks[r["charger"]][monday(start.date())]
            t.n += 1
            # An energy or a length that is not given says nothing, so it cannot make a session nearly empty.
            t.dead += bool(r["kwh"]) and float(r["kwh"]) < DEAD_KWH or bool(r["seconds"]) and long < DEAD_MIN * 60
            t.spells.append((start, start + timedelta(seconds=max(0.0, min(long, 7 * 86400)))))
    return weeks, days, {c for c, k in kinds.items() if k[True] >= 0.2 * sum(k.values())}, repeats


def odd_weeks(days: Counter) -> set[date]:
    out, d = set(), min(days)
    while d < END:
        near = [days[x] for i in range(-AROUND, AROUND + 1) if i and min(days) <= (x := d + timedelta(days=i)) < END and days[x]]
        if near and not THIN * median(near) <= days[d] <= DOUBLE * median(near):
            out.add(monday(d))
        d += timedelta(days=1)
    return out


def usable(days: Counter) -> list[date]:
    odd, m, out = odd_weeks(days), monday(min(days)), []
    while m + WEEK <= END:
        if m >= min(days) and m not in odd:
            out.append(m)
        m += WEEK
    return out


def tickets() -> dict[tuple[str, date], Counter]:
    out: dict[tuple[str, date], Counter] = defaultdict(Counter)
    with (HOME / "tidy" / "tickets.csv").open(encoding="utf-8", newline="") as handle:
        for r in csv.DictReader(handle):
            out[r["charger"], monday(datetime.fromisoformat(r["opened"]).date())][r["cause"]] += 1
    return out


@dataclass(frozen=True)
class Case:
    charger: str
    monday: date
    usual: float
    earlier: tuple[date, ...]
    group: str  # machine, borderline, help (only a remote charge), none


def cases(weeks: dict[str, dict[date, Tally]], good: list[date], marks: dict[tuple[str, date], Counter], only: Iterable[str]) -> list[Case]:
    out = []
    for c in sorted(only):
        for m in good:
            earlier = tuple(w for w in good if m - BACK * WEEK <= w < m)[-EARLIER:]
            if m < FIRST_WEEK or len(earlier) < EARLIER:
                continue
            usual = sum(weeks[c][w].n if w in weeks[c] else 0 for w in earlier) / EARLIER
            if usual >= USUAL:
                kinds = {group(x) for x in marks.get((c, m), ())}
                out.append(Case(c, m, usual, earlier, "machine" if "machine" in kinds else "borderline" if "borderline" in kinds else "help" if kinds else "none"))
    return out


def figures(weeks: dict[str, dict[date, Tally]], c: str, m: date, usual: float) -> tuple[float, float, float]:
    t = weeks[c].get(m, Tally())
    return t.n / usual, t.dead / t.n if t.n else np.nan, t.quiet(m)


def trace(kind: str, cs: list[Case], weeks: dict[str, dict[date, Tally]], marks: dict[tuple[str, date], Counter]) -> dict[str, Any]:
    clean = lambda c: not any(group(x) != "other" for i in range(EARLIER + 1) for x in marks.get((c.charger, c.monday - i * WEEK), ()))
    pool: dict[date, list[Case]] = defaultdict(list)
    for c in cs:
        if clean(c):
            pool[c.monday].append(c)
    names, own, gaps = [], [], []
    for c in (c for c in cs if c.group == kind):
        near = sorted((p for p in pool[c.monday] if p.charger != c.charger), key=lambda p: (abs(p.usual - c.usual), p.charger))[:PEERS]
        if len(near) < PEERS:
            continue
        mine = np.array(figures(weeks, c.charger, c.monday, c.usual))
        theirs = np.nanmean([figures(weeks, p.charger, p.monday, p.usual) for p in near], 0)
        names.append(c.charger), own.append(mine), gaps.append(mine - theirs)
    own, gaps = np.array(own), np.array(gaps)
    posts, index = np.unique(names, return_inverse=True)
    rng, known = np.random.default_rng(0), ~np.isnan(gaps)
    times = rng.multinomial(len(posts), np.full(len(posts), 1 / len(posts)), DRAWS)[:, index]
    drawn = (times @ np.where(known, gaps, 0)) / (times @ known)
    out: dict[str, Any] = {"weeks": len(names), "chargers": len(posts), "no session at all": int((own[:, 0] == 0).sum()), "under half of usual": float((own[:, 0] < 0.5).mean())}
    for i, name in enumerate(("sessions against usual", "share nearly empty", "longest quiet spell, hours")):
        out[name] = {"own": float(np.nanmean(own[:, i])), "against similar chargers": float(np.nanmean(gaps[:, i])), "interval": [float(np.quantile(drawn[:, i], q)) for q in (0.025, 0.975)]}
    return out


def lost(weeks: dict[str, dict[date, Tally]], good: list[date], marks: dict[tuple[str, date], Counter], rapid: set[str], cs: list[Case]) -> dict[str, int]:
    """Machine fault weeks of rapid chargers that are not among the cases, and why."""
    have, keep, out = {(c.charger, c.monday) for c in cs}, set(good), Counter()
    for (c, m), kinds in marks.items():
        if c in rapid and any(group(x) == "machine" for x in kinds):
            out["all"] += 1
            out["kept" if (c, m) in have else "week with odd days or too early" if m not in keep or m < FIRST_WEEK else "no session in the earlier weeks" if
                not any(weeks[c].get(w) for w in good if m - BACK * WEEK <= w < m) else "too few sessions before"] += 1
    return dict(out)


def sheet(cs: list[Case], weeks: dict[str, dict[date, Tally]], marks: dict[tuple[str, date], Counter], size: int = 50) -> list[dict[str, Any]]:
    """Fifty random machine fault weeks next to their sessions, for reading."""
    out = []
    for c in random.Random("scotland/hand check").sample([c for c in cs if c.group == "machine"], size):
        t = weeks[c.charger].get(c.monday, Tally())
        by_day = Counter(a.date().weekday() for a, _ in t.spells)
        out.append({"charger": c.charger, "monday": f"{c.monday}", "causes": dict(marks[c.charger, c.monday]), "usual": round(c.usual, 1), "sessions": t.n, "nearly empty": t.dead,
                    "by day": [by_day[i] for i in range(7)], "longest quiet spell": round(t.quiet(c.monday))})
    return out


def main() -> None:
    weeks, days, rapid, repeats = load()
    good, marks = usable(days), tickets()
    cs = cases(weeks, good, marks, rapid)
    sizes = Counter(c.group for c in cs)
    machine = [c for c in cs if c.group == "machine"]
    report = {"repeated rows removed": repeats, "weeks left out": [f"{m}" for m in sorted(odd_weeks(days))], "usable weeks": len(good), "chargers": len(weeks), "rapid chargers": len(rapid),
              "cases": len(cs), "chargers in cases": len({c.charger for c in cs}), "groups": dict(sizes), "machine fault chargers": len({c.charger for c in machine}),
              "machine fault weeks": lost(weeks, good, marks, rapid, cs), "causes": dict(Counter(x for c in machine for x in marks[c.charger, c.monday] if x in MACHINE).most_common()),
              "trace": {k: trace(k, cs, weeks, marks) for k in ("machine", "borderline", "help")}}
    for k, v in report.items():
        print(f"{k}: {v}" if k != "trace" else "\n".join(f"trace, {g}: {t}" for g, t in v.items()))
    report["hand check"] = sheet(cs, weeks, marks)
    write_json(REPO / "runs" / "real-scotland-gates.json", report)


if __name__ == "__main__":
    main()
