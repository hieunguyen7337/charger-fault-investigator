"""Practice: judge every session first, then add the sessions up per charger-week.

    OMP_NUM_THREADS=4 uv run --group ml python -m cfi.real.sessions --source jiaxing
    OMP_NUM_THREADS=4 uv run --group ml python -m cfi.real.sessions --source jeju       no account numbers there
    ... --source jeju --learn jiaxing       a new operator: learn from one source, score the other, with the inputs both have

The model learns which sessions the operator booked as a charger fault, from what was known by the end of that week and without
the stop reason. A week's score is the expected share of such sessions. Reads practice periods only. In Jiaxing it leaves out the
chargers that another project keeps closed for a question about accounts. No account number is printed or used as an input.
"""
from __future__ import annotations

import argparse
import csv
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterator

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupKFold

from cfi.eval.common import REPO, write_json
from cfi.real import ml
from cfi.real.everyweek import held_back
from cfi.real.ranked import BUDGETS, flag, gain
from cfi.real.rule import DEAD_KWH, DEAD_MIN
from cfi.real.sources import CHARGER, PERIODS, RAW, Record, jiaxing, read
from cfi.real.weeks import Week, weeks

NAN = float("nan")
FAR = 24 * 60.0  # minutes; longer gaps are all the same
SOON = 30.0
PLAIN = ("kwh", "minutes", "kw", "dead", "hour", "weekday", "gap_before", "gap_after")
AROUND = ("dead_here_day", "dead_site_day", "dead_here_week", "dead_site_week")
ACCOUNT = ("again_here", "again_else", "again_minutes", "again_kwh", "came_from_dead", "usual_kwh", "part_of_usual", "usual_dead", "seen_before")
# Seconds from the order to the start. Not in the candidate: a review showed that it mostly tells how wrong a charger's clock is.
ORDER = ("order_delay",)
SETS = {"session model": PLAIN, "+ charger and site": PLAIN + AROUND, "+ account": PLAIN + AROUND + ACCOUNT,
        "+ order time": PLAIN + AROUND + ACCOUNT + ORDER}
# The candidate is "+ account", or "+ charger and site" where a source has no accounts.
SPLITS = 3


@dataclass(frozen=True)
class Session:
    r: Record
    user: str
    site: str
    order_delay: float = NAN

    @property
    def monday(self) -> Any:
        return self.r.start.date() - timedelta(days=self.r.start.weekday())

    @property
    def dead(self) -> bool:
        return self.r.kwh < DEAD_KWH or self.r.minutes < DEAD_MIN


def load(source: str) -> list[Session]:
    if source == "jeju":  # every session gets an account of its own, so the account inputs stay empty
        out = [Session(r, str(i), r.post.split("/")[0]) for i, r in enumerate(read("jeju", "dev"))]
        return sorted(out, key=lambda s: (s.r.start, s.r.post, s.r.end))
    first, last = PERIODS["jiaxing", "dev"]
    kept: dict[tuple[Any, ...], Record] = {}
    for r in jiaxing(first, last):
        if not held_back(Week("jiaxing", r.post, first, (), (), None)):
            kept[r.post, r.start, r.end, r.kwh, r.reason] = r
    out = []
    path = RAW / "jiaxing" / "x" / "Dataset" / "Charging_Data.csv"
    with path.open(encoding="gbk", errors="replace", newline="") as handle:
        rows = csv.reader(handle)
        at = {n.split("(")[0]: i for i, n in enumerate(next(rows))}
        for x in rows:
            if not first.isoformat() <= x[at["Start Time"]].strip()[:10] <= last.isoformat():
                continue
            start, end = (datetime.fromisoformat(x[at[n]].strip()) for n in ("Start Time", "End Time"))
            r = kept.pop((x[at["Charging Post ID"]], start, end, float(x[at["Transaction power/kwh"]]), x[at["end_cause"]]), None)
            if r is None:
                continue
            order = datetime.fromisoformat(x[at["Order creation time"]].strip())
            out.append(Session(r, x[at["UserID"]].strip(), x[at["Location Information"]].strip(), (start - order).total_seconds()))
    return sorted(out, key=lambda s: (s.r.start, s.r.post, s.r.end))


