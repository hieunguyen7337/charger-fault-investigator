"""Scores a run against the truth. The only module in cfi.eval that opens data/truth."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from cfi.eval.common import REPO, read_json, write_json
from cfi.labels import CAUSES
from cfi.mcp.db import CaseDB, epoch

NO_DISPATCH = ("vehicle_side_limit", "site_power_limit", "no_fault")
INSUFFICIENT = "insufficient_evidence"
MISSING = "missing"


def wilson(successes: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return max(0.0, (centre - half) / scale), min(1.0, (centre + half) / scale)


def load_truth(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def active_windows(truth: dict[str, Any]) -> list[tuple[float, float]] | None:
    """The truth's active windows, or None when it gives none (the whole case window then counts)."""
    for key in ("active_windows", "windows", "active_window", "window"):
        value = truth.get(key)
        if value:
            break
    else:
        return None
    if isinstance(value, dict) or (isinstance(value, list) and len(value) == 2 and isinstance(value[0], str)):
        value = [value]
    spans = []
    for item in value:
        a, b = (item["start"], item["end"]) if isinstance(item, dict) else item
        spans.append((epoch(a), epoch(b)))
    return spans


def check_evidence(truth: dict[str, Any], diagnosis: dict[str, Any], db_path: Path) -> tuple[int, int]:
    """(good, cited). A peer's message counts only if the run compared that peer."""
    ids = sorted(set(diagnosis.get("evidence_message_ids") or []))  # a message cited twice is one citation
    if not ids:
        return 0, 0
    db = CaseDB(db_path)
    station = truth.get("station") or truth.get("station_id") or db.meta()["station_in_question"]
    allowed = {station, *diagnosis.get("peers_compared", [])}
    spans = active_windows(truth) or [db.window()]
    marks = ",".join("?" * len(ids))
    good = sum(
        r["station_id"] in allowed and any(a <= epoch(r["ts"]) <= b for a, b in spans)
        for r in db.rows(f"SELECT station_id, ts FROM messages WHERE id IN ({marks})", ids)
    )
    return good, len(ids)


def score(truths: list[dict[str, Any]], run_dir: Path, cases_dir: Path) -> dict[str, Any]:
    cases, confusion = [], Counter()
    good_total, cited_total, shares, no_evidence, unchecked = 0, 0, [], 0, []
    for truth in sorted(truths, key=lambda t: t["case_id"]):
        case_id, cause = truth["case_id"], truth["cause"]
        folder = run_dir / case_id
        diagnosis = read_json(folder / "diagnosis.json")
        result = read_json(folder / "result.json") or {}
        predicted = diagnosis.get("cause", MISSING) if isinstance(diagnosis, dict) else MISSING
        confusion[cause, predicted] += 1
        cases.append({"case_id": case_id, "truth": cause, "predicted": predicted, "correct": predicted == cause,
                      "status": result.get("status", MISSING)})
        if predicted == MISSING or cause == "no_fault":  # no_fault has no active cause to point at
            continue
        try:
            good, cited = check_evidence(truth, diagnosis, cases_dir / f"{case_id}.db")
        except Exception:  # reported, so a bad truth line or database cannot hide
            unchecked.append(case_id)
            continue
        if cited:
            good_total, cited_total = good_total + good, cited_total + cited
            shares.append(good / cited)
        else:
            no_evidence += 1

    n = len(cases)
    correct = sum(c["correct"] for c in cases)
    low, high = wilson(correct, n)
    sends = lambda label: label not in (*NO_DISPATCH, INSUFFICIENT, MISSING)
    quiet = [c for c in cases if c["truth"] in NO_DISPATCH]
    faulty = [c for c in cases if c["truth"] not in NO_DISPATCH]
    needless = sum(sends(c["predicted"]) for c in quiet)
    missed = sum(not sends(c["predicted"]) for c in faulty)
    labels = [c for c in CAUSES if any(x["truth"] == c for x in cases)]
    per_cause = {}
    for label in labels:
        group = [c for c in cases if c["truth"] == label]
        hits = sum(c["correct"] for c in group)
        per_cause[label] = {"n": len(group), "correct": hits, "accuracy": hits / len(group),
                            "wilson95": list(wilson(hits, len(group)))}
    common = Counter(c["truth"] for c in cases).most_common(1)
    return {
        "n": n,
        "correct": correct,
        "accuracy": correct / n if n else 0.0,
        "wilson95": [low, high],
        "insufficient_evidence": sum(c["predicted"] == INSUFFICIENT for c in cases),
        "wrong": sum(not c["correct"] and c["predicted"] not in (INSUFFICIENT, MISSING) for c in cases),
        "missing": [{"case_id": c["case_id"], "status": c["status"]} for c in cases if c["predicted"] == MISSING],
        "commonest_label": {"label": common[0][0], "accuracy": common[0][1] / n,
                            "wilson95": list(wilson(common[0][1], n))} if common else None,
        "per_cause": per_cause,
        "confusion": {t: {p: k for (tt, p), k in sorted(confusion.items()) if tt == t} for t in labels},
        "truck_rolls": {"needless": needless, "no_dispatch_cases": len(quiet),
                        "missed": missed, "real_fault_cases": len(faulty)},
        "evidence": {"good": good_total, "cited": cited_total,
                     "share": good_total / cited_total if cited_total else None,
                     "mean_case_share": statistics.fmean(shares) if shares else None,
                     "cases_without_evidence": no_evidence, "unchecked_cases": unchecked},
        "cases": cases,
    }


