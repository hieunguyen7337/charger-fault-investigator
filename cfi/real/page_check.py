"""The real check of the page judge: 2023 weeks, new draws, and four kinds of fault nobody here had in mind. Plan: docs/PAGE_PLAN.md.

    python -m cfi.real.page_check build               cases, pages and the rules' answers; no AI
    python -m cfi.real.page_check read --budget 6     every page once and 20 of them again; costs money (USD at list price)
    python -m cfi.real.page_check score               only when every page has been asked
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from cfi.eval.common import REPO, read_json, write_json
from cfi.real.epfl import RATED_KW, YEARS, Minute, by_week, load
from cfi.real.explain import read_pages
from cfi.real.station import FAULTS, FLOOR_CUTS, FLOOR_SHORT, Habits, Station, _job, case, charge, cuts, habits
from cfi.real.station_page import QUESTION, page, parse
from cfi.real.suite import mcnemar

SEED, ROOT, REPEATS = "check", REPO / "runs" / "page-check", 20
NEW_FAULTS = "cfi.real.unforeseen"  # written after the tag `page-check-freeze` by a session that saw no method


@dataclass(frozen=True)
class Kind:
    """`draw` gives strength and start (`onset`), `add` the changed minutes. The state of charge is corrected afterwards, by `charge`."""
    draw: Callable[[datetime, random.Random], dict[str, Any]]
    add: Callable[[list[Minute], dict[str, Any], Habits, random.Random], list[Minute]]


def changed(before: list[Minute], after: list[Minute]) -> int:
    """Minutes that are gone or have lost at least a tenth of their power."""
    now = {(m.at, m.plug): m for m in after}
    return sum((m.at, m.plug) not in now or now[m.at, m.plug].kw < 0.9 * m.kw for m in before)


def new_case(name: str, kind: Kind, monday: datetime, minutes: list[Minute], habit: Habits) -> list[Minute] | None:
    """As `station.case`: the same floor, and up to 20 draws."""
    for attempt in range(20):
        rng = random.Random(f"{SEED}/{monday:%F}/{name}/{attempt}")
        p = kind.draw(monday, rng)
        new = charge(minutes, kind.add(minutes, p, habit, rng))
        early = lambda week: [m for m in week if m.at < p["onset"]]
        assert early(new) == early(minutes), f"{name} changes something before it starts"
        if changed(minutes, new) >= FLOOR_SHORT or len(cuts(new)) - len(cuts(minutes)) >= FLOOR_CUTS:
            return new
    return None


def weeks_of(everything: list[Minute], split: str) -> dict[datetime, list[Minute]]:
    return {datetime.combine(k, datetime.min.time()): v for k, v in by_week(everything, YEARS[split]).items()}


def judge(practice: dict[datetime, list[Minute]], habit: Habits, jobs: int) -> tuple[Station, list[dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
    """The frozen rules with limits from all of 2022, and what the limits were made from. The pages compare with the same weeks."""
    usual = Station(list(practice.values())).usual
    todo = [("no_fault", "", k, w, habit, usual) for k, w in practice.items()]
    todo += [(c, f"practice-{s}", k, w, habit, usual) for c in FAULTS for k, w in practice.items() for s in range(3)]
    with ProcessPoolExecutor(jobs) as pool:
        seen = [(c, v) for c, _, v in pool.map(_job, todo, chunksize=4) if v]
    healthy, known = [v for c, v in seen if c == "no_fault"], [(c, v) for c, v in seen if c != "no_fault"]
    return Station(usual=usual).fit(healthy, known), healthy, known


def build(everything: list[Minute], kinds: dict[str, Kind], jobs: int) -> list[dict[str, Any]]:
    """Per week of 2023: as measured, each known fault, each new kind. A fault that changes too little makes no case, and that is counted."""
    practice, check = weeks_of(everything, "dev"), weeks_of(everything, "test")
    habit = habits([m for m in everything if m.at.year == YEARS["dev"]])
    rules, healthy, known = judge(practice, habit, jobs)
    out = []
    for monday, week in check.items():
        made = {"no_fault": week}
        made |= {c: got[0] if (got := case(c, monday, week, habit, SEED)) else None for c in FAULTS}
        made |= {name: new_case(name, kind, monday, week, habit) for name, kind in kinds.items()}
        for name, mine in made.items():
            if mine is None:
                print(f"no case: {monday:%F} {name}")
                continue
            out.append({"id": hashlib.sha256(f"{SEED}/{monday:%F}/{name}".encode()).hexdigest()[:12], "monday": f"{monday:%F}", "kind": name,
                        "group": "unforeseen" if name in kinds else "healthy" if name == "no_fault" else "known", "cause": "other_fault" if name in kinds else name,
                        "rule": rules.decide(rules.look(mine)), "page": page(mine, rules, healthy, known, list(practice.values()))})
    return sorted(out, key=lambda c: c["id"])


def repeats(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return random.Random(f"{SEED}/repeats").sample(cases, min(REPEATS, len(cases)))


def interval(rows: list[dict[str, Any]], draws: int = 10_000) -> tuple[float, float]:
    """95% interval of the lead in share of cases right. Whole weeks are redrawn, because cases of one week are alike."""
    weeks: dict[str, list[int]] = {}
    for r in rows:
        weeks.setdefault(r["monday"], []).append((r["said"] == r["cause"]) - (r["rule"] == r["cause"]))
    rng, sums = random.Random(f"{SEED}/interval"), [(sum(v), len(v)) for v in weeks.values()]
    leads = []
    for _ in range(draws):
        drawn = rng.choices(sums, k=len(sums))
        leads.append(sum(a for a, _ in drawn) / sum(n for _, n in drawn))
    leads.sort()
    return round(leads[int(0.025 * draws)], 4), round(leads[int(0.975 * draws)], 4)


def score(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """The four conditions of docs/STATION_PLAN.md. A missing answer counts as wrong."""
    said = lambda part, c: (read_json(ROOT / part / c["id"] / "diagnosis.json") or {}).get("cause", "missing")
    results = [(part, c, read_json(ROOT / part / c["id"] / "result.json")) for part, cs in (("answers", cases), ("again", repeats(cases))) for c in cs]
    if missing := sum(r is None for *_, r in results):
        raise SystemExit(f"{missing} pages were not asked yet; nothing is scored before all are")
    rows = [{k: v for k, v in c.items() if k != "page"} | {"said": said("answers", c), "reason": (read_json(ROOT / "answers" / c["id"] / "diagnosis.json") or {}).get("reason", "")} for c in cases]
    right = lambda who, rs: sum(r[who] == r["cause"] for r in rs)
    table = lambda key: {k: {"cases": len(rs), "ai": right("said", rs), "rules": right("rule", rs)} for k in sorted({r[key] for r in rows}) if (rs := [r for r in rows if r[key] == k])}
    a = sum(r["said"] == r["cause"] != r["rule"] for r in rows)
    b = sum(r["rule"] == r["cause"] != r["said"] for r in rows)
    alarms = {w: sum(r[w] != "no_fault" for r in rows if r["group"] == "healthy") for w in ("said", "rule")}
    better = [k for k, v in table("kind").items() if v["ai"] > v["rules"] and any(r["kind"] == k and r["group"] == "unforeseen" for r in rows)]
    p, (low, high) = mcnemar(a, b), interval(rows)
    conditions = {"p below 0.05, AI ahead": p < 0.05 and a > b, "interval above zero": low > 0,
                  "at most one false alarm more": alarms["said"] <= alarms["rule"] + 1, "ahead in three of the four new kinds": len(better) >= 3}
    return {"cases": len(rows), "right": {"ai": right("said", rows), "rules": right("rule", rows)}, "ai_only": a, "rules_only": b, "p": p, "interval": [low, high],
            "false_alarms": {"ai": alarms["said"], "rules": alarms["rule"]}, "ahead_in": better, "conditions": conditions,
            "verdict": "clear gain" if all(conditions.values()) else "no clear difference", "groups": table("group"), "kinds": table("kind"),
            "same_answer_as_rules": sum(r["said"] == r["rule"] for r in rows), "repeats_that_agree": [sum(said("answers", c) == said("again", c) for c in repeats(cases)), len(repeats(cases))],
            "status": dict(Counter(r["status"] for *_, r in results)), "cost_usd": round(sum(r.get("spent_usd") or 0 for *_, r in results), 2), "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.page_check")
    parser.add_argument("command", choices=("build", "read", "score"))
    parser.add_argument("--budget", type=float, default=0, help="most to spend in all, USD at list price")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.command == "build":
        ROOT.mkdir(parents=True, exist_ok=True)
        cases = build(load(), importlib.import_module(NEW_FAULTS).KINDS, args.jobs)
        write_json(ROOT / "cases.json", cases)
        print(len(cases), "cases:", dict(Counter(c["kind"] for c in cases)))
    elif args.command == "read":
        cases = read_json(ROOT / "cases.json")
        text = lambda c: QUESTION.format(rated=RATED_KW, page=c["page"])
        read_pages([(ROOT / "answers" / c["id"], text(c)) for c in cases] + [(ROOT / "again" / c["id"], text(c)) for c in repeats(cases)], parse, args.budget, args.jobs)
    else:
        report = score(read_json(ROOT / "cases.json"))
        write_json(ROOT / "score.json", report)
        print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
