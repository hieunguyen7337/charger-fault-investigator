"""Trained models on charger-weeks. Fitted on the dev periods only; needs the `ml` dependency group (scikit-learn).

    python -m cfi.real.ml                 cross-validate on dev, every charger in one fold only
    python -m cfi.real.ml --split test    fit on all of dev, write a score for every labelled test week, print none

Scores for dev come from the folds, so no charger is ever scored by a model that has seen it.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from cfi.eval.common import REPO, write_json
from cfi.real.casefile import case_id
from cfi.real.features import History, week_features
from cfi.real.rule import decide, measure
from cfi.real.sources import read
from cfi.real.weeks import Week, weeks

SOURCES = ("jeju", "jiaxing")
FAULT = "charger_fault"
# name: (model, uses earlier weeks, sources it learns from)
MODELS = {
    "logistic": ("logistic", False, SOURCES),
    "boosting": ("boosting", False, SOURCES),
    "boosting-history": ("boosting", True, SOURCES),
    "boosting-jeju-only": ("boosting", False, ("jeju",)),
}


def make(kind: str) -> Any:
    if kind == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, alpha=10.0))
    return HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_leaf_nodes=8,
                                          min_samples_leaf=30, l2_regularization=1.0, random_state=0)


def table(split: str, source: str, before: str | None = None) -> tuple[list[Week], list[dict[str, float]], History]:
    """Labelled weeks with their plain features. `before` adds an earlier split's records to the history only."""
    records = read(source, split)
    past = History((read(source, before) if before else []) + records)
    chosen = [w for w in weeks(source, records) if w.label]
    return chosen, [week_features(w) for w in chosen], past


def matrix(ws: list[Week], plain: list[dict[str, float]], past: dict[str, History], history: bool) -> np.ndarray:
    rows = [{**f, **past[w.source].features(w)} if history else f for w, f in zip(ws, plain)]
    return np.array([[r[k] for k in sorted(r)] for r in rows])


def weights(ws: list[Week]) -> np.ndarray:
    """Failing and healthy weeks of each source count the same in total. The share of failing weeks differs hugely
    between sources, and a model must not learn that share as a sign of a fault."""
    size = Counter((w.source, w.label) for w in ws)
    return np.array([len(ws) / len(size) / size[w.source, w.label] for w in ws])


def fit(name: str, ws: list[Week], x: np.ndarray) -> Any:
    kind, _, learn = MODELS[name]
    keep = np.array([w.source in learn for w in ws])
    y = np.array([w.label == FAULT for w in ws])
    model, extra = make(kind), weights([w for w, k in zip(ws, keep) if k])
    key = "logisticregression__sample_weight" if kind == "logistic" else "sample_weight"
    model.fit(x[keep], y[keep], **{key: extra})
    return model


def score_path(split: str) -> Path:
    return REPO / "runs" / f"real-ml-{split}.json"


def gather(split: str) -> tuple[list[Week], list[dict[str, float]], dict[str, History]]:
    parts = [table(split, s, "dev" if split == "test" else None) for s in SOURCES]
    return [w for p in parts for w in p[0]], [f for p in parts for f in p[1]], {s: p[2] for s, p in zip(SOURCES, parts)}


def fold_scores(ws: list[Week], plain: list[dict[str, float]], past: dict[str, History]) -> dict[str, np.ndarray]:
    y = np.array([w.label == FAULT for w in ws])
    groups = np.array([f"{w.source}/{w.post}" for w in ws])
    folds = list(StratifiedGroupKFold(5, shuffle=True, random_state=0).split(plain, y, groups))
    scores = {}
    for name, (_, history, _) in MODELS.items():
        x, p = matrix(ws, plain, past, history), np.zeros(len(ws))
        for train, held in folds:
            p[held] = fit(name, [ws[i] for i in train], x[train]).predict_proba(x[held])[:, 1]
        scores[name] = p
    return scores


def later_scores(ws: list[Week], plain: list[dict[str, float]], past: dict[str, History]) -> dict[str, np.ndarray]:
    old, old_plain, old_past = gather("dev")
    return {name: fit(name, old, matrix(old, old_plain, old_past, history)).predict_proba(
        matrix(ws, plain, past, history))[:, 1] for name, (_, history, _) in MODELS.items()}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.ml")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    split = parser.parse_args().split
    ws, plain, past = gather(split)
    scores = (fold_scores if split == "dev" else later_scores)(ws, plain, past)
    write_json(score_path(split), {case_id(w): {n: round(float(p[i]), 6) for n, p in scores.items()} for i, w in enumerate(ws)})
    print(f"{split}: {len(ws)} labelled weeks scored")
    if split == "dev":
        show(ws, scores)


def show(ws: list[Week], scores: dict[str, np.ndarray]) -> None:
    y = np.array([w.label == FAULT for w in ws])
    scores = {**scores, "rule": np.array([decide(*measure(w)) == FAULT for w in ws], float)}
    print("five folds by charger; balanced = mean of faults found and healthy cleared, at 0.5")
    for source in SOURCES:
        on = np.array([w.source == source for w in ws])
        print(f"{source}: {int(y[on].sum())} failing, {int((~y[on]).sum())} healthy")
        for name, p in scores.items():
            found, clear = (p[on & y] >= 0.5).mean(), (p[on & ~y] < 0.5).mean()
            print(f"  {name:20} balanced {(found + clear) / 2:.3f}  found {found:.3f}  cleared {clear:.3f}  "
                  f"ROC AUC {roc_auc_score(y[on], p[on]):.3f}  average precision {average_precision_score(y[on], p[on]):.3f}")


if __name__ == "__main__":
    main()