def minutes(later: datetime, earlier: datetime) -> float:
    return (later - earlier).total_seconds() / 60


def describe(sessions: list[Session]) -> dict[str, np.ndarray]:
    """Inputs per session. Nothing after the Sunday of its own week is used, and never an outcome."""
    n = len(sessions)
    f = {k: np.full(n, NAN) for k in SETS["+ order time"]}
    here, person, day, week = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for i, s in enumerate(sessions):
        here[s.r.post].append(i)
        person[s.user].append(i)
        for name in (("post", s.r.post), ("site", s.site)):
            day[name, s.r.start.date()].append(i)
            week[name, s.monday].append(i)
        f["order_delay"][i] = s.order_delay
        f["kwh"][i], f["minutes"][i], f["dead"][i] = s.r.kwh, s.r.minutes, s.dead
        f["kw"][i] = s.r.kwh * 60 / s.r.minutes if s.r.minutes >= 1 else NAN
        f["hour"][i], f["weekday"][i] = s.r.start.hour, s.r.start.weekday()
    for row in here.values():
        for a, b in zip(row, row[1:]):
            gap = min(max(minutes(sessions[b].r.start, sessions[a].r.end), 0.0), FAR)
            f["gap_before"][b] = gap
            if sessions[a].monday == sessions[b].monday:
                f["gap_after"][a] = gap
    # Others only: a session is not counted in the share that describes its surroundings. The site leaves out the charger itself.
    dead = np.array([s.dead for s in sessions], float)
    for table, name in ((day, "day"), (week, "week")):
        total = {k: (dead[v].sum(), len(v)) for k, v in table.items()}
        for i, s in enumerate(sessions):
            when = s.r.start.date() if name == "day" else s.monday
            (d, m), (ds, ms) = total[("post", s.r.post), when], total[("site", s.site), when]
            f[f"dead_here_{name}"][i] = (d - dead[i]) / (m - 1) if m > 1 else NAN
            f[f"dead_site_{name}"][i] = (ds - d) / (ms - m) if ms > m else NAN
    for row in person.values():
        starts = [sessions[i].r.start for i in row]
        for at, i in enumerate(row):
            s = sessions[i]
            f["again_here"][i] = f["again_else"][i] = f["came_from_dead"][i] = 0.0
            after = row[at + 1] if at + 1 < len(row) else None
            if after is not None and sessions[after].monday == s.monday:
                t = sessions[after]
                wait = max(minutes(t.r.start, s.r.end), 0.0)
                f["again_minutes"][i] = min(wait, FAR)
                if wait <= SOON:
                    f["again_here" if t.r.post == s.r.post else "again_else"][i], f["again_kwh"][i] = 1.0, t.r.kwh
            if at and sessions[row[at - 1]].dead and minutes(s.r.start, sessions[row[at - 1]].r.end) <= SOON:
                f["came_from_dead"][i] = 1.0
            # What this account usually does, from sessions before this week.
            old = row[max(0, bisect_left(starts, datetime.combine(s.monday, datetime.min.time())) - 50):
                      bisect_left(starts, datetime.combine(s.monday, datetime.min.time()))]
            f["seen_before"][i] = len(old)
            if old:
                good = [sessions[j].r.kwh for j in old if not sessions[j].dead]
                f["usual_dead"][i] = dead[old].mean()
                if good:
                    f["usual_kwh"][i] = float(np.median(good))
                    f["part_of_usual"][i] = s.r.kwh / f["usual_kwh"][i]
    return f


def learner() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=50,
                                          l2_regularization=1.0, random_state=0)


