"""Fixed at one network, used unchanged at another: the rule, one small tree and boosting. Practice years only. Plan: docs/CARRY_OVER_PLAN.md.

    .tools/mlenv/bin/python -m cfi.real.carry
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import product
from typing import Any, Callable

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.tree import DecisionTreeClassifier

from cfi.eval.common import REPO, write_json
from cfi.real import ml
from cfi.real.everyweek import held_back
from cfi.real.features import week_features
from cfi.real.rule import GRID_RATIO, GRID_SHARE, measure
from cfi.real.sources import Record, read
from cfi.real.weeks import Week, weeks

PAST, ENOUGH, DRAWS, CLOSE, FLOOR = 8, 4, 2000, 0.05, 0.01
GRID_OWN, GRID_OVER = (0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0), (0.0, 0.5, 1.0, 2.0)
METHODS, FIGURES = ("rule", "small tree", "boosting"), ("as they are", "against own past")


@dataclass
class Net:
    """One network's charger-weeks: names, truth, and the figures in both forms."""
    weeks: list[Week]
    sick: np.ndarray
    x: dict[str, np.ndarray]
    rule: dict[str, np.ndarray]  # two columns: dead share, and the neighbours' or the excess over them


def quiet(records: tuple[Record, ...], monday: date) -> float:
    """Longest spell without a session, in hours, edges of the week included."""
    at, most = datetime.combine(monday, time()), 0.0
    end = at + timedelta(days=7)
    for r in records:
        most, at = max(most, (r.start - at).total_seconds() / 3600), max(at, r.end)
    return max(most, (end - at).total_seconds() / 3600)


def against_past(ws: list[Week], x: np.ndarray) -> np.ndarray:
    """Usual spreads above the middle of the same kind of charger in up to PAST earlier weeks. NaN where fewer than ENOUGH are known."""
    rows: dict[tuple[str, date], list[int]] = defaultdict(list)
    for i, w in enumerate(ws):
        rows[w.records[0].kind, w.monday].append(i)
    out = np.full(x.shape, np.nan)
    for (kind, monday), mine in rows.items():
        old = [rows[key] for k in range(1, PAST + 1) if (key := (kind, monday - timedelta(days=7 * k))) in rows]
        if len(old) >= ENOUGH:
            seen = x[np.concatenate(old)]
            middle = np.median(seen, 0)
            spread = 1.4826 * np.median(np.abs(seen - middle), 0)
            # A figure that is nearly always the same has no spread; its mean distance from the middle stands in.
            spread = np.maximum(np.where(spread > 0, spread, np.abs(seen - middle).mean(0)), FLOOR)
            out[mine] = (x[mine] - middle) / spread
    return out


def network(source: str) -> Net:
    records = [r for r in read(source, "dev") if not held_back(Week(source, r.post, r.start.date(), (), (), None))]
    ws = weeks(source, records)
    plain = [{**week_features(w), "quiet": quiet(w.records, w.monday)} for w in ws]
    x = np.array([[f[k] for k in sorted(f)] for f in plain])
    pair = np.array([measure(w) for w in ws])
    excess = np.column_stack([pair[:, 0], pair[:, 0] - pair[:, 1]])
    own, own_pair = against_past(ws, x), against_past(ws, excess)
    keep = ~np.isnan(own).any(1)
    chosen = [w for w, k in zip(ws, keep) if k]
    return Net(chosen, np.array([w.label == ml.FAULT for w in chosen]),
               dict(zip(FIGURES, (x[keep], own[keep]))), dict(zip(FIGURES, (pair[keep], own_pair[keep]))))


def balanced(said: np.ndarray, sick: np.ndarray) -> float:
    return float((said[sick].mean() + (~said[~sick]).mean()) / 2)


def weigh(sick: np.ndarray) -> np.ndarray:
    return np.where(sick, 0.5 / sick.mean(), 0.5 / (~sick).mean())


def fit(method: str, figures: str, net: Net, rows: np.ndarray) -> Callable[[Net], np.ndarray]:
    """Learns from these rows of one network and gives something that answers for any network."""
    sick = net.sick[rows]
    if method == "rule":
        raw = figures == FIGURES[0]
        say = (lambda v, a, b: (v[:, 0] >= a) & (v[:, 0] >= b * v[:, 1])) if raw else (lambda v, a, b: (v[:, 0] >= a) & (v[:, 1] >= b))
        grid = product(GRID_SHARE, GRID_RATIO) if raw else product(GRID_OWN, GRID_OVER)
        _, a, b = max((round(balanced(say(net.rule[figures][rows], a, b), sick), 6), a, b) for a, b in grid)  # ties go to the stricter one
        answer = lambda other: say(other.rule[figures], a, b)
        answer.settings = (a, b)
        return answer
    model = DecisionTreeClassifier(max_depth=3, min_samples_leaf=30, random_state=0) if method == "small tree" else ml.make("boosting")
    model.fit(net.x[figures][rows], sick, sample_weight=weigh(sick))
    return lambda other: model.predict_proba(other.x[figures])[:, 1] >= 0.5


