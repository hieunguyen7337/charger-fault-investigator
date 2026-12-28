"""Cuts operator records into charger-weeks and labels them from the operator's own stop reasons."""
from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from cfi.real.sources import CHARGER, OK, Record

MIN_SESSIONS = 15
FAULT_SHARE, FAULT_COUNT = 0.20, 3
PEERS = 5
LABELS = ("charger_fault", "no_fault")


@dataclass(frozen=True)
class Week:
    source: str
    post: str
    monday: date
    records: tuple[Record, ...]
    peers: tuple[tuple[Record, ...], ...]
    label: str | None  # None: neither clearly failing nor clean

    @property
    def key(self) -> str:
        return f"{self.source}/{self.post}/{self.monday}"


def label(records: tuple[Record, ...]) -> str | None:
    """`charger_fault`: at least one session in five, and three in all, ended by a charger fault.
    `no_fault`: every session ended normally."""
    failed = sum(r.outcome == CHARGER for r in records)
    if failed >= FAULT_COUNT and failed / len(records) >= FAULT_SHARE:
        return "charger_fault"
    return "no_fault" if all(r.outcome == OK for r in records) else None


def weeks(source: str, records: list[Record]) -> list[Week]:
    """Every charger-week with enough sessions, next to five other chargers of the same kind in the same week."""
    groups: dict[tuple[date, str], dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        monday = r.start.date() - timedelta(days=r.start.weekday())
        groups[monday, r.kind][r.post].append(r)
    out = []
    for (monday, _), posts in sorted(groups.items()):
        full = {p: tuple(sorted(v, key=lambda r: (r.start, r.end))) for p, v in posts.items() if len(v) >= MIN_SESSIONS}
        for post in sorted(full):
            others = sorted(p for p in full if p != post)
            if len(others) < PEERS:
                continue
            # Peers are drawn without looking at their labels: a real neighbour may be failing too.
            chosen = random.Random(f"peers/{source}/{post}/{monday}").sample(others, PEERS)
            out.append(Week(source, post, monday, full[post], tuple(full[p] for p in chosen), label(full[post])))
    return out


def sample(all_weeks: list[Week], per_label: int, seed: str) -> list[Week]:
    """At most one week per charger and label, the same number of each label."""
    picked = {}
    for name in LABELS:
        rng = random.Random(f"{seed}/{name}")
        by_post: dict[str, list[Week]] = defaultdict(list)
        for w in all_weeks:
            if w.label == name:
                by_post[w.post].append(w)
        one_each = [rng.choice(by_post[p]) for p in sorted(by_post)]
        rng.shuffle(one_each)
        picked[name] = one_each
    size = min(per_label, *(len(v) for v in picked.values()))
    return [w for name in LABELS for w in picked[name][:size]]
