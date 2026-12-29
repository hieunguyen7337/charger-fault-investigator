"""Practice for docs/EVERY_WEEK_PLAN.md: every charger-week is scored, and all methods raise the same number of alarms.

    uv run --group ml python -m cfi.real.ranked
    uv run --group ml python -m cfi.real.ranked --refit 25     also teach the model on redrawn chargers

In each calendar week every ranking flags the same share of the chargers, its highest scores first. So no method looks better
by raising more alarms, and none needs to know a later week. Reads the practice periods only.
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
BUDGETS = (0.05, 0.10, 0.20)  # share of the chargers scored in a week that someone can go and check
MAIN = 0.10
MODELS = ("every-week model", "clear-week model")


def simple(week: Week, past: dict[str, float]) -> dict[str, float]:
    """Rankings that need no training. `past` holds the charger's own four weeks before."""
    mine, peers = measure(week)
    n, old = len(week.records), past["past_sessions"]
    return {"dead share": mine, "dead share over peers": mine - peers,
            "dead share, five weeks": (mine * n + max(past["past_dead"], 0.0) * old) / (n + old)}


def flag(scores: np.ndarray, when: list[Any], budget: float | np.ndarray) -> np.ndarray:
    """The highest scores in every group of `when`: a share of the group, at least one, or as many as an array of alarms has there.
    Ties go to the earlier row: by kind of charger, then name."""
    out, groups = np.zeros(len(scores), bool), defaultdict(list)
    for i, key in enumerate(when):
        groups[key].append(i)
    for rows in groups.values():
        k = max(1, int(budget * len(rows) + 0.5)) if isinstance(budget, float) else int(budget[rows].sum())
        out[np.array(rows)[np.argsort(-scores[rows], kind="stable")[:k]]] = True
    return out


def gain(a: np.ndarray, b: np.ndarray, sick: np.ndarray, posts: list[str], when: list[Any], draws: int = DRAWS) -> dict[str, float]:
    """Share of failing weeks found by `a` minus `b`. The 95% interval redraws whole chargers and whole calendar weeks together;
    `sd_chargers` is the spread if only chargers are redrawn, which is too small."""
    (rows, r), (cols, c) = np.unique(posts, return_inverse=True), np.unique(when, return_inverse=True)
    diff, size = np.zeros((len(rows), len(cols))), np.zeros((len(rows), len(cols)))
    np.add.at(diff, (r, c), (a & sick).astype(float) - (b & sick))
    np.add.at(size, (r, c), sick.astype(float))
    rng = np.random.default_rng(0)
    by_row = rng.multinomial(len(rows), np.full(len(rows), 1 / len(rows)), draws)
    by_col = rng.multinomial(len(cols), np.full(len(cols), 1 / len(cols)), draws)

    def spread(w: np.ndarray, v: np.ndarray) -> np.ndarray:
        total = ((w @ size) * v).sum(1)
        return ((w @ diff) * v).sum(1)[total > 0] / total[total > 0]

    both = spread(by_row, by_col)
    return {"gain": float(diff.sum() / size.sum()), "low": float(np.quantile(both, 0.025)), "high": float(np.quantile(both, 0.975)),
            "sd": float(both.std()), "sd_chargers": float(spread(by_row, np.ones_like(by_col)).std())}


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


def refit(ws: list[Week], x: np.ndarray, sick: np.ndarray, dead: np.ndarray, times: int) -> dict[str, list[float]]:
    """How far the gain over the plain ranking moves when the model learns from redrawn chargers."""
    out: dict[str, list[float]] = defaultdict(list)
    names = [f"{w.source}/{w.post}" for w in ws]
    for name, learn, score in situations(ws):
        if name == "new charger":
            continue
        when, own = [ws[i].monday for i in score], defaultdict(list)
        for i in learn:
            own[names[i]].append(i)
        plain = flag(dead[score], when, MAIN)
        for seed in range(times):
            drawn = np.random.default_rng(seed).choice(sorted(own), len(own))
            model = train(ws, x, np.concatenate([own[n] for n in drawn]))["every-week model"]
            hits = flag(model.predict_proba(x[score])[:, 1], when, MAIN) & sick[score]
            out[f"{name} / {ws[score[0]].source}"].append((int(hits.sum()) - int((plain & sick[score]).sum())) / int(sick[score].sum()))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.ranked", description="Practice periods only.")
    parser.add_argument("--refit", type=int, default=0)
    times = parser.parse_args().refit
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
            part, ill = [ws[i] for i in on], sick[on]
            posts, when = [w.post for w in part], [w.monday for w in part]
            ranks = {k: np.array([plain[i][k] for i in on]) for k in plain[0]} | {m: v[on] for m, v in given.items()}
            report[f"{name} / {source}"] = out = {"weeks": len(on), "calendar_weeks": len(set(when)), "chargers": len(set(posts)),
                                                  "failing": int(ill.sum()), "rule_alarms": int(ruled[on].sum()), "budgets": {}}
            print(f"\n{name} / {source}:", {k: v for k, v in out.items() if k != "budgets"})
            for budget in (*BUDGETS, "as the rule"):
                flags = {k: flag(v, when, ruled[on] if budget == "as the rule" else budget) for k, v in ranks.items()}
                if budget == "as the rule":
                    flags["rule"] = ruled[on]
                out["budgets"][str(budget)] = {k: {"alarms": int(f.sum()), "right": float((f & ill).sum() / f.sum()),
                                                   "found": float((f & ill).sum() / ill.sum()),
                                                   "model_over_this": gain(flags[MODELS[0]], f, ill, posts, when)} for k, f in flags.items()}
                d = out["budgets"][str(budget)]
                g = d["dead share"]["model_over_this"]
                print(f"  {budget}: alarms {d['dead share']['alarms']}, found:", {k: round(v["found"], 3) for k, v in d.items()},
                      f"\n     model minus dead share {g['gain']:+.3f} [{g['low']:+.3f}, {g['high']:+.3f}] sd {g['sd']:.4f}, chargers only {g['sd_chargers']:.4f}")
    if times:
        report["refit"] = refit(ws, x, sick, np.array([p["dead share"] for p in plain]), times)
        for k, v in report["refit"].items():
            print(f"refit {k}: mean {np.mean(v):+.3f}, from {min(v):+.3f} to {max(v):+.3f}")
    write_json(REPO / "runs" / "real-ranked-dev.json", report)


if __name__ == "__main__":
    main()
