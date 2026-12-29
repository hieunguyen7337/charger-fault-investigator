"""Figures on sessions, added to the rules and the page that only knew power. Practice on 2022. Plan: docs/SESSION_FIGURES_PLAN.md.

    python -m cfi.real.session_figures              healthy weeks and every kind of fault, old rules against new; no AI
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from cfi.eval.common import REPO, write_json
from cfi.real.epfl import Minute, load
from cfi.real.page_check import new_case, weeks_of
from cfi.real.station import FAULTS, OTHERS, Habits, Station, case, groups, habits
from cfi.real.station_agent import fitted
from cfi.real.station_page import page
from cfi.real.unforeseen import KINDS

NEAR, SHORT, MARGIN = timedelta(minutes=2), 5, 1.1
HIGH = {"quiet": "longest quiet spell, hours", "passed over": "most cars in a row on the other plug while none started here",
        "stopped": "charges that ended within 2 minutes of a car arriving at the other plug, as a share of the charges running then",
        "short": f"share of sessions under {SHORT} minutes"}
LOW = {"length": "middle length of a session, minutes", "end level": "middle battery level at the end of a session, percent"}
Figures = dict[int, dict[str, float]]


def figures(week: list[Minute]) -> Figures:
    """For each plug, and under 0 what is counted for both together. A plug without any session has only the figures that still mean something."""
    cars = sorted(groups(week, "session").values(), key=lambda s: (s[0].at, s[0].plug))
    first, last, out = min(m.at for m in week), max(m.at for m in week), {}
    met = []  # charges that were running just before a car arrived at the other plug: their last minute and the arrival
    for plug in (1, 2):
        mine, other = [s for s in cars if s[0].plug == plug], [s for s in cars if s[0].plug != plug]
        edges = [first, *(t for s in mine for t in (s[0].at, s[-1].at)), last]
        f = {"sessions": float(len(mine)), "quiet": max((b - a).total_seconds() / 3600 for a, b in zip(edges[::2], edges[1::2]))}
        run = most = 0
        for s in cars:
            run = 0 if s[0].plug == plug else run + 1
            most = max(most, run)
        f["passed over"] = float(most)
        met += [(s[-1].at, o[0].at) for o in other for s in mine if s[0].at < o[0].at - NEAR and s[-1].at >= o[0].at - NEAR]
        if mine:
            minutes = [(s[-1].at - s[0].at).total_seconds() / 60 + 1 for s in mine]
            f |= {"short": sum(n < SHORT for n in minutes) / len(mine), "length": median(minutes), "end level": median(s[-1].soc for s in mine)}
        out[plug] = f
    # Per plug there are often fewer than ten, which is too few for a share. See the plan, second version.
    out[0] = {"met": float(len(met)), "stopped": sum(end <= at + NEAR for end, at in met) / len(met) if len(met) >= 3 else 0.0}
    return out


def spread(healthy: list[Figures], name: str) -> list[float]:
    """The values of both plugs in one list: either may be the busy one."""
    return sorted(f[p][name] for f in healthy for p in f if name in f[p])


def odd(mine: Figures, healthy: list[Figures]) -> list[str]:
    """Figures more than a tenth beyond every healthy week."""
    out = []
    for plug, f in mine.items():
        out += [f"{n} {plug}" for n in HIGH if n in f and f[n] > MARGIN * spread(healthy, n)[-1]]
        out += [f"{n} {plug}" for n in LOW if n in f and f[n] < spread(healthy, n)[0] / MARGIN]
    return out


def decide(old: str, mine: Figures, healthy: list[Figures]) -> str:
    return "other_fault" if old == "no_fault" and odd(mine, healthy) else old


def text(mine: Figures, healthy: list[Figures]) -> str:
    lines = ["Sessions, by plug | plug 1 | plug 2 | other weeks, either plug: lowest, middle, highest"]
    for name, words in {"sessions": "number of sessions", **HIGH, **LOW}.items():
        share = name in ("stopped", "short")
        show = lambda v: "-" if v is None else f"{v:.0%}" if share else f"{v:.0f}"
        theirs = spread(healthy, name)
        cells = [f"both together {show(mine[0][name])} of {mine[0]['met']:.0f}", ""] if name == "stopped" else [show(mine[p].get(name)) for p in (1, 2)]
        lines.append(f"{words} | {cells[0]} | {cells[1]} | {show(theirs[0])}, {show(median(theirs))}, {show(theirs[-1])}")
    return "\n".join(lines)


def fuller_page(week: list[Minute], rules: Station, healthy: list[dict[str, Any]], known: list[tuple[str, dict[str, Any]]], others: list[list[Minute]]) -> str:
    """The page of the real check, with the figures on sessions before its last line."""
    body, end = page(week, rules, healthy, known, others).rsplit("\n\n", 1)
    return "\n\n".join([body, text(figures(week), [figures(w) for w in others]), end])


def make(kind: str, draw: int, monday: datetime, week: list[Minute], habit: Habits) -> list[Minute] | None:
    if kind == "no_fault":
        return week
    if kind in KINDS:
        return new_case(f"{kind}/figures-{draw}", KINDS[kind], monday, week, habit)
    got = case(kind, monday, week, habit, f"figures-{draw}")
    return got[0] if got else None


def _judge(job: tuple[str, int, datetime, list[Minute], Habits, Station, list[Figures]]) -> dict[str, Any] | None:
    kind, draw, monday, week, habit, rules, healthy = job
    mine = make(kind, draw, monday, week, habit)
    if mine is None:
        return None
    seen, old = figures(mine), rules.decide(rules.look(mine))
    return {"kind": kind, "draw": draw, "monday": f"{monday:%F}", "cause": "other_fault" if kind in (*OTHERS, *KINDS) else kind,
            "old": old, "new": decide(old, seen, healthy), "odd": odd(seen, healthy), "figures": seen}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.session_figures")
    parser.add_argument("--draws", type=int, default=3)
    parser.add_argument("--first", type=int, default=0, help="number of the first draw")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    everything = [m for m in load() if m.at.year == 2022]
    weeks, habit = weeks_of(everything, "dev"), habits(everything)
    judges = fitted(weeks, habit, args.jobs)
    healthy = {k: [figures(w) for o, w in weeks.items() if o != k] for k in weeks}
    jobs = [(kind, d, k, w, habit, judges[k][0], healthy[k]) for kind in ("no_fault", *FAULTS, *OTHERS, *KINDS)
            for d in range(args.first, args.first + (1 if kind == "no_fault" else args.draws)) for k, w in weeks.items()]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = [r for r in pool.map(_judge, jobs, chunksize=4) if r]
    write_json(REPO / "runs" / "session-figures.json", rows)
    print("kind | cases | old rules right | new rules right | what set the new ones off")
    for kind in dict.fromkeys(r["kind"] for r in rows):
        mine = [r for r in rows if r["kind"] == kind]
        why = Counter(o.rsplit(" ", 1)[0] for r in mine if r["old"] != r["new"] for o in r["odd"])
        print(kind, len(mine), *(sum(r[w] == r["cause"] for r in mine) for w in ("old", "new")), json.dumps(dict(why)), sep=" | ")


if __name__ == "__main__":
    main()