def at_home(method: str, figures: str, net: Net) -> np.ndarray:
    said = np.zeros(len(net.sick), bool)
    for learn, held in StratifiedGroupKFold(5, shuffle=True, random_state=0).split(net.sick, net.sick, [w.post for w in net.weeks]):
        said[held] = fit(method, figures, net, learn)(net)[held]
    return said


class Redraw:
    """Balanced scores with whole chargers and whole calendar weeks redrawn together; the same draws for every method."""

    def __init__(self, net: Net) -> None:
        _, self.r = np.unique([w.post for w in net.weeks], return_inverse=True)
        _, self.c = np.unique([w.monday for w in net.weeks], return_inverse=True)
        self.sick, rng = net.sick, np.random.default_rng(0)
        self.rows, self.cols = (rng.multinomial(n, np.full(n, 1 / n), DRAWS) for n in (self.r.max() + 1, self.c.max() + 1))

    def share(self, hit: np.ndarray, on: np.ndarray) -> np.ndarray:
        good, size = (np.zeros((self.rows.shape[1], self.cols.shape[1])) for _ in range(2))
        np.add.at(good, (self.r[on], self.c[on]), hit[on].astype(float))
        np.add.at(size, (self.r[on], self.c[on]), 1.0)
        return ((self.rows @ good) * self.cols).sum(1) / ((self.rows @ size) * self.cols).sum(1)

    def scores(self, said: np.ndarray) -> np.ndarray:
        return (self.share(said, self.sick) + self.share(~said, ~self.sick)) / 2


def ends(v: np.ndarray) -> list[float]:
    return [round(float(np.quantile(v, q)), 4) for q in (0.025, 0.975)]


def compare(home: Net, away: Net) -> dict[str, Any]:
    """Everything fixed on `home` and used on `away`."""
    draw, every, spread, out = Redraw(away), np.arange(len(home.sick)), {}, {"methods": {}, "gains": {}}
    for m, f in product(METHODS, FIGURES):
        answer = fit(m, f, home, every)
        said, own = answer(away), at_home(m, f, away)
        spread[m, f] = draw.scores(said)
        out["methods"][f"{m}, {f}"] = {"settings": getattr(answer, "settings", None), "balanced": balanced(said, away.sick), "interval": ends(spread[m, f]),
                                       "found": float(said[away.sick].mean()), "wrong_alarm_rate": float(said[~away.sick].mean()), "alarms": int(said.sum()),
                                       "alarms_right": float(away.sick[said].mean()) if said.any() else None, "fitted_at_home": balanced(own, away.sick)}
    gain = lambda a, b: {"gain": out["methods"][", ".join(a)]["balanced"] - out["methods"][", ".join(b)]["balanced"], "interval": ends(spread[a] - spread[b])}
    for m in METHODS:
        out["gains"][f"{m}: own past over carried"] = gain((m, FIGURES[1]), (m, FIGURES[0]))
    for m, f in product(METHODS[1:], FIGURES):
        out["gains"][f"{m} over rule, {f}"] = gain((m, f), ("rule", f))
    return out


def verdicts(both: list[dict[str, Any]]) -> dict[str, str]:
    """The words the plan fixed, from the two directions."""
    out = {}
    for name in both[0]["gains"]:
        low, high = zip(*(b["gains"][name]["interval"] for b in both))
        out[name] = "better" if min(low) > 0 else "worse" if max(high) < 0 else "no clear difference"
    for name in both[0]["methods"]:
        ms = [b["methods"][name] for b in both]
        out[f"carries over: {name}"] = "yes" if all(m["interval"][0] >= 0.5 + CLOSE and m["balanced"] >= m["fitted_at_home"] - CLOSE for m in ms) else "no"
    return out


def main() -> None:
    nets = {s: network(s) for s in ml.SOURCES}
    for s, n in nets.items():
        print(f"{s}: {len(n.sick)} charger-weeks, {n.sick.sum()} failing, {len({w.post for w in n.weeks})} chargers, {len({w.monday for w in n.weeks})} weeks")
    report = {f"{a} to {b}": compare(nets[a], nets[b]) for a, b in (ml.SOURCES, ml.SOURCES[::-1])}
    for way, part in report.items():
        print(f"\nfixed on {way}\nmethod | balanced | interval | found | wrong alarm rate | alarms | alarms right | fitted at home | settings")
        for name, m in part["methods"].items():
            print(name, f"{m['balanced']:.1%}", m["interval"], f"{m['found']:.0%}", f"{m['wrong_alarm_rate']:.1%}", m["alarms"], f"{m['alarms_right'] or 0:.0%}", f"{m['fitted_at_home']:.1%}", m["settings"], sep=" | ")
        for name, g in part["gains"].items():
            print(f"  {name}: {g['gain']:+.1%} {g['interval']}")
    report["verdicts"] = verdicts(list(report.values()))
    print("\n" + "\n".join(f"{k}: {v}" for k, v in report["verdicts"].items()))
    write_json(REPO / "runs" / "real-carry-dev.json", report)


if __name__ == "__main__":
    main()
