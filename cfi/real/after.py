"""Questions asked after the scores were seen. They explain the result; they are not tests of it.

    python -m cfi.real.after --split test
"""
from __future__ import annotations

import argparse
import random
from collections import defaultdict
from typing import Any

from cfi.eval.common import REPO, read_json, write_json
from cfi.real import rule
from cfi.real.casefile import case_id
from cfi.real.compare import FAULT, SCORE, SETS, from_score
from cfi.real.sources import read
from cfi.real.suite import mcnemar
from cfi.real.weeks import weeks

DRAWS = 1000
OWN = ("agent", "haiku-informed", "sonnet-informed", "opus-informed", "gemini-helium-informed", "logistic", "boosting", SCORE, "rule")


def balanced(counts: list[list[int]]) -> float:
    found, sick, clear, well = (sum(c[i] for c in counts) for i in range(4))
    return (found / sick + clear / well) / 2 if sick and well else float("nan")


def by_charger(name: str, split: str, scores: dict[str, dict[str, float]]) -> dict[str, Any]:
    """Trained model minus rule on every labelled week. Whole chargers are redrawn, because weeks of one charger are alike."""
    tally: dict[str, dict[str, list[int]]] = defaultdict(lambda: {"rule": [0] * 4, SCORE: [0] * 4})
    for w in weeks(name, read(name, split)):
        if w.label:
            for who, said in (("rule", rule.decide(*rule.measure(w))), (SCORE, from_score(scores[case_id(w)][SCORE]))):
                c, sick = tally[w.post][who], w.label == FAULT
                c[0 if sick else 2] += said == w.label
                c[1 if sick else 3] += 1
    posts, rng = sorted(tally), random.Random(0)
    gain = lambda chosen: balanced([tally[p][SCORE] for p in chosen]) - balanced([tally[p]["rule"] for p in chosen])
    drawn = sorted(g for _ in range(DRAWS) if (g := gain(rng.choices(posts, k=len(posts)))) == g)
    return {"chargers": len(posts), "rule": balanced([t["rule"] for t in tally.values()]),
            SCORE: balanced([t[SCORE] for t in tally.values()]), "gain": gain(posts),
            "gain95": [drawn[int(0.025 * len(drawn))], drawn[int(0.975 * len(drawn))]]}


def pair(cases: list[dict[str, Any]], a: str, b: str) -> dict[str, Any]:
    x = sum(c[a] == c["truth"] != c[b] for c in cases)
    y = sum(c[b] == c["truth"] != c[a] for c in cases)
    return {"only_first": x, "only_second": y, "p": mcnemar(x, y)}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.after")
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    split = parser.parse_args().split
    report, scores = read_json(REPO / "runs" / f"real-compare-{split}.json"), read_json(REPO / "runs" / f"real-ml-{split}.json")
    cases = [{**c, "set": n} for n in SETS for c in report["sets"][n]["cases"]]
    sizes = {case_id(w): rule.dead_share(w.records) for n in SETS for w in weeks(n, read(n, split)) if w.label}
    wrong = lambda c: sum(c[m] != c["truth"] for m in OWN)
    sick = [c for c in cases if c["truth"] == FAULT]
    hard = [c for c in sick if wrong(c) == len(OWN)]
    answered = [c for c in cases if c["gemini-neon-informed"] != "missing"]
    out = {
        "trained_minus_rule_all_weeks": {n: by_charger(n, split, scores) for n in SETS},
        "facts_in_the_prompt": {m: pair(cases, f"{m}-informed", m) for m in ("haiku", "sonnet")},
        "failing_cases": len(sick), "missed_by_all": len(hard),
        "missed_by_all_dead_share": sorted(round(sizes[c["case_id"]], 3) for c in hard),
        "healthy_cases_wrong_for_most": sum(c["truth"] != FAULT and wrong(c) > len(OWN) / 2 for c in cases),
        "gemini_neon_answered_only": {"cases": len(answered), **{
            m: sum(c[m] == c["truth"] for c in answered) for m in ("gemini-neon-informed", *OWN)}},
    }
    write_json(REPO / "runs" / f"real-after-{split}.json", out)
    for k, v in out.items():
        print(k, v)


if __name__ == "__main__":
    main()
