"""The page a technician gets with an alarm, without any AI, and a test of whether that page is enough. Plan: docs/EXPLAIN_PLAN.md.

    python -m cfi.real.explain build                    28 practice cases from 2022 and their pages
    python -m cfi.real.explain read --budget 1          an AI reader says what happened from the page alone; costs money
    python -m cfi.real.explain score
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Callable

from cfi.eval.common import REPO, read_json, write_json
from cfi.real.epfl import RATED_KW, YEARS, Minute, by_week, load
from cfi.real.oneshot import ATTEMPTS, WHO, ask
from cfi.real.station import FAULTS, OTHERS, Station, case, cuts, groups, groups_at, habits
from cfi.real.station_agent import fitted

SEED, ROOT, READER = "explain", REPO / "runs" / "explain-practice", "opus"
STRETCHES, SHORT = 5, 0.9  # a stretch: minutes in a row with less than this part of the power that was due
ENOUGH = 12  # of the 14 cases without a rule. With this many right from the template alone, no note is paid for

ALARMS = {
    "power_module_lost": "a power module has stopped, so the whole station gives less than its rating",
    "cable_overheating": "the cable of one plug gets too hot after some minutes at high power",
    "cabinet_overheating": "the station gets too hot inside during the warm hours of the day",
    "sessions_cut_short": "on one plug sessions often stop by themselves and the same car starts again",
    "other_fault": "something is wrong that fits none of the faults the rules know",
}
# What the reader chooses from. Plain behaviour, no fault names. The four for the check are written after the freeze.
CHOICES = {
    "power_module_lost": "From some day on, the whole station never gives more than about five sixths of its rating, at any hour.",
    "cable_overheating": "On one plug, power drops to a clearly lower level after some minutes at high power and stays there until the car leaves.",
    "cabinet_overheating": "The whole station gives less around the middle of the afternoon and is normal in the morning and at night.",
    "sessions_cut_short": "On one plug, many sessions stop early and the same car starts again a few minutes later.",
    "outlet_limited": "From some day on, one plug never gives more than a fixed low power, from the first minutes of a session. The other plug is normal.",
    "sharing_stuck": "After two cars have charged at the same time, the car that remains is kept at half of the station's rating although the other has left.",
    "dropouts": "Power falls to zero for single minutes in the middle of sessions and then comes back.",
    "no_fault": "Nothing is wrong with the station. What the page shows is ordinary for it.",
}
PARTS = {
    "all": "all minutes", "plug 1": "plug 1", "plug 2": "plug 2", "shared": "two cars charging", "alone": "one car charging",
    "high": "more than 90 kW due", "low": "90 kW or less due", "hot hours": "12:00 to 19:00", "other hours": "all other hours",
    "worst day": "the worst day", "near zero": "minutes with almost no power"}
QUESTION = """Below is a page about one week at an EV fast charging station. It has two plugs that share {rated:g} kW when two cars charge at once.
When one car leaves, the other can have all of it. A set of fixed rules raised an alarm. Alarms can be wrong.

Which one of these descriptions fits that week best?
{choices}

Answer from the page alone.

{page}

