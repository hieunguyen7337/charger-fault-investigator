"""The real-data suite: build cases, run the rule and the agent, score them.

    python -m cfi.real.suite build --split dev
    python -m cfi.real.suite agent --split dev --set jeju --limit 2
    python -m cfi.real.suite score --split dev
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from cfi.eval import baselines
from cfi.eval.common import REPO, read_json, write_json
from cfi.eval.run_agent import DEFAULT_COMMAND, run_split
from cfi.eval.score import INSUFFICIENT, MISSING, load_truth, wilson
from cfi.real import epfl, rule
from cfi.real.casefile import case_id, write_week
from cfi.real.sources import RAW, read
from cfi.real.weeks import LABELS, sample, weeks

SETS = ("jeju", "jiaxing", "epfl")
PER_LABEL = 30
SEED = "real-v1"
EPFL_LABELS = ("power_module_lost", "site_power_limit", "no_fault")
EPFL_RULES = (baselines.site_power_limit, baselines.power_module_lost)  # the only two whose inputs were recorded

_START = """You are investigating one EV fast charger after a complaint. You have one week of recorded data from it and
five others for comparison, available only through the tools of the "cfi" server. Start with fleet_overview.
"""
_END = """These records can never prove a cause, so give the label that is more likely than the others.
insufficient_evidence is only for when no label is more likely than another. Investigate, then call submit_diagnosis exactly once and stop.
Cite the message ids that support your answer."""
PROMPTS = {
    "sessions": _START + """
Only the start, end and energy of each session were recorded. Stop reasons, charger status, power readings, state of
charge, vehicle models and temperatures were not. So 100 percent uptime, a missing stop reason or a "-" means no data.
It does not mean good health.

The cause must be one of these labels: charger_fault, no_fault, insufficient_evidence.
charger_fault means a fault of the charger itself ended at least one in five of its sessions that week.
no_fault means all of its sessions ended normally: the car was full, or the driver or the car stopped it.
""" + _END,
    "epfl": _START + """
Power, power requested by the car, state of charge and energy were recorded each minute. Stop reasons, charger status,
voltage, current, vehicle models and temperatures were not. So 100 percent uptime or a "-" means no data. It does not
mean good health. Each station has two plugs that share its rated power when two cars charge at once; that is normal.

