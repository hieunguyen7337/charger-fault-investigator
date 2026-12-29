"""An AI judges one page of figures instead of searching the records. The 70 practice cases of `station_agent`. Plan: docs/PAGE_PLAN.md.

    python -m cfi.real.station_page build              the pages; no AI
    python -m cfi.real.station_page read --budget 3    asks once per page; costs money (USD at list price)
    python -m cfi.real.station_page score
    python -m cfi.real.station_page limits             after the result: could the rules do as well with other limits? no AI
"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter
from datetime import datetime
from itertools import product
from pathlib import Path
from statistics import median
from typing import Any

from cfi.eval.common import REPO, read_json, write_json
from cfi.eval.score import load_truth
from cfi.real.epfl import RATED_KW, YEARS, Minute, by_week, load
from cfi.real.explain import PARTS, losses, read_pages
from cfi.real.station import FAULTS, Station, cuts, habits
from cfi.real.station_agent import AHEAD, LABELS, NAME, SPLIT, build, fitted
from cfi.real.suite import answers, mcnemar, run_dir, truth_path

ROOT = REPO / "runs" / "page-practice"
POWER = FAULTS[:3]
TITLES = {"power_module_lost": "module lost", "cable_overheating": "cable too hot", "cabinet_overheating": "cabinet too hot"}
QUESTION = """Below is a page of figures about one week at an EV fast charging station. It has two plugs that share {rated:g} kW when two cars charge
at once. That is normal. When one car leaves, the other can have all of it.

Decide what is most likely going on. The answer must be one of these labels:
power_module_lost: one of the station's power modules stopped working during the week and stayed off, so the whole station can give less than its rating.
cable_overheating: the cable of one plug gets too hot after some minutes at high power, and that plug then gives much less until the car leaves.
cabinet_overheating: the inside of the station gets too hot in the warm hours of the day, and the whole station gives less during those hours.
sessions_cut_short: on one plug sessions often stop by themselves and the same car starts again a few minutes later.
other_fault: something is wrong with the station, but it behaves like none of the four faults above.
no_fault: nothing is wrong with the station.

A fault can start at any time in the week. These figures can never prove a cause, so give the label that is more likely than the others.
Answer from the page alone.

{page}

Reply with one JSON object and nothing else: {{"cause": "<label>", "reason": "<one or two sentences>"}}"""


def page(week: list[Minute], rules: Station, healthy: list[dict[str, Any]], known: list[tuple[str, dict[str, Any]]], others: list[list[Minute]]) -> str:
    """Every figure `Station.decide` uses, with what the limits were made from, but neither the limits nor the verdict."""
    seen, again = rules.look(week), Counter(cuts(week))
    gain = lambda v: v["fits"]["no_fault"] - min(v["fits"][c] for c in POWER)
    days = lambda w: len({m.at.date() for m in w})
    lines = [f"Records on {days(week)} days, {week[0].at:%a %d %b %H:%M} to {max(m.at for m in week):%a %d %b %H:%M}, {len({m.session for m in week})} sessions. "
             f"The other weeks have records on {min(map(days, others))} to {max(map(days, others))} days.",
             "\"Other weeks\" are other weeks of the same station, without a known fault.", "",
             *losses(week, rules, others), "",
             "Mean gap between power given and due, by part of the week. The last three columns show the gap that is left if we assume that fault, with the start and strength",
             "that fit best. In brackets: the most that was left in examples of a week that really had that fault.",
             "part | this week | middle of the other weeks | highest of them | " + " | ".join(f"left if {TITLES[c]}" for c in POWER)]
    for k, name in PARTS.items():
        if k in seen["parts"]:
            theirs = [v["parts"][k] for v in healthy if k in v["parts"]]
            left = [f"{seen['left'][c].get(k, 0):.1%} ({max(v['left'][c].get(k, 0) for f, v in known if f == c):.1%})" for c in POWER]
            lines.append(f"{name} | {seen['parts'][k]:.1%} | {median(theirs):.1%} | {max(theirs):.1%} | " + " | ".join(left))
    lines += ["", f"An assumed fault can fit a little better by chance, because its start and strength are free. Here the best of the three lowers the mean gap over all minutes by {gain(seen):.2%}. "
                  f"In the other weeks it was {min(map(gain, healthy)):.2%} to {max(map(gain, healthy)):.2%}.", "",
              f"Sessions that ended and started again within 5 minutes with the same battery level: plug 1: {again[1]}, plug 2: {again[2]}. "
              f"Most on one plug in the other weeks: {max(v['cuts'] for v in healthy)}.", "",
              "Not recorded: temperatures, stop reasons, status messages, voltage and current."]
    return "\n".join(lines)


Case = tuple[dict[str, Any], list[Minute], tuple[Station, list, list], list[list[Minute]]]


def cases(jobs: int) -> list[Case]:
    """Truth, week, what `fitted` gives for that week, and the other weeks."""
    everything = [m for m in load() if m.at.year == YEARS["dev"]]
    weeks = {datetime.combine(k, datetime.min.time()): v for k, v in by_week(everything, YEARS["dev"]).items()}
    habit = habits(everything)
    with tempfile.TemporaryDirectory() as scratch:
        truths, made = build(weeks, habit, Path(scratch))
    before = {t["case_id"]: t for t in load_truth(truth_path(NAME, SPLIT))}
    assert before == {t["case_id"]: t for t in json.loads(json.dumps(truths))}, "these are not the cases of the practice run"
    judges, day = fitted(weeks, habit, jobs), lambda t: datetime.fromisoformat(t["monday"])
    return [(t, made[t["case_id"]], judges[day(t)], [w for k, w in weeks.items() if k != day(t)]) for t in truths]


def pages(every: list[Case]) -> dict[str, str]:
    out = {}
    for t, week, (rules, healthy, known), others in every:
        out[t["case_id"]] = page(week, rules, healthy, known, others)
        assert rules.decide(rules.look(week)) == answers("rule", NAME, SPLIT, [t])[t["case_id"]]
    return dict(sorted(out.items()))


def limits(every: list[Case]) -> dict[str, Any]:
    """The rules' right answers with each kind of limit made smaller or larger, chosen with the truth in hand. That flatters the rules."""
    looks, right = [(t["cause"], rules, rules.look(week)) for t, week, (rules, *_), _ in every], {}
    for need, odd, rest in product((0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 2), (0.8, 0.9, 0.95, 1, 1.05, 1.1, 1.2, 1.4), (0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5)):
        right[need, odd, rest] = 0
        for cause, rules, seen in looks:
            new = Station(usual=rules.usual)
            new.need, new.min_cuts, new.odd = rules.need * need, rules.min_cuts, {k: v * odd for k, v in rules.odd.items()}
            new.rest = {c: {k: v * rest for k, v in part.items()} for c, part in rules.rest.items()}
            right[need, odd, rest] += new.decide(seen) == cause
    return {"settings": len(right), "as frozen": right[1, 1, 1], "best": max(right.values()), "settings with 66 or more": sum(n >= 66 for n in right.values())}