def situations(ws: list[Week]) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    """(name, weeks to learn from, weeks to score). "New charger" comes in several random splits, whose scores are averaged."""
    names = [w.post for w in ws]
    for seed in range(SPLITS):
        for learn, held in GroupKFold(5, shuffle=True, random_state=seed).split(names, groups=names):
            yield f"new charger {seed}", learn, held
    mondays = sorted({w.monday for w in ws})
    late = np.array([w.monday >= mondays[len(mondays) // 2] for w in ws])
    yield "later weeks", np.flatnonzero(~late), np.flatnonzero(late)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.sessions", description="Practice periods only.")
    parser.add_argument("--source", choices=ml.SOURCES, default="jiaxing")
    parser.add_argument("--learn", choices=ml.SOURCES, help="learn from this other source only")
    args = parser.parse_args()
    source, other = args.source, args.learn
    if other == source:
        parser.error("--learn must name the other source")
    sets = {k: v for k, v in SETS.items() if source == "jiaxing" and not other or not set(v) & set(ACCOUNT)}
    sessions = load(source)
    f, fault = describe(sessions), np.array([s.r.outcome == CHARGER for s in sessions])
    ws, rows = weeks(source, [s.r for s in sessions]), defaultdict(list)
    for i, s in enumerate(sessions):
        rows[s.r.post, s.monday].append(i)
    inside = [np.array(rows[w.post, w.monday]) for w in ws]
    sick, dead = np.array([w.label == ml.FAULT for w in ws]), np.array([f["dead"][i].mean() for i in inside])
    print(f"{source}: {len(sessions)} sessions, {int(fault.sum())} charger faults, {len(ws)} weeks, {int(sick.sum())} failing, "
          f"{len({w.post for w in ws})} chargers", flush=True)
    given: dict[str, dict[str, np.ndarray]] = defaultdict(dict)
    if other:
        old = load(other)
        old_f, old_fault = describe(old), np.array([s.r.outcome == CHARGER for s in old])
        busy = {(w.post, w.monday) for w in weeks(other, [s.r for s in old])}
        use = np.array([(s.r.post, s.monday) in busy for s in old])
    for label, columns in sets.items():
        x = np.column_stack([f[c] for c in columns]).astype(np.float32)
        if other:
            model = learner().fit(np.column_stack([old_f[c] for c in columns]).astype(np.float32)[use], old_fault[use])
            p = model.predict_proba(x)[:, 1]
            given["new operator"][label] = np.array([p[i].mean() for i in inside])
            continue
        for name, learn, held in situations(ws):
            on, new = np.concatenate([inside[i] for i in learn]), np.concatenate([inside[i] for i in held])
            model = learner().fit(x[on], fault[on])
            ends = np.cumsum([len(inside[i]) for i in held])[:-1]
            score = given[name].setdefault(label, np.full(len(ws), np.nan))
            score[held] = [part.mean() for part in np.split(model.predict_proba(x[new])[:, 1], ends)]
    if not other:
        given["new charger, mean of splits"] = {k: np.mean([given[f"new charger {i}"][k] for i in range(SPLITS)], axis=0) for k in sets}
    report: dict[str, Any] = {}
    for name, ranks in given.items():
        on = np.flatnonzero(~np.isnan(ranks["session model"]))
        posts, when, ill = [ws[i].post for i in on], [ws[i].monday for i in on], sick[on]
        for budget in BUDGETS:
            flags = {k: flag(v[on], when, budget) for k, v in {"dead share": dead, **ranks}.items()}
            best = flag(ill.astype(float), when, budget)
            report[f"{name} @ {budget}"] = out = {"alarms": int(best.sum()), "failing": int(ill.sum()), "best_possible": float((best & ill).sum() / ill.sum())}
            print(f"\n{name}, {budget:.0%} flagged: {out['alarms']} alarms, {out['failing']} failing weeks, a perfect ranking finds {out['best_possible']:.3f}")
            for k, a in flags.items():
                hits, g = int((a & ill).sum()), gain(a, flags["dead share"], ill, posts, when)
                out[k] = {"found": hits / out["failing"], "right": hits / int(a.sum()), "over_dead_share": g}
                print(f"  {k:20} right {hits / a.sum():.3f} found {hits / ill.sum():.3f}  over dead share {g['gain']:+.3f} [{g['low']:+.3f}, {g['high']:+.3f}]")
    write_json(REPO / "runs" / f"real-sessions-{source}{f'-from-{other}' if other else ''}-dev.json", report)


if __name__ == "__main__":
    main()