def markdown(name: str, report: dict[str, Any]) -> str:
    pct = lambda v: "-" if v is None else f"{100 * v:.1f}%"
    rolls, evidence = report["truck_rolls"], report["evidence"]
    low, high = report["wilson95"]
    lines = [
        f"## {name}", "",
        "| measure | value |", "|---|---|",
        f"| accuracy | {report['correct']}/{report['n']} = {pct(report['accuracy'])} "
        f"(Wilson 95%: {pct(low)} to {pct(high)}) |",
        f"| wrong / insufficient_evidence / missing | {report['wrong']} / {report['insufficient_evidence']} / "
        f"{len(report['missing'])} |",
        f"| needless truck rolls | {rolls['needless']}/{rolls['no_dispatch_cases']} |",
        f"| real faults missed (no technician sent) | {rolls['missed']}/{rolls['real_fault_cases']} |",
        f"| evidence in station and window | {evidence['good']}/{evidence['cited']} = {pct(evidence['share'])}; "
        f"{evidence['cases_without_evidence']} answers cited nothing (no_fault cases excluded) |",
    ]
    if report["commonest_label"]:
        lines.append(f"| always the commonest label ({report['commonest_label']['label']}) | "
                     f"{pct(report['commonest_label']['accuracy'])} |")
    lines += ["", "| cause | correct | n | answers given |", "|---|---|---|---|"]
    for cause, row in report["per_cause"].items():
        given = ", ".join(f"{k} {v}" for k, v in report["confusion"][cause].items())
        lines.append(f"| {cause} | {row['correct']} | {row['n']} | {given} |")
    if report["missing"]:
        lines += ["", "Missing or crashed: " + ", ".join(f"{m['case_id']} ({m['status']})" for m in report["missing"])]
    if evidence["unchecked_cases"]:
        lines += ["", "Evidence could not be checked: " + ", ".join(evidence["unchecked_cases"])]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cfi.eval.score")
    parser.add_argument("--split", required=True, choices=("dev", "test"))
    parser.add_argument("--name", required=True)
    parser.add_argument("--data-dir", type=Path, default=REPO / "data")
    parser.add_argument("--runs-dir", type=Path, default=REPO / "runs")
    args = parser.parse_args(argv)
    run_dir = args.runs_dir / args.name
    if not run_dir.is_dir():
        raise SystemExit(f"no run at {run_dir}")
    truths = load_truth(args.data_dir / "truth" / f"{args.split}.jsonl")
    report = {"run": args.name, "split": args.split,
              **score(truths, run_dir, args.data_dir / "cases" / args.split)}
    write_json(run_dir / "score.json", report)
    table = markdown(f"{args.name} ({args.split})", report)
    (run_dir / "score.md").write_text(table, encoding="utf-8")
    print(table)


if __name__ == "__main__":
    main()
