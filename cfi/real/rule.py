"""One plain rule: a charger is failing if many of its sessions end almost at once, far more than its peers'."""
from __future__ import annotations

import argparse
import statistics
from collections import Counter
from typing import Iterable

from cfi.real.sources import Record, read
from cfi.real.weeks import Week, weeks

DEAD_KWH, DEAD_MIN = 1.0, 3.0
GRID_SHARE = (0.05, 0.075, 0.10, 0.125, 0.15, 0.20, 0.25, 0.30)
GRID_RATIO = (1.0, 1.5, 2.0, 3.0)
SHARE, RATIO = 0.10, 2.0  # chosen by `python -m cfi.real.rule` on Jeju 2021 and nothing else


def dead_share(records: Iterable[Record]) -> float:
    items = list(records)
    return sum(r.kwh < DEAD_KWH or r.minutes < DEAD_MIN for r in items) / len(items)


def measure(week: Week) -> tuple[float, float]:
    return dead_share(week.records), statistics.median(dead_share(p) for p in week.peers)


def decide(mine: float, peers: float, share: float = SHARE, ratio: float = RATIO) -> str:
    return "charger_fault" if mine >= share and mine >= ratio * peers else "no_fault"


def rates(pairs: list[tuple[str, str]]) -> dict[str, float]:
    """`pairs` are (truth, answer)."""
    c = Counter(pairs)
    hit, miss = c["charger_fault", "charger_fault"], c["charger_fault", "no_fault"]
    false, quiet = c["no_fault", "charger_fault"], c["no_fault", "no_fault"]
    return {"failing": hit + miss, "found": hit, "healthy": false + quiet, "false_alarms": false,
            "sensitivity": hit / (hit + miss) if hit + miss else float("nan"),
            "specificity": quiet / (false + quiet) if false + quiet else float("nan"),
            "alarms_right": hit / (hit + false) if hit + false else float("nan")}


def tune(labelled: list[Week]) -> tuple[float, float]:
    """Highest sensitivity + specificity; ties go to the stricter setting."""
    seen = [(w.label, *measure(w)) for w in labelled]

    def worth(share: float, ratio: float) -> tuple[float, float, float]:
        r = rates([(truth, decide(a, b, share, ratio)) for truth, a, b in seen])
        return round(r["sensitivity"] + r["specificity"], 6), share, ratio

    best = max(worth(s, q) for s in GRID_SHARE for q in GRID_RATIO)
    return best[1], best[2]


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.rule", description="Tune on Jeju 2021 only.")
    parser.parse_args()
    labelled = [w for w in weeks("jeju", read("jeju", "dev")) if w.label]
    share, ratio = tune(labelled)
    print(f"chosen on Jeju 2021: share {share}, ratio {ratio}")
    print(rates([(w.label, decide(*measure(w), share, ratio)) for w in labelled]))
    print("uptime view (no status fault recorded, so always no_fault):", rates([(w.label, "no_fault") for w in labelled]))


if __name__ == "__main__":
    main()