Reply with one JSON object and nothing else: {{"choice": "<letter>", "reason": "<one sentence>"}}"""


def stretches(week: list[Minute], rules: Station) -> list[dict[str, Any]]:
    """Minutes in a row, within one session, in which less was given than was due. The largest loss of energy comes first."""
    due, ok, rows = rules.meant(week), rules.steady(week), groups_at(week)
    where, out = {(m.at, m.plug): i for i, m in enumerate(week)}, []
    for mine in groups(week, "session").values():
        run: list[int] = []
        for m in [*mine, None]:
            i = where[m.at, m.plug] if m else -1
            if m and ok[i] and due[i] > 20 and m.kw < SHORT * due[i] and (not run or m.at - week[run[-1]].at == timedelta(minutes=1)):
                run.append(i)
                continue
            if run:
                n = len(run)
                out.append({"plug": week[run[0]].plug, "from": week[run[0]].at, "to": week[run[-1]].at, "minutes": n, "after": round((week[run[0]].at - mine[0].at).total_seconds() / 60),
                            "given": sum(week[j].kw for j in run) / n, "due": float(sum(due[j] for j in run)) / n,
                            "lost": float(sum(due[j] - week[j].kw for j in run)) / 60, "shared": sum(len(rows[week[j].at]) == 2 for j in run)})
            run = [i] if m and ok[i] and due[i] > 20 and m.kw < SHORT * due[i] else []
    return sorted(out, key=lambda s: (-s["lost"], s["from"], s["plug"]))


def losses(week: list[Minute], rules: Station, others: list[list[Minute]]) -> list[str]:
    usual, found = [sum(s["lost"] for s in stretches(w, rules)) for w in others], stretches(week, rules)
    span = lambda s: f"{s['from']:%d %b %H:%M}" + (f" to {s['to']:%H:%M}" if s["minutes"] > 1 else "")
    lines = ["Power due is what the car asked for, or its share of the rating if that is less. All figures compare it with the power given.", "",
             f"The {STRETCHES} stretches that lost the most energy (of {len(found)}, together {sum(s['lost'] for s in found):.0f} kWh short; "
             f"in the other weeks {min(usual):.0f} to {max(usual):.0f} kWh, mostly around {median(usual):.0f}):"]
    return lines + [f"- plug {s['plug']}, {span(s)}, {s['minutes']} min, starting {s['after']} min into the session: {s['given']:.0f} kW given, {s['due']:.0f} kW due, {s['lost']:.1f} kWh short. "
                    f"A second car was charging for {s['shared']} of these minutes." for s in found[:STRETCHES]]


def page(alarm: str, week: list[Minute], rules: Station, healthy: list[dict[str, Any]], others: list[list[Minute]]) -> str:
    """Everything the rules work out, in words. `healthy` holds what they saw in the other weeks, `others` those weeks."""
    seen = rules.look(week)
    fits, known = seen["fits"], [c for c in FAULTS if c in seen["fits"]]
    best = min(known, key=fits.get)
    lines = [f"ALARM: {ALARMS[alarm]}.", "", *losses(week, rules, others)]
    lines += ["", "Mean gap between power given and due | this week | middle of the other weeks | highest of them"]
    for k, name in PARTS.items():
        if k in seen["parts"]:
            theirs = [v["parts"][k] for v in healthy if k in v["parts"]]
            mark = "  <- higher than in any other week" if seen["parts"][k] > max(theirs) else ""
            lines.append(f"- {name} | {seen['parts'][k]:.1%} | {median(theirs):.1%} | {max(theirs):.1%}{mark}")
    again = Counter(cuts(week))
    lines += ["", f"Sessions that ended and started again within 5 minutes with the same battery level: plug 1: {again[1]}, plug 2: {again[2]}. "
                  f"Most on one plug in the other weeks: {max(v['cuts'] for v in healthy)}.", "",
              f"The known power fault that fits best: {ALARMS[best]}. It leaves a mean gap of {fits[best]:.2%}. \"Nothing is wrong\" leaves {fits['no_fault']:.2%}. "
              f"The rules call a difference of more than {rules.need:.2%} clear.",
              "Not recorded: temperatures, stop reasons, status messages, voltage and current."]
    return "\n".join(lines)


def whole(monday: datetime, week: list[Minute]) -> bool:
    """Records start in the week's first day and end in its last."""
    return week[0].at < monday + timedelta(days=1) and max(m.at for m in week) >= monday + timedelta(days=6)


def build() -> list[dict[str, Any]]:
    everything = [m for m in load() if m.at.year == YEARS["dev"]]
    weeks = {datetime.combine(k, datetime.min.time()): v for k, v in by_week(everything, YEARS["dev"]).items()}
    habit, judges = habits(everything), fitted(weeks, habits(everything), 4)
    order = random.Random(f"{SEED}/A").sample(list(weeks), 7)
    # Without an alarm there is no page. Then the next kind takes the place, so that the numbers stay as planned.
    wanted = [("A", w, [FAULTS[(i + j) % 4] for j in range(4)]) for i, w in enumerate(order)]
    wanted += [("B", w, [OTHERS[(i + j) % 3] for j in range(3)]) for i, w in enumerate(weeks)]
    cases = []
    for group, monday, kinds in wanted:
        for kind in kinds:
            made = case(kind, monday, weeks[monday], habit, SEED)
            alarm = judges[monday][0].decide(judges[monday][0].look(made[0])) if made else "too little changed"
            if made and alarm != "no_fault":
                cases.append({"group": group, "kind": kind, "alarm": alarm, "monday": monday, "week": made[0]})
                break
            print(f"no page: {group} {monday:%F} {kind}: {alarm}")
    names = sorted(c["alarm"] for c in cases)
    quiet = random.Random(f"{SEED}/C").sample([w for w in weeks if whole(w, weeks[w])], 7)
    # The names of the wrong alarms are an even draw from the real ones, so the name says nothing.
    planted = [names[int((i + 0.5) * len(names) / len(quiet))] for i in range(len(quiet))]
    cases += [{"group": "C", "kind": "no_fault", "alarm": a, "monday": w, "week": weeks[w]} for a, w in zip(planted, quiet)]
    out = []
    for c in cases:
        rules, healthy, _ = judges[c["monday"]]
        cid = f"{c['group']}-{c['monday']:%m%d}"
        out.append({"id": cid, **{k: c[k] for k in ("group", "kind", "alarm")}, "page": page(c["alarm"], c["week"], rules, healthy, [v for w, v in weeks.items() if w != c["monday"]])})
    return out


