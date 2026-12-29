"""The AI judges the page with figures on sessions. Practice on 70 cases of 2022. Plan: docs/SESSION_FIGURES_PLAN.md, "Asking the AI".

    python -m cfi.real.fuller_pages build              cases, pages and the rules' answers; no AI
    python -m cfi.real.fuller_pages read --budget 3    asks once per page; costs money (USD at list price)
    python -m cfi.real.fuller_pages score              only when every page has been asked
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from typing import Any

from cfi.eval.common import REPO, read_json, write_json
from cfi.real.epfl import RATED_KW, Minute, load
from cfi.real.explain import read_pages
from cfi.real.page_check import weeks_of
from cfi.real.session_figures import decide, figures, fuller_page, make
from cfi.real.station import FAULTS, habits
from cfi.real.station_agent import fitted
from cfi.real.station_page import QUESTION, parse

ROOT, DRAW = REPO / "runs" / "fuller-practice", 6  # draws 0 to 5 were used to make the figures
MISSED, OTHER_NEW = ("plug_out_of_service", "card_swipe_stops_other_plug"), ("current_sensor_gain", "slow_power_ramp")
ALARMS_BEFORE = 1  # of the same 14 healthy weeks, with the page that held only power (runs/page-practice)
AT_LEAST, FEWER = 0.7, 2


def kinds_for(n: int) -> dict[str, tuple[str, ...]]:
    """What is made from the week with this number. The known kinds and the other new ones take turns; the later ones step in if a fault changes too little."""
    turn = lambda kinds: tuple(kinds[(n + i) % len(kinds)] for i in range(len(kinds)))
    return {"healthy": ("no_fault",), "missed 1": MISSED[:1], "missed 2": MISSED[1:], "known": turn(FAULTS), "other new": turn(OTHER_NEW)}


def _case(job: tuple) -> dict[str, Any]:
    group, kinds, monday, week, habit, (rules, healthy, known), others = job
    kind, mine = next((k, m) for k in kinds if (m := make(k, DRAW, monday, week, habit)) is not None)
    old = rules.decide(rules.look(mine))
    return {"id": hashlib.sha256(f"fuller/{monday:%F}/{kind}".encode()).hexdigest()[:12], "monday": f"{monday:%F}", "kind": kind, "group": group.split(" ")[0] if "missed" in group else group,
            "cause": kind if kind in (*FAULTS, "no_fault") else "other_fault", "old_rule": old, "rule": decide(old, figures(mine), [figures(w) for w in others]),
            "page": fuller_page(mine, rules, healthy, known, others)}


def build(everything: list[Minute], jobs: int) -> list[dict[str, Any]]:
    weeks, habit = weeks_of(everything, "dev"), habits(everything)
    judges: dict[datetime, tuple] = fitted(weeks, habit, jobs)
    todo = [(g, ks, k, w, habit, judges[k], [v for o, v in weeks.items() if o != k]) for n, (k, w) in enumerate(weeks.items()) for g, ks in kinds_for(n).items()]
    with ProcessPoolExecutor(jobs) as pool:
        return sorted(pool.map(_case, todo), key=lambda c: c["id"])


def score(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """The three conditions of the plan. An answer that cannot be read counts as wrong."""
    results = {c["id"]: read_json(ROOT / "answers" / c["id"] / "result.json") for c in cases}
    if missing := sum(r is None for r in results.values()):
        raise SystemExit(f"{missing} pages were not asked yet; nothing is scored before all are")
    said = {c["id"]: read_json(ROOT / "answers" / c["id"] / "diagnosis.json") or {} for c in cases}
    rows = [{k: v for k, v in c.items() if k != "page"} | {"ai": said[c["id"]].get("cause", "missing"), "reason": said[c["id"]].get("reason", "")} for c in cases]
    right = lambda who, rs: sum(r[who] == r["cause"] for r in rs)
    table = lambda key: {k: {"cases": len(rs), **{w: right(w, rs) for w in ("ai", "rule", "old_rule")}} for k in sorted({r[key] for r in rows}) if (rs := [r for r in rows if r[key] == k])}
    kinds, alarms = table("kind"), {w: sum(r[w] != "no_fault" for r in rows if r["group"] == "healthy") for w in ("ai", "rule", "old_rule")}
    rest = [r for r in rows if r["group"] in ("known", "other new")]
    conditions = {"1. at most one more false alarm than with the old page": alarms["ai"] <= ALARMS_BEFORE + 1,
                  "2. at least 70% of each missed kind": all(kinds[k]["ai"] >= AT_LEAST * kinds[k]["cases"] for k in MISSED),
                  "3. at most two fewer right than the new rules on the other faults": right("ai", rest) >= right("rule", rest) - FEWER}
    return {"cases": len(rows), "right": {w: right(w, rows) for w in ("ai", "rule", "old_rule")}, "ai_only": sum(r["ai"] == r["cause"] != r["rule"] for r in rows),
            "rules_only": sum(r["rule"] == r["cause"] != r["ai"] for r in rows), "false_alarms": alarms, "conditions": conditions, "holds": all(conditions.values()),
            "groups": table("group"), "kinds": kinds, "status": dict(Counter(r["status"] for r in results.values())),
            "cost_usd": round(sum(r.get("spent_usd") or 0 for r in results.values()), 2), "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.fuller_pages")
    parser.add_argument("command", choices=("build", "read", "score"))
    parser.add_argument("--budget", type=float, default=0, help="most to spend in all, USD at list price")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.command == "build":
        ROOT.mkdir(parents=True, exist_ok=True)
        cases = build([m for m in load() if m.at.year == 2022], args.jobs)
        write_json(ROOT / "cases.json", cases)
        print(len(cases), "cases:", dict(Counter(c["kind"] for c in cases)), "longest page", max(len(c["page"]) for c in cases))
        print("fingerprint", hashlib.sha256((ROOT / "cases.json").read_bytes()).hexdigest())
    elif args.command == "read":
        cases = read_json(ROOT / "cases.json")
        read_pages([(ROOT / "answers" / c["id"], QUESTION.format(rated=RATED_KW, page=c["page"])) for c in cases], parse, args.budget, args.jobs)
    else:
        report = score(read_json(ROOT / "cases.json"))
        write_json(ROOT / "score.json", report)
        print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
