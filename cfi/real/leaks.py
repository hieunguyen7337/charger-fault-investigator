"""Looks for a single number that gives the answer away. Practice data only.

    python -m cfi.real.leaks

For each number: the best cut-off is chosen on half of the chargers and checked on the other half. A number that has nothing
to do with charging and still separates the labels is a give-away in the data, not a finding.
"""
from __future__ import annotations

import zlib

from cfi.real.compare import FAULT, auc
from cfi.real.features import week_features
from cfi.real.sources import read
from cfi.real.weeks import Week, weeks

SOURCES = ("jeju", "jiaxing")
# These have no business knowing whether a charger is failing.
SHOULD_BE_BLIND = ("post_number", "month", "sessions", "peer_sessions", "whole_kwh", "whole_minutes", "peers_dead")
WARN = 0.65


def odd_numbers(week: Week) -> dict[str, float]:
    peers = [r for p in week.peers for r in p]
    return {"post_number": float(zlib.crc32(week.post.encode()) % 1000), "month": float(week.monday.month),
            "sessions": float(len(week.records)), "peer_sessions": len(peers) / len(week.peers),
            "whole_kwh": sum(r.kwh == round(r.kwh) and r.kwh > 0 for r in week.records) / len(week.records),
            "whole_minutes": sum(r.minutes in (10, 20, 30, 40, 60) for r in week.records) / len(week.records),
            "peers_dead": sum(r.kwh < 1 or r.minutes < 3 for r in peers) / len(peers)}


def cut(sick: list[float], well: list[float]) -> tuple[float, bool]:
    """The cut-off and direction with the highest mean of both rates."""
    best = (0.0, 0.0, True)
    for c in sorted(set(sick) | set(well)):
        up = (sum(v >= c for v in sick) / len(sick) + sum(v < c for v in well) / len(well)) / 2
        best = max(best, (up, c, True), (1 - up, c, False))
    return best[1], best[2]


def balanced(sick: list[float], well: list[float], rule: tuple[float, bool]) -> float:
    c, up = rule
    return (sum((v >= c) == up for v in sick) / len(sick) + sum((v >= c) != up for v in well) / len(well)) / 2


def check(source: str) -> dict[str, tuple[float, float]]:
    labelled = [w for w in weeks(source, read(source, "dev")) if w.label]
    rows = [({**week_features(w), **odd_numbers(w)}, w.label == FAULT, zlib.crc32(f"half/{w.post}".encode()) % 2) for w in labelled]
    out = {}
    for name in rows[0][0]:
        def pick(sick: bool, half: int) -> list[float]:
            return [f[name] for f, y, h in rows if y == sick and h == half]
        learned = [cut(pick(True, h), pick(False, h)) for h in (0, 1)]
        held = [balanced(pick(True, 1 - h), pick(False, 1 - h), learned[h]) for h in (0, 1)]
        out[name] = (sum(held) / 2, auc(pick(True, 0) + pick(True, 1), pick(False, 0) + pick(False, 1)))
    return out


def main() -> None:
    for source in SOURCES:
        print(f"{source}: one number alone, on chargers not used to choose the cut-off (0.5 is a coin toss)")
        for name, (b, a) in sorted(check(source).items(), key=lambda x: -x[1][0]):
            flag = "  <-- should not know" if name in SHOULD_BE_BLIND and b >= WARN else ""
            print(f"  {name:24} balanced {b:.2f}  ROC AUC {a:.2f}{flag}")


if __name__ == "__main__":
    main()