def question(cid: str, text: str) -> tuple[str, dict[str, str]]:
    """The descriptions come in another order for every page."""
    kinds = random.Random(f"{SEED}/{cid}").sample(sorted(CHOICES), len(CHOICES))
    letters = {chr(65 + i): k for i, k in enumerate(kinds)}
    return QUESTION.format(rated=RATED_KW, page=text, choices="\n".join(f"{a}. {CHOICES[k]}" for a, k in letters.items())), letters


def parse(reply: str) -> dict[str, Any] | None:
    for found in reversed(re.findall(r"\{[^{}]*\}", reply, re.S)):
        try:
            value = json.loads(found)
        except ValueError:
            continue
        if value.get("choice") in tuple("ABCDEFGHI"[:len(CHOICES)]):
            return value
    return None


def read_pages(todo: list[tuple[Path, str]], parse: Callable[[str], dict[str, Any] | None], budget: float, jobs: int) -> None:
    """Folder and question of each page. An error is asked again, twice at most; a wrong answer never."""
    result = lambda out: read_json(out / "result.json")
    for _ in range(ATTEMPTS):
        for at in range(0, len(todo), jobs):
            spent = sum(r.get("spent_usd") or 0 for out, _ in todo if (r := result(out)))
            batch = [(out, text) for out, text in todo[at:at + jobs] if not (r := result(out)) or r["status"] == "error" and r["attempts"] < ATTEMPTS]
            if batch and spent + 0.08 * len(batch) > budget:
                print(f"stopped: USD {spent:.2f} spent, limit {budget:g}")
                return
            with ThreadPoolExecutor(jobs) as pool:
                list(pool.map(lambda t: ask(WHO[READER], t[1], t[0], read=parse), batch))
    print("every page read")


def read(cases: list[dict[str, Any]], budget: float, jobs: int) -> None:
    """Groups B and C."""
    read_pages([(ROOT / "template" / c["id"], question(c["id"], c["page"])[0]) for c in cases if c["group"] in "BC"], parse, budget, jobs)


def score(cases: list[dict[str, Any]]) -> dict[str, Any]:
    rows, cost = [], 0.0
    for c in cases:
        out = ROOT / "template" / c["id"]
        got, result = read_json(out / "diagnosis.json"), read_json(out / "result.json")
        if result:
            cost += result.get("spent_usd") or 0
            rows.append({k: c[k] for k in ("id", "group", "kind", "alarm")} | {"read_as": question(c["id"], "")[1][got["choice"]] if got else "missing",
                                                                              "reason": (got or {}).get("reason", "")})
    count = lambda g: [sum(r["read_as"] == r["kind"] for r in rows if r["group"] == g), sum(r["group"] == g for r in rows)]
    return {"B": count("B"), "C": count("C"), "enough": count("B")[0] >= ENOUGH, "cost_usd": round(cost, 2), "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.explain")
    parser.add_argument("command", choices=("build", "read", "score"))
    parser.add_argument("--budget", type=float, default=0, help="most to spend in all, USD at list price")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    if args.command == "build":
        ROOT.mkdir(parents=True, exist_ok=True)
        cases = build()
        write_json(ROOT / "cases.json", cases)
        print(dict(Counter((c["group"], c["kind"], c["alarm"]) for c in cases)))
    elif args.command == "read":
        read(read_json(ROOT / "cases.json"), args.budget, args.jobs)
    else:
        report = score(read_json(ROOT / "cases.json"))
        write_json(ROOT / "template.json", report)
        print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