The cause must be one of these labels: power_module_lost, site_power_limit, no_fault, insufficient_evidence.
power_module_lost means one of the station's power modules stopped working during the week and stayed off.
site_power_limit means the station gets less power when other stations on its site are busy.
no_fault means nothing is wrong with the station.
""" + _END,
}


def folder(name: str, split: str) -> Path:
    return RAW / "cases" / f"{name}-{split}"


def truth_path(name: str, split: str) -> Path:
    return RAW / "truth" / f"{name}-{split}.jsonl"


def run_dir(who: str, name: str, split: str) -> Path:
    return REPO / "runs" / f"real-{who}-{name}-{split}"


def _lines(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _answer(name: str, split: str, cid: str, cause: str) -> None:
    out = run_dir("rule", name, split) / cid
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "diagnosis.json", {"cause": cause})


def build(split: str) -> None:
    (RAW / "truth").mkdir(parents=True, exist_ok=True)
    for name in SETS:
        target = folder(name, split)
        for old in target.glob("*.db"):
            old.unlink()
        if name == "epfl":
            truths = epfl.build(split, target)
            for t in truths:
                case = baselines.load(target / f"{t['case_id']}.db")
                fired = [f.__name__ for f in EPFL_RULES if f(case)]
                _answer(name, split, t["case_id"], fired[0] if fired else "no_fault")
        else:
            everything = weeks(name, read(name, split))
            labelled = [w for w in everything if w.label]
            pairs = [(w.label, rule.decide(*rule.measure(w))) for w in labelled]
            write_json(RAW / "truth" / f"{name}-{split}-population.json", {
                "charger_weeks": len(everything), "unclear": len(everything) - len(labelled), **rule.rates(pairs)})
            chosen = sample(labelled, PER_LABEL, SEED)
            truths = [write_week(w, target) for w in chosen]
            for w in chosen:
                _answer(name, split, case_id(w), rule.decide(*rule.measure(w)))
        truths.sort(key=lambda t: t["case_id"])
        _lines(truth_path(name, split), truths)
        print(f"{name}-{split}: {len(truths)} cases")


def mcnemar(only_a: int, only_b: int) -> float:
    n = only_a + only_b
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(only_a, only_b) + 1)) / 2**n)


def answers(who: str, name: str, split: str, truths: list[dict[str, Any]]) -> dict[str, str]:
    root = run_dir(who, name, split)
    found = {t["case_id"]: read_json(root / t["case_id"] / "diagnosis.json") for t in truths}
    return {cid: d["cause"] if isinstance(d, dict) else MISSING for cid, d in found.items()}


def summary(truths: list[dict[str, Any]], given: dict[str, str]) -> dict[str, Any]:
    """An answer of insufficient_evidence, or none, is not correct; it is also not a false alarm."""
    sick = [t for t in truths if t["cause"] != "no_fault"]
    well = [t for t in truths if t["cause"] == "no_fault"]
    found = sum(given[t["case_id"]] == t["cause"] for t in sick)
    clear = sum(given[t["case_id"]] == "no_fault" for t in well)
    correct = found + clear
    return {"n": len(truths), "correct": correct, "wilson95": wilson(correct, len(truths)),
            "faults": len(sick), "found": found, "found95": wilson(found, len(sick)),
            "healthy": len(well), "cleared": clear, "cleared95": wilson(clear, len(well)),
            "false_alarms": sum(given[t["case_id"]] not in ("no_fault", INSUFFICIENT, MISSING) for t in well),
            "insufficient": sum(v == INSUFFICIENT for v in given.values()),
            "missing": sum(v == MISSING for v in given.values())}


def score(split: str) -> dict[str, Any]:
    report: dict[str, Any] = {"split": split, "sets": {}}
    for name in SETS:
        truths = load_truth(truth_path(name, split))
        entry: dict[str, Any] = {"population": read_json(RAW / "truth" / f"{name}-{split}-population.json")}
        given = {who: answers(who, name, split, truths) for who in ("rule", "agent") if run_dir(who, name, split).is_dir()}
        for who, g in given.items():
            entry[who] = summary(truths, g)
        if len(given) == 2:
            right = {who: {t["case_id"]: g[t["case_id"]] == t["cause"] for t in truths} for who, g in given.items()}
            a = sum(right["agent"][c] and not right["rule"][c] for c in right["rule"])
            b = sum(right["rule"][c] and not right["agent"][c] for c in right["rule"])
            entry["paired"] = {"agent_only": a, "rule_only": b, "p": mcnemar(a, b)}
        entry["cases"] = [{"case_id": t["case_id"], "truth": t["cause"], **{w: g[t["case_id"]] for w, g in given.items()}}
                          for t in truths]
        report["sets"][name] = entry
    sessions = [report["sets"][n]["paired"] for n in ("jeju", "jiaxing") if "paired" in report["sets"][n]]
    if len(sessions) == 2:
        a, b = sum(s["agent_only"] for s in sessions), sum(s["rule_only"] for s in sessions)
        report["primary"] = {"agent_only": a, "rule_only": b, "p": mcnemar(a, b)}
    return report


def show(report: dict[str, Any]) -> None:
    for name, e in report["sets"].items():
        print(f"\n{name}-{report['split']}")
        if e["population"]:
            print("  rule, all labelled charger-weeks:", {k: round(v, 3) for k, v in e["population"].items()})
        for who in ("rule", "agent"):
            if who in e:
                s = e[who]
                print(f"  {who}: {s['correct']}/{s['n']} ({100 * s['wilson95'][0]:.1f} to {100 * s['wilson95'][1]:.1f}%), "
                      f"faults found {s['found']}/{s['faults']}, healthy cleared {s['cleared']}/{s['healthy']}, "
                      f"insufficient {s['insufficient']}, missing {s['missing']}")
        if "paired" in e:
            print("  paired:", e["paired"])
    if "primary" in report:
        print("\nprimary, Jeju and Jiaxing together:", report["primary"])


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.suite")
    parser.add_argument("command", choices=("build", "agent", "score"))
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--set", choices=SETS)
    parser.add_argument("--model", default="claude-sonnet-5-6")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--repeat", type=int, default=1, help="2 or 3 for the consistency runs, kept in their own folders")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--keep-config", action="store_true")
    args = parser.parse_args()
    if args.command == "build":
        build(args.split)
    elif args.command == "agent":
        for name in (args.set,) if args.set else SETS:
            on_epfl = name == "epfl"
            who = "agent" if args.repeat == 1 else f"agent-{args.repeat}"
            run_split(folder(name, args.split), run_dir(who, name, args.split), DEFAULT_COMMAND, args.jobs, args.limit,
                      model=args.model, retry_errors=args.retry_errors, keep_config=args.keep_config,
                      prompt=PROMPTS["epfl" if on_epfl else "sessions"], labels=EPFL_LABELS if on_epfl else LABELS)
    else:
        report = score(args.split)
        write_json(REPO / "runs" / f"real-score-{args.split}.json", report)
        show(report)


if __name__ == "__main__":
    main()
