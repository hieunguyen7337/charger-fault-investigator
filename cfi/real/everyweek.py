"""Rule and trained model on EVERY charger-week, also the unclear ones that the labelled tables leave out.

    uv run --group ml python -m cfi.real.everyweek --split dev
    uv run --group ml python -m cfi.real.everyweek --split test

Written on 29 December 2026, after the scores were known and after a review by another session. It checks a published figure.
The test periods had been used by then, so nothing it prints is a fresh test.
"""
from __future__ import annotations

import argparse
import hashlib
from typing import Any

import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from cfi.eval.common import REPO, write_json
from cfi.real import ml
from cfi.real.features import History, week_features
from cfi.real.rule import decide, measure
from cfi.real.sources import read
from cfi.real.weeks import Week, weeks

NAME = "boosting-history"


def held_back(week: Week) -> bool:
    """Chargers that another project keeps closed for a question of its own. They are not scored on the test period."""
    post = week.post if week.source == "jiaxing" else "/".join(week.post.split("/")[:2])
    return int(hashlib.sha256(f"v1:{week.source}:{post}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < 0.20


def top(scores: np.ndarray, k: int) -> np.ndarray:
    """The k highest scores, so that two methods can be compared at the same number of alarms."""
    out = np.zeros(len(scores), bool)
    out[np.argsort(-scores, kind="stable")[:k]] = True
    return out


def alarms(raised: np.ndarray, sick: np.ndarray) -> dict[str, Any]:
    hits = int((raised & sick).sum())
    return {"alarms": int(raised.sum()), "right": hits / max(int(raised.sum()), 1), "found": hits / max(int(sick.sum()), 1)}


def everything(split: str) -> tuple[list[Week], np.ndarray]:
    ws, plain, past = [], [], {}
    for source in ml.SOURCES:
        records = read(source, split)
        past[source] = History((read(source, "dev") if split == "test" else []) + records)
        ws += (mine := weeks(source, records))
        plain += [week_features(w) for w in mine]
    return ws, ml.matrix(ws, plain, past, True)


def scores(split: str, ws: list[Week], x: np.ndarray) -> dict[str, np.ndarray]:
    """`as published` learns from labelled dev weeks only. `trained on every week` is an idea for later, so on dev only."""
    if split == "test":
        old, old_x = everything("dev")
        keep = [i for i, w in enumerate(old) if w.label]
        return {"as published": ml.fit(NAME, [old[i] for i in keep], old_x[keep]).predict_proba(x)[:, 1]}
    sick = np.array([w.label == ml.FAULT for w in ws])
    source = np.array([w.source for w in ws])
    out = {"as published": np.zeros(len(ws)), "trained on every week": np.zeros(len(ws))}
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=0)
    for train, held in folds.split(x, sick, [f"{w.source}/{w.post}" for w in ws]):
        keep = [i for i in train if ws[i].label]
        out["as published"][held] = ml.fit(NAME, [ws[i] for i in keep], x[keep]).predict_proba(x[held])[:, 1]
        weight = np.zeros(len(train))
        for s in ml.SOURCES:
            for value in (True, False):
                group = (source[train] == s) & (sick[train] == value)
                weight[group] = len(train) / 4 / group.sum()
        out["trained on every week"][held] = ml.make("boosting").fit(
            x[train], sick[train], sample_weight=weight).predict_proba(x[held])[:, 1]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.everyweek")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    split = parser.parse_args().split
    ws, x = everything(split)
    given = scores(split, ws, x)
    sick, clear = np.array([w.label == ml.FAULT for w in ws]), np.array([w.label is not None for w in ws])
    ruled = np.array([decide(*measure(w)) == ml.FAULT for w in ws])
    open_ = np.array([split == "dev" or not held_back(w) for w in ws])
    report: dict[str, Any] = {}
    for source in ml.SOURCES:
        on = open_ & np.array([w.source == source for w in ws])
        k = int(ruled[on].sum())
        report[source] = part = {
            "weeks": int(on.sum()), "failing": int(sick[on].sum()), "healthy": int((on & clear & ~sick).sum()),
            "unclear": int((on & ~clear).sum()), "chargers": len({w.post for w, o in zip(ws, on) if o}),
            "rule": alarms(ruled[on], sick[on]) | {"unclear_flagged": float(ruled[on & ~clear].mean())}, "models": {}}
        for name, p in given.items():
            part["models"][name] = {
                "auc_labelled": roc_auc_score(sick[on & clear], p[on & clear]), "auc_every_week": roc_auc_score(sick[on], p[on]),
                "at_rule_alarms": alarms(top(p[on], k), sick[on]), "at_half": alarms(p[on] >= 0.5, sick[on]),
                "unclear_flagged": float((p[on & ~clear] >= 0.5).mean())}
        print(source, {n: v for n, v in part.items() if n != "models"})
        for name, m in part["models"].items():
            print("  ", name, m)
    write_json(REPO / "runs" / f"real-everyweek-{split}.json", report)


if __name__ == "__main__":
    main()
