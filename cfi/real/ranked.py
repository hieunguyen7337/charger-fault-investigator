"""Practice for docs/EVERY_WEEK_PLAN.md: every charger-week is scored, and all methods raise the same number of alarms.

    uv run --group ml python -m cfi.real.ranked

In each calendar week a method flags as many chargers as the fixed rule does that week, taking its highest scores. So no
method looks better by raising more alarms, and none needs to know a later week. Reads the practice periods only.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from typing import Any, Iterator

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

from cfi.eval.common import REPO, write_json
from cfi.real import ml
from cfi.real.everyweek import NAME, everything
from cfi.real.features import week_features
from cfi.real.rule import decide, measure
from cfi.real.weeks import Week

DRAWS = 2000
MODELS = ("every-week model", "clear-week model")


def simple(week: Week, past: dict[str, float]) -> dict[str, float]:
    """Rankings that need no training. `past` holds the charger's own four weeks before."""
    mine, peers = measure(week)
    n, old = len(week.records), past["past_sessions"]
    return {"dead share": mine, "dead share over peers": mine - peers,
            "dead share, five weeks": (mine * n + max(past["past_dead"], 0.0) * old) / (n + old)}


def flag(scores: np.ndarray, ruled: np.ndarray, when: list[Any]) -> np.ndarray:
    """As many alarms as the rule in every group of `when`. Ties go to the earlier row: by kind of charger, then name."""
    out, groups = np.zeros(len(scores), bool), defaultdict(list)
    for i, key in enumerate(when):
        groups[key].append(i)
    for rows in groups.values():
        k = int(ruled[rows].sum())
        out[np.array(rows)[np.argsort(-scores[rows], kind="stable")[:k]]] = True
    return out


def gain(a: np.ndarray, b: np.ndarray, sick: np.ndarray, posts: list[str], draws: int = DRAWS) -> dict[str, float]:
    """Share of failing weeks found by `a` minus `b`, with a 95% interval from redrawing whole chargers."""
    names, at = np.unique(posts, return_inverse=True)
    diff = np.bincount(at, (a & sick).astype(float) - (b & sick), len(names))
    size = np.bincount(at, sick.astype(float), len(names))
    pick = np.random.default_rng(0).integers(0, len(names), (draws, len(names)))
    total = size[pick].sum(1)
    drawn = diff[pick].sum(1)[total > 0] / total[total > 0]
    return {"gain": float(diff.sum() / size.sum()), "low": float(np.quantile(drawn, 0.025)), "high": float(np.quantile(drawn, 0.975))}


def train(ws: list[Week], x: np.ndarray, rows: np.ndarray) -> dict[str, Any]:
    """Failing and other weeks of each source weigh the same in total, as in `cfi.real.ml`."""
    sick = np.array([ws[i].label == ml.FAULT for i in rows])
    source = np.array([ws[i].source for i in rows])
    weight, kinds = np.zeros(len(rows)), [(s, v) for s in sorted(set(source)) for v in (True, False)]
    for s, v in kinds:
        group = (source == s) & (sick == v)
        weight[group] = len(rows) / len(kinds) / max(group.sum(), 1)
    clear = [i for i in rows if ws[i].label]
    return {"every-week model": ml.make("boosting").fit(x[rows], sick, sample_weight=weight),
            "clear-week model": ml.fit(NAME, [ws[i] for i in clear], x[clear])}


def situations(ws: list[Week]) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    """(name, rows to learn from, rows to score)"""
    source, half = np.array([w.source for w in ws]), np.zeros(len(ws), bool)
    for s in ml.SOURCES:
        mondays = sorted({w.monday for w in ws if w.source == s})
        half |= np.array([w.source == s and w.monday >= mondays[len(mondays) // 2] for w in ws])
    sick = np.array([w.label == ml.FAULT for w in ws])
    for learn, held in StratifiedGroupKFold(5, shuffle=True, random_state=0).split(sick, sick, [f"{w.source}/{w.post}" for w in ws]):
        yield "new charger", learn, held
    for s in ml.SOURCES:
        yield "new operator", np.flatnonzero(source != s), np.flatnonzero(source == s)
        yield "same operator, later", np.flatnonzero((source != s) | ~half), np.flatnonzero((source == s) & half)


def main() -> None:
    argparse.ArgumentParser(prog="python -m cfi.real.ranked", description="Practice periods only.").parse_args()
    ws, x = everything("dev")
    # `everything` sorts its columns by name, so the history columns can be read back from the matrix.
    names = sorted([*week_features(ws[0]), "past_sessions", "past_dead", "last_week_dead"])
    past = [{n: float(x[i, names.index(n)]) for n in ("past_sessions", "past_dead")} for i in range(len(ws))]
    plain = [simple(w, p) for w, p in zip(ws, past)]
    sick = np.array([w.label == ml.FAULT for w in ws])
    ruled = np.array([decide(*measure(w)) == ml.FAULT for w in ws])
    scores: dict[str, dict[str, np.ndarray]] = {}
    for name, learn, score in situations(ws):
        mine = scores.setdefault(name, {m: np.full(len(ws), np.nan) for m in MODELS})
        for m, model in train(ws, x, learn).items():
            mine[m][score] = model.predict_proba(x[score])[:, 1]
    report: dict[str, Any] = {}
    for name, given in scores.items():
        for source in ml.SOURCES:
            on = np.flatnonzero([w.source == source and not np.isnan(v) for w, v in zip(ws, given[MODELS[0]])])
            part = [ws[i] for i in on]
            posts, when = [w.post for w in part], [w.monday for w in part]
            ranks = {k: np.array([plain[i][k] for i in on]) for k in plain[0]} | {m: v[on] for m, v in given.items()}
            flags = {"rule": ruled[on]} | {k: flag(v, ruled[on], when) for k, v in ranks.items()}
            report[f"{name} / {source}"] = out = {
                "weeks": len(on), "chargers": len(set(posts)), "failing": int(sick[on].sum()), "alarms": int(ruled[on].sum()), "methods": {}}
            print(f"\n{name} / {source}:", {k: v for k, v in out.items() if k != "methods"})
            for k, f in flags.items():
                hits = int((f & sick[on]).sum())
                out["methods"][k] = row = {"alarms": int(f.sum()), "right": hits / f.sum(), "found": hits / sick[on].sum(),
                                           "over_rule": gain(f, flags["rule"], sick[on], posts),
                                           "every_week_model_over_this": gain(flags[MODELS[0]], f, sick[on], posts)}
                a, b = row["over_rule"], row["every_week_model_over_this"]
                print(f"  {k:24} right {row['right']:.3f} found {row['found']:.3f}  over rule {a['gain']:+.3f} [{a['low']:+.3f}, {a['high']:+.3f}]"
                      f"  every-week model over this {b['gain']:+.3f} [{b['low']:+.3f}, {b['high']:+.3f}]")
    write_json(REPO / "runs" / "real-ranked-dev.json", report)


if __name__ == "__main__":
    main()
