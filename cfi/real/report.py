"""Writes the tables of docs/RESULTS_REAL.md from the score files, so that no figure is copied by hand.

    python -m cfi.real.report --split test     replaces the text between the markers, saves answers to results/real
"""
from __future__ import annotations

import argparse
import json
from typing import Any

from cfi.eval.common import REPO, read_json

DOC = REPO / "docs" / "RESULTS_REAL.md"
BEGIN, END = "<!-- tables: begin -->", "<!-- tables: end -->"
KIND = {
    "rule": "fixed rule", "agent": "agent with tools", "logistic": "trained", "boosting": "trained", "boosting-history": "trained",
    "boosting-jeju-only": "trained", "haiku": "asked once", "sonnet": "asked once", "haiku-informed": "asked once",
    "sonnet-informed": "asked once", "opus-informed": "asked once", "gemini-helium-informed": "asked once",
    "gemini-neon-informed": "asked once", "sonnet-informed-ml": "mixed", "gate-sonnet-informed": "mixed", "gate-agent": "mixed",
    "vote": "mixed",
}
NAMES = {"jeju": "Jeju", "jiaxing": "Jiaxing", "epfl": "EPFL"}


def p_text(p: float | None) -> str:
    return "" if p is None else "under 0.001" if p < 0.001 else f"{p:.3f}"


def table(head: list[str], rows: list[list[Any]]) -> str:
    return "\n".join("| " + " | ".join(str(c) for c in r) + " |" for r in [head, ["---"] * len(head), *rows])


def result(s: dict[str, Any]) -> list[str]:
    low, high = s["wilson95"]
    return [f"{s['correct']}/{s['n']} = {100 * s['correct'] / s['n']:.1f}%", f"{100 * low:.0f} to {100 * high:.0f}"]


def tables(main: dict[str, Any], more: dict[str, Any]) -> str:
    out = ["### The main test: rule against agent"]
    rows = []
    for name, e in main["sets"].items():
        for who in ("rule", "agent"):
            s = e[who]
            rows.append([NAMES[name], who, *result(s), f"{s['found']}/{s['faults']}", f"{s['cleared']}/{s['healthy']}",
                         s["insufficient"], s["missing"]])
    out.append(table(["set", "method", "correct", "95% interval", "faults found", "healthy cleared", "unsure", "missing"], rows))
    m = main["primary"]
    out.append(f"Jeju and Jiaxing together: the agent alone was right on {m['agent_only']} cases, the rule alone on {m['rule_only']}. "
               f"Exact McNemar p {'= ' * (m['p'] >= 0.001)}{p_text(m['p'])}.")

    out.append("### Every method on the same 120 cases")
    rows = []
    for who, s in sorted(more["together"].items(), key=lambda x: -x[1]["correct"]):
        t = more["paired"].get(who, {})
        by_set = [f"{more['sets'][n]['methods'][who]['correct']}/{more['sets'][n]['methods'][who]['n']}" for n in more["sets"]]
        rows.append([who, KIND[who], *result(s), *by_set, f"{s['found']}/{s['faults']}", f"{s['cleared']}/{s['healthy']}",
                     f"+{t['only_this']} -{t['only_rule']}" if t else "", p_text(t.get("p")), p_text(t.get("p_holm"))])
    out.append(table(["method", "kind", "correct", "95% interval", *(NAMES[n] for n in more["sets"]), "faults found",
                      "healthy cleared", "against the rule", "p", "p, corrected"], rows))

    out.append("### Every labelled charger-week, at the real rate of failing weeks")
    rows = [[NAMES[n], who, f"{r['found']}/{r['failing']} = {100 * r['sensitivity']:.0f}%",
             f"{r['false_alarms']}/{r['healthy']} = {100 * (1 - r['specificity']):.1f}%", f"{100 * r['alarms_right']:.0f}%",
             f"{r['auc']:.3f}" if r.get("auc") else ""]
            for n, e in more["sets"].items() for who, r in e["population"].items()]
    out.append(table(["set", "method", "failing weeks found", "false alarms", "alarms that were right", "ROC AUC"], rows))

    strict = more["sets"]["jiaxing"]["strict"]
    out.append(f"### Jiaxing with the stricter label ({strict['dropped']} cases dropped)")
    rows = [[who, *result(s), f"{s['found']}/{s['faults']}", f"{s['cleared']}/{s['healthy']}", p_text(strict["paired"].get(who, {}).get("p"))]
            for who, s in sorted(strict["methods"].items(), key=lambda x: -x[1]["correct"])]
    out.append(table(["method", "correct", "95% interval", "faults found", "healthy cleared", "p against the rule, not corrected"], rows))

    out.append("### Does the agent repeat itself?")
    rows = [[NAMES[n], f"{a['all_three_agree']}/{a['cases']}", a["missing"]] for n, e in more["sets"].items() if (a := e["agreement"])]
    out.append(table(["set", "all three runs gave the same label", "missing answers"], rows))

    out.append("### Cost and speed")
    rows = [[who, c["cases"], f"{c['usd']:.2f}" if c["usd"] else "not reported", c["seconds_per_case"], c["asked_again"], c["errors"]]
            for who, c in more["costs"].items()]
    out.append(table(["method", "cases", "USD at list price", "seconds per case", "asked again after an error", "still an error"], rows))
    return "\n\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.report")
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    split = parser.parse_args().split
    first, more = (read_json(REPO / "runs" / f"real-{k}-{split}.json") for k in ("score", "compare"))
    text = tables(first, more)
    if split == "dev":  # practice figures are never written into the results
        print(text)
        return
    before, rest = DOC.read_text(encoding="utf-8").split(BEGIN)
    DOC.write_text(f"{before}{BEGIN}\n{text}\n{END}{rest.split(END)[1]}", encoding="utf-8")
    target = REPO / "results" / "real"
    target.mkdir(parents=True, exist_ok=True)
    for name, e in {**{n: main_set for n, main_set in first["sets"].items() if n == "epfl"}, **more["sets"]}.items():
        (target / f"{name}-{split}.jsonl").write_text("".join(json.dumps(c) + "\n" for c in e["cases"]), encoding="utf-8")


if __name__ == "__main__":
    main()
