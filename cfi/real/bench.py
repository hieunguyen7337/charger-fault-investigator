"""The larger practice set: every charger-week, each with a grade for how far its label can be trusted. Rules and limits: docs/EVAL_SET.md.

    .tools/mlenv/bin/python -m cfi.real.bench          builds the set and prints what is in it
    .tools/mlenv/bin/python -m cfi.real.bench score    the carried-over methods of `cfi.real.carry` on it, by grade
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from typing import Any, Callable

import numpy as np

from cfi.eval.common import REPO, write_json
from cfi.real import carry
from cfi.real.sources import CHARGER, JEJU_COMMS, JEJU_KIND, PERIODS, RAW
from cfi.real.weeks import FAULT_COUNT, FAULT_SHARE, Week

ROOT = REPO / "runs" / "bench"
# The paper files these two under charger faults; the first is the car's battery system, the second may be the car or the driver (taxonomy/source_codes.csv).
DISPUTED = {"BMS failure", "Faulty charging connection"}
FIRM, BORDERLINE = "firm", "borderline"


def failing(faults: int, sessions: int) -> bool:
    return faults >= FAULT_COUNT and faults / sessions >= FAULT_SHARE


def grade(week: Week, unknown: int = 0) -> tuple[str, list[str]]:
    """Firm: the label survives all of these at once. One session booked differently, the disputed reasons counted as the car's,
    and sessions whose reason is not known (`unknown`) counted against the label."""
    n, faults = len(week.records), [r for r in week.records if r.outcome == CHARGER]
    k, disputed = len(faults), sum(r.reason in DISPUTED for r in faults)
    if failing(k, n):
        why = [("one session decides", not failing(k - 1, n)), ("disputed reasons decide", not failing(k - disputed, n)), ("unknown reasons decide", not failing(k, n + unknown))]
        firm = failing(k - disputed - 1, n + unknown)
    else:
        why = [("one session decides", failing(k + 1, n)), ("unknown reasons decide", failing(k + unknown, n + unknown))]
        firm = not failing(k + unknown + 1, n + unknown)
    return (FIRM, []) if firm else (BORDERLINE, [name for name, on in why if on] or ["only together"])


def jeju_unknown() -> Counter:
    """Fast charger sessions left out because their reason is missing or a communication error, by charger and week."""
    (low, high), out = (d.isoformat() for d in PERIODS["jeju", "dev"]), Counter()
    with (RAW / "jeju" / "raw.csv").open(encoding="cp949", newline="") as handle:
        rows = csv.reader(handle)
        next(rows)
        for x in rows:
            if low <= x[6] <= high and x[5] in JEJU_KIND and x[15] in ("", JEJU_COMMS):
                day = date.fromisoformat(x[6])
                out[f"{x[1]}/{x[3]}/{x[5]}", day - timedelta(days=day.weekday())] += 1
    return out


UNKNOWN: dict[str, Callable[[], Counter]] = {"jeju": jeju_unknown, "jiaxing": Counter}


def cases(net: carry.Net, source: str) -> list[dict[str, Any]]:
    unknown, out = UNKNOWN[source](), []
    for w in net.weeks:
        lost = unknown[w.post, w.monday]
        mark, why = grade(w, lost)
        content = json.dumps([[r.start.isoformat(), r.end.isoformat(), r.kwh, r.reason] for r in w.records], ensure_ascii=False)
        out.append({"id": hashlib.sha256(f"bench/{w.key}".encode()).hexdigest()[:12], "network": source, "charger": w.post, "monday": f"{w.monday}", "sessions": len(w.records),
                    "charger_faults": sum(r.outcome == CHARGER for r in w.records), "disputed": sum(r.outcome == CHARGER and r.reason in DISPUTED for r in w.records),
                    "unknown_reasons": lost, "failing": failing(sum(r.outcome == CHARGER for r in w.records), len(w.records)), "grade": mark, "why": why,
                    "content": hashlib.sha256(content.encode()).hexdigest()[:16]})
    return out


def check(cs: list[dict[str, Any]], net: carry.Net) -> None:
    """What must hold for the set to be used at all."""
    assert len({c["id"] for c in cs}) == len(cs), "an id appears twice"
    assert len({c["content"] for c in cs}) == len(cs), "two cases hold the same sessions"
    assert [c["failing"] for c in cs] == net.sick.tolist(), "the label differs from the one the methods are scored on"


def table(said: np.ndarray, cs: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    sick, firm = np.array([c["failing"] for c in cs]), np.array([c["grade"] == FIRM for c in cs])
    out = {}
    for name, on in (("all", np.ones(len(cs), bool)), (FIRM, firm), (BORDERLINE, ~firm)):
        a, s = said[on], sick[on]
        out[name] = {"cases": int(on.sum()), "failing": int(s.sum()), "found": float(a[s].mean()), "wrong_alarm_rate": float(a[~s].mean()), "balanced": carry.balanced(a, s)}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.bench")
    parser.add_argument("command", nargs="?", choices=("build", "score"), default="build")
    command = parser.parse_args().command
    nets = {s: carry.network(s) for s in UNKNOWN}
    sets = {s: cases(n, s) for s, n in nets.items()}
    for s, cs in sets.items():
        check(cs, nets[s])
    if command == "build":
        ROOT.mkdir(parents=True, exist_ok=True)
        for s, cs in sets.items():
            write_json(ROOT / f"{s}.json", cs)
            print(f"\n{s}: {len(cs)} cases, {len({c['charger'] for c in cs})} chargers, {len({c['monday'] for c in cs})} weeks; fingerprint {hashlib.sha256((ROOT / f'{s}.json').read_bytes()).hexdigest()}")
            for sick in (True, False):
                mine = [c for c in cs if c["failing"] == sick]
                print("  failing" if sick else "  not failing", len(mine), dict(Counter(c["grade"] for c in mine)), dict(Counter(w for c in mine for w in c["why"])))
        return
    report: dict[str, Any] = {}
    for home, away in (tuple(sets), tuple(sets)[::-1]):
        for method in carry.METHODS:
            answer = carry.fit(method, carry.FIGURES[0], nets[home], np.arange(len(nets[home].sick)))
            report[f"{method}, {home} to {away}"] = got = table(answer(nets[away]), sets[away])
            print(f"\n{method}, fixed on {home}, used on {away}")
            for name, v in got.items():
                print(f"  {name}: {v['cases']} cases, {v['failing']} failing, found {v['found']:.0%}, wrong alarms {v['wrong_alarm_rate']:.1%}, balanced {v['balanced']:.1%}")
    write_json(ROOT / "score.json", report)


if __name__ == "__main__":
    main()
