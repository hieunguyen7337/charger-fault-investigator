"""Every method on the same Jeju and Jiaxing cases, each paired with the rule. Needs `runs/real-ml-<split>.json`.

    python -m cfi.real.compare --split dev

The main test of the plan stays in `python -m cfi.real.suite score`. All figures here are secondary.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from typing import Any

from cfi.eval.common import REPO, read_json, write_json
from cfi.eval.score import INSUFFICIENT, MISSING, load_truth
from cfi.real import rule
from cfi.real.casefile import case_id
from cfi.real.sources import OTHER, Record, read
from cfi.real.suite import answers, mcnemar, run_dir, summary, truth_path
from cfi.real.weeks import LABELS, Week, label, weeks

SETS = ("jeju", "jiaxing")
FAULT, FINE = LABELS
TRAINED = ("logistic", "boosting", "boosting-history", "boosting-jeju-only")
ASKED = ("agent", "haiku", "sonnet", "haiku-informed", "sonnet-informed", "opus-informed", "gemini-helium-informed",
         "gemini-neon-informed", "sonnet-informed-ml")
UNSURE = (0.2, 0.8)  # between these the trained model passes the case on
SCORE = "boosting-history"
HELPER = "sonnet-informed"  # the language model in the gate and the vote
# Jiaxing causes that the paper files under the charger but that may be the car's or the driver's.
NOT_CLEARLY_CHARGER = ("BMS failure", "Faulty charging connection")
REPEATS = ("agent", "agent-2", "agent-3")


def from_score(p: float) -> str:
    return FAULT if p >= 0.5 else FINE


def gate(p: float, asked: str) -> str:
    """The trained model answers when it is sure; otherwise the language model does."""
    return from_score(p) if p < UNSURE[0] or p > UNSURE[1] else asked


def vote(*given: str) -> str:
    """The label that more than half of the methods gave."""
    for name in LABELS:
        if 2 * given.count(name) > len(given):
            return name
    return INSUFFICIENT


def holm(p: dict[str, float]) -> dict[str, float]:
    out, worst = {}, 0.0
    for i, name in enumerate(sorted(p, key=lambda n: p[n])):
        worst = max(worst, min(1.0, p[name] * (len(p) - i)))
        out[name] = worst
    return out


def auc(sick: list[float], well: list[float]) -> float | None:
    """Chance that a failing week scores higher than a healthy one."""
    if not sick or not well:
        return None
    return sum((a > b) + (a == b) / 2 for a in sick for b in well) / (len(sick) * len(well))


def strict_label(records: tuple[Record, ...]) -> str | None:
    return label(tuple(replace(r, outcome=OTHER) if r.reason in NOT_CLEARLY_CHARGER else r for r in records))


def paired(truths: list[dict[str, Any]], a: dict[str, str], b: dict[str, str]) -> dict[str, Any]:
    first = sum(a[t["case_id"]] == t["cause"] != b[t["case_id"]] for t in truths)
    second = sum(b[t["case_id"]] == t["cause"] != a[t["case_id"]] for t in truths)
    return {"only_this": first, "only_rule": second, "p": mcnemar(first, second)}


def methods(name: str, split: str, truths: list[dict[str, Any]], scores: dict[str, dict[str, float]]) -> dict[str, dict[str, str]]:
    ids = [t["case_id"] for t in truths]
    given = {w: answers(w, name, split, truths) for w in ("rule", *ASKED) if all(run_dir(w, n, split).is_dir() for n in SETS)}
    given |= {m: {c: from_score(scores[c][m]) for c in ids} for m in TRAINED}
    for who in (HELPER, "agent"):
        if who in given:
            given[f"gate-{who}"] = {c: gate(scores[c][SCORE], given[who][c]) for c in ids}
    if HELPER in given:
        given["vote"] = {c: vote(given["rule"][c], given[SCORE][c], given[HELPER][c]) for c in ids}
    return given


def costs(who: str, split: str) -> dict[str, float] | None:
    found = [r for n in SETS for f in run_dir(who, n, split).glob("*/result.json") if (r := read_json(f))]
    if not found:
        return None
    return {"cases": len(found), "usd": round(sum(r.get("cost_usd") or 0 for r in found), 4),
            "seconds_per_case": round(sum(r.get("wall_s") or 0 for r in found) / len(found), 1),
            "errors": sum(r["status"] == "error" for r in found),
            "asked_again": sum((r.get("attempts") or 1) - 1 for r in found)}


def population(labelled: list[tuple[Week, str]], scores: dict[str, dict[str, float]]) -> dict[str, Any]:
    """Every labelled week, where failing weeks are as rare as they are in the records."""
    out = {"rule": rule.rates([(truth, rule.decide(*rule.measure(w))) for w, truth in labelled])}
    for m in TRAINED:
        p = [(truth, scores[case_id(w)][m]) for w, truth in labelled]
        out[m] = {**rule.rates([(truth, from_score(v)) for truth, v in p]),
                  "auc": auc([v for t, v in p if t == FAULT], [v for t, v in p if t == FINE])}
    return out


def agreement(name: str, split: str, truths: list[dict[str, Any]]) -> dict[str, int] | None:
    given = [answers(w, name, split, truths) for w in REPEATS if run_dir(w, name, split).is_dir()]
    if len(given) < len(REPEATS):
        return None
    ids = [t["case_id"] for t in truths if (run_dir(REPEATS[1], name, split) / t["case_id"]).is_dir()]
    return {"cases": len(ids), "all_three_agree": sum(len({g[c] for g in given}) == 1 for c in ids),
            "missing": sum(g[c] == MISSING for g in given for c in ids)}


def unfinished(split: str) -> list[str]:
    """Methods without a result for every case, so that a half-finished run is never scored."""
    out = []
    for who in ASKED:
        for name in SETS:
            ids = [t["case_id"] for t in load_truth(truth_path(name, split))]
            done = sum((run_dir(who, name, split) / c / "result.json").is_file() for c in ids)
            if done < len(ids):
                out.append(f"{who} {name} {done}/{len(ids)}")
    return out


def compare(split: str) -> dict[str, Any]:
    scores = read_json(REPO / "runs" / f"real-ml-{split}.json")
    report: dict[str, Any] = {"split": split, "sets": {}}
    everything: list[dict[str, Any]] = []
    merged: dict[str, dict[str, str]] = {}
    for name in SETS:
        truths = load_truth(truth_path(name, split))
        labelled = [w for w in weeks(name, read(name, split)) if w.label]
        given = methods(name, split, truths, scores)
        entry = {"methods": {m: summary(truths, g) for m, g in given.items()},
                 "population": population([(w, w.label) for w in labelled], scores), "agreement": agreement(name, split, truths)}
        if name == "jiaxing":
            strict = {case_id(w): strict_label(w.records) for w in labelled}
            left = [t for t in truths if strict[t["case_id"]] == t["cause"]]
            entry["strict"] = {"dropped": len(truths) - len(left), "methods": {
                m: summary(left, {t["case_id"]: g[t["case_id"]] for t in left}) for m, g in given.items()},
                               "paired": {m: paired(left, g, given["rule"]) for m, g in given.items() if m != "rule"},
                               "population": population([(w, s) for w in labelled if (s := strict[case_id(w)])], scores)}
        entry["cases"] = [{"case_id": t["case_id"], "truth": t["cause"], "score": scores[t["case_id"]][SCORE],
                           **{m: g[t["case_id"]] for m, g in given.items()}} for t in truths]
        report["sets"][name] = entry
        everything += truths
        for m, g in given.items():
            merged.setdefault(m, {}).update(g)
    report["together"] = {m: summary(everything, g) for m, g in merged.items()}
    tests = {m: paired(everything, g, merged["rule"]) for m, g in merged.items() if m != "rule"}
    adjusted = holm({m: t["p"] for m, t in tests.items() if m != "agent"})  # agent against rule is the main test
    report["paired"] = {m: {**t, "p_holm": adjusted.get(m)} for m, t in tests.items()}
    report["costs"] = {m: c for m in ASKED if (c := costs(m, split))}
    return report


def show(report: dict[str, Any]) -> None:
    def row(m: str, s: dict[str, Any], tail: str = "") -> None:
        print(f"  {m:20} {s['correct']:3}/{s['n']:<4} {100 * s['wilson95'][0]:4.0f} to {100 * s['wilson95'][1]:3.0f}%  "
              f"found {s['found']}/{s['faults']}  cleared {s['cleared']}/{s['healthy']}  "
              f"unsure {s['insufficient']}  missing {s['missing']}{tail}")

    print("both sets; p is against the rule, then after the Holm correction")
    for m, s in sorted(report["together"].items(), key=lambda x: -x[1]["correct"]):
        t = report["paired"].get(m)
        row(m, s, f"  +{t['only_this']} -{t['only_rule']}  p {t['p']:.3f} {t['p_holm'] if t['p_holm'] is None else round(t['p_holm'], 3)}" if t else "")
    for name, e in report["sets"].items():
        for title, part in ((name, e), (f"{name}, stricter label, {e['strict']['dropped']} cases dropped", e["strict"])) if "strict" in e else ((name, e),):
            print(f"\n{title}")
            for m, s in part["methods"].items():
                row(m, s)
            print("  every labelled week:")
            for m, r in part["population"].items():
                print(f"    {m:20} found {r['found']}/{r['failing']}  false alarms {r['false_alarms']}/{r['healthy']}  "
                      f"alarms right {r['alarms_right']:.2f}" + (f"  AUC {r['auc']:.3f}" if "auc" in r else ""))
        print("  three agent runs:", e["agreement"])
    print("\ncosts:", *(f"  {m}: {c}" for m, c in report["costs"].items()), sep="\n")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.compare")
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    split = parser.parse_args().split
    if waiting := unfinished(split):
        if split == "test":
            parser.exit(1, "not scored, these runs are not finished: " + ", ".join(waiting) + "\n")
        print("unfinished practice runs count as missing:", ", ".join(waiting))
    report = compare(split)
    write_json(REPO / "runs" / f"real-compare-{report['split']}.json", report)
    show(report)


if __name__ == "__main__":
    main()
