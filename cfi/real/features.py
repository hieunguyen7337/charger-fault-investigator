"""What a charger-week looks like in numbers, from start, end and energy only. No stop reason is read here."""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from cfi.real.rule import DEAD_KWH, DEAD_MIN, dead_share
from cfi.real.sources import Record
from cfi.real.weeks import Week

HISTORY_WEEKS = 4
RETRY_MIN = 10.0


def _dead(r: Record) -> bool:
    return r.kwh < DEAD_KWH or r.minutes < DEAD_MIN


def shape(records: tuple[Record, ...]) -> dict[str, float]:
    n = len(records)
    dead = [_dead(r) for r in records]
    streak = best = 0
    for d in dead:
        streak = streak + 1 if d else 0
        best = max(best, streak)
    # A driver whose session dies often tries again at once.
    retries = sum(d and (b.start - a.end).total_seconds() / 60 <= RETRY_MIN for a, b, d in zip(records, records[1:], dead))
    speeds = [r.kwh * 60 / r.minutes for r in records if r.minutes >= 5 and r.kwh > 0]
    days = {r.start.date() for r, d in zip(records, dead) if d}
    return {
        "sessions": float(n), "dead": sum(dead) / n, "empty": sum(r.kwh < 0.1 for r in records) / n,
        "under_1_min": sum(r.minutes < 1 for r in records) / n, "part": sum(1 <= r.kwh < 4 for r in records) / n,
        "retries": retries / n, "streak": float(best), "dead_days": len(days) / 7,
        "kwh": statistics.median(r.kwh for r in records), "minutes": statistics.median(r.minutes for r in records),
        "kw": statistics.median(speeds) if speeds else 0.0,
    }


def week_features(week: Week) -> dict[str, float]:
    """This charger, and how far it is from the middle of its five peers."""
    mine = shape(week.records)
    peers = [shape(p) for p in week.peers]
    out = dict(mine)
    for name, value in mine.items():
        out[f"{name}_vs_peers"] = value - statistics.median(p[name] for p in peers)
    return out


class History:
    """Dead sessions at the same charger in the weeks before. Later weeks are never used."""

    def __init__(self, records: list[Record]) -> None:
        self.weeks: dict[str, dict[date, list[Record]]] = defaultdict(lambda: defaultdict(list))
        for r in records:
            self.weeks[r.post][r.start.date() - timedelta(days=r.start.weekday())].append(r)

    def features(self, week: Week) -> dict[str, float]:
        past = [self.weeks[week.post].get(week.monday - timedelta(days=7 * k), []) for k in range(1, HISTORY_WEEKS + 1)]
        seen = [r for p in past for r in p]
        return {"past_sessions": float(len(seen)), "past_dead": dead_share(seen) if seen else -1.0,
                "last_week_dead": dead_share(past[0]) if past[0] else -1.0}