def parse(reply: str) -> dict[str, Any] | None:
    for found in reversed(re.findall(r"\{[^{}]*\}", reply, re.S)):
        try:
            value = json.loads(found)
        except ValueError:
            continue
        if value.get("cause") in LABELS:
            return value
    return None


def score() -> dict[str, Any]:
    """A page without an answer counts as wrong. `go_on` needs all pages asked."""
    truths = sorted(load_truth(truth_path(NAME, SPLIT)), key=lambda t: t["case_id"])
    rule, agent = answers("rule", NAME, SPLIT, truths), run_dir("agent", NAME, SPLIT)
    rows, cost, kinds = [], 0.0, {}
    for t in truths:
        out = ROOT / "answers" / t["case_id"]
        got, result = read_json(out / "diagnosis.json") or {}, read_json(out / "result.json")
        if result:
            cost += result.get("spent_usd") or 0
            searched = (agent / t["case_id"] / "result.json").exists()
            rows.append({k: t[k] for k in ("case_id", "kind", "monday", "cause")} | {"page": got.get("cause", "missing"), "rule": rule[t["case_id"]],
                        "agent": (read_json(agent / t["case_id"] / "diagnosis.json") or {}).get("cause", "missing") if searched else None, "reason": got.get("reason", "")})
    right = lambda who, rs: sum(r[who] == r["cause"] for r in rs)
    for r in rows:
        kinds.setdefault(r["kind"], []).append(r)
    a = sum(r["page"] == r["cause"] != r["rule"] for r in rows)
    b = sum(r["rule"] == r["cause"] != r["page"] for r in rows)
    same = [r for r in rows if r["agent"]]
    return {"cases": len(truths), "asked": len(rows), "right": {w: right(w, rows) for w in ("page", "rule")}, "page_only": a, "rule_only": b, "p": mcnemar(a, b),
            "go_on": len(rows) == len(truths) and a - b >= AHEAD, "false_alarms": {w: sum(r[w] != "no_fault" for r in rows if r["cause"] == "no_fault") for w in ("page", "rule")},
            "same_as_rule": sum(r["page"] == r["rule"] for r in rows), "kinds": {k: {"cases": len(rs), "page": right("page", rs), "rule": right("rule", rs)} for k, rs in kinds.items()},
            "cases_the_agent_had": {"cases": len(same), **{w: right(w, same) for w in ("page", "agent", "rule")}}, "cost_usd": round(cost, 2), "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.station_page")
    parser.add_argument("command", choices=("build", "read", "score", "limits"))
    parser.add_argument("--budget", type=float, default=0, help="most to spend in all, USD at list price")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.command == "build":
        ROOT.mkdir(parents=True, exist_ok=True)
        made = pages(cases(args.jobs))
        write_json(ROOT / "pages.json", made)
        print(len(made), "pages, longest", max(map(len, made.values())), "characters")
    elif args.command == "limits":
        print(limits(cases(args.jobs)))
    elif args.command == "read":
        todo = read_json(ROOT / "pages.json").items()
        read_pages([(ROOT / "answers" / cid, QUESTION.format(rated=RATED_KW, page=text)) for cid, text in todo], parse, args.budget, args.jobs)
    else:
        report = score()
        write_json(ROOT / "score.json", report)
        print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
