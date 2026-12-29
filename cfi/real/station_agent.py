"""The agent's practice run on the EPFL station, 2022 weeks only. Step 3 of docs/STATION_PLAN.md.

    python -m cfi.real.station_agent build              70 cases, and the station rules' answer to each
    python -m cfi.real.station_agent agent --budget 8   asks the agent; costs money (USD at list price)
    python -m cfi.real.station_agent score
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cfi.eval.common import read_json, write_json
from cfi.eval.run_agent import DEFAULT_COMMAND, run_split
from cfi.eval.score import load_truth
from cfi.real.casefile import COMPLAINT, write
from cfi.real.epfl import MODULES, PEERS, RATED_KW, YEARS, Minute, _messages, by_week, load
from cfi.real.sources import RAW
from cfi.real.station import FAULTS, OTHERS, Habits, Station, _job, case, habits
from cfi.real.suite import _START, _answer, answers, folder, mcnemar, run_dir, truth_path
from cfi.sim.messages import iso

NAME, SPLIT = "station", "practice"
SEED = "agent"  # not the draws the rules were tuned on
AHEAD = 5  # the agent must be this many cases ahead, or we stop
LABELS = (*FAULTS, "other_fault", "no_fault")
Weeks = dict[datetime, list[Minute]]

PROMPT = _START + """
Power, power requested by the car, state of charge and energy were recorded each minute. Stop reasons, charger status,
voltage, current, vehicle models and temperatures were not. So 100 percent uptime or a "-" means no data. It does not
mean good health. Each station has two plugs that share its rated power when two cars charge at once; that is normal.

The cause must be one of these labels: power_module_lost, cable_overheating, cabinet_overheating, sessions_cut_short, other_fault, no_fault.
power_module_lost means one of the station's power modules stopped working during the week and stayed off, so the whole station can give less than its rating.
cable_overheating means the cable of one plug gets too hot after some minutes at high power, and that plug then gives much less until the car leaves.
cabinet_overheating means the inside of the station gets too hot in the warm hours of the day, and the whole station gives less during those hours.
sessions_cut_short means that on one plug sessions often stop by themselves and the same car starts again a few minutes later.
other_fault means something is wrong with the station, but it behaves like none of the four faults above.
no_fault means nothing is wrong with the station.

A fault can start at any time in the week. These records can never prove a cause, so give the label that is more likely than the others.
Investigate, then call submit_diagnosis exactly once and stop. Cite the message ids that support your answer."""


def plan(mondays: list[datetime]) -> list[tuple[datetime, str, tuple[str, ...]]]:
    """Per week: one healthy case, two known faults, two unforeseen ones. The first kind that changes enough is used."""
    out = []
    for i, monday in enumerate(mondays):
        out.append((monday, "no_fault", ("no_fault",)))
        for kinds, steps in ((FAULTS, (0, 2)), (OTHERS, (0, 1))):
            for step in steps:
                spare = [k for j, k in enumerate(kinds) if j not in {(i + s) % len(kinds) for s in steps}]
                out.append((monday, "known" if kinds is FAULTS else "unforeseen", (kinds[(i + step) % len(kinds)], *spare)))
    return out


def write_case(monday: datetime, kind: str, mine: list[Minute], weeks: Weeks, target: Path) -> dict[str, Any]:
    """Five other weeks stand in for other stations. They are the same for every case of a week, so they say nothing."""
    cid = hashlib.sha256(f"{NAME}/{SPLIT}/{SEED}/{monday:%F}/{kind}".encode()).hexdigest()[:12]
    peers = random.Random(f"{NAME}/{monday:%F}").sample([w for w in weeks if w != monday], PEERS)
    names = [f"CH-{101 + i}" for i in range(PEERS + 1)]
    random.Random(f"names/{cid}").shuffle(names)
    messages = _messages(names[0], mine, timedelta())
    for name, w in zip(names[1:], peers):
        messages += _messages(name, weeks[w], monday - w)
    meta = {"case_id": cid, "station_in_question": names[0], "window_start": iso(monday),
            "window_end": iso(monday + timedelta(days=7)), "complaint": COMPLAINT}
    write(target / f"{cid}.db", meta, [(n, f"SITE-{n[-1]}", "-", "-", RATED_KW, MODULES, 2) for n in sorted(names)], messages)
    return {"case_id": cid, "station": names[0], "cause": "other_fault" if kind in OTHERS else kind, "kind": kind,
            "monday": f"{monday:%F}"}


def build(weeks: Weeks, habit: Habits, target: Path) -> tuple[list[dict[str, Any]], dict[str, list[Minute]]]:
    truths, made, used = [], {}, set()
    for monday, group, kinds in plan(list(weeks)):
        for kind in kinds:
            got = (weeks[monday], {}) if group == "no_fault" else case(kind, monday, weeks[monday], habit, SEED)
            if got and (monday, kind) not in used:
                break
        else:
            print(f"no case: {monday:%F} {group}")
            continue
        used.add((monday, kind))
        truth = write_case(monday, kind, got[0], weeks, target)
        truths.append(truth | {k: str(v) if isinstance(v, datetime) else v for k, v in got[1].items()} | {"first_choice": kind == kinds[0]})
        made[truth["case_id"]] = got[0]
    return truths, made


def fitted(weeks: Weeks, habit: Habits, jobs: int) -> dict[datetime, tuple[Station, list[dict[str, Any]], list[tuple[str, dict[str, Any]]]]]:
    """As in `station.main`: for each week, rules whose limits never saw it, and what they saw in the other weeks
    as measured and in the examples of known faults."""
    usual = {k: Station([w for o, w in weeks.items() if o != k]).usual for k in weeks}
    todo = [("no_fault", "", k, w, habit, usual[k]) for k, w in weeks.items()]
    todo += [(c, f"practice-{s}", k, w, habit, usual[k]) for c in FAULTS for k, w in weeks.items() for s in range(3)]
    with ProcessPoolExecutor(jobs) as pool:
        seen = list(pool.map(_job, todo, chunksize=4))
    out = {}
    for monday in weeks:
        others = [(c, v) for c, k, v in seen if k != monday and v]
        healthy = [v for c, v in others if c == "no_fault"]
        known = [(c, v) for c, v in others if c in FAULTS]
        out[monday] = Station(usual=usual[monday]).fit(healthy, known), healthy, known
    return out


def rules_answer(weeks: Weeks, habit: Habits, truths: list[dict[str, Any]], made: dict[str, list[Minute]], jobs: int) -> dict[str, str]:
    judges = {f"{k:%F}": rules for k, (rules, *_) in fitted(weeks, habit, jobs).items()}
    return {t["case_id"]: judges[t["monday"]].decide(judges[t["monday"]].look(made[t["case_id"]])) for t in truths}


def stop_reason(results: list[dict[str, Any]], wrong: int, rules_right: int, cases: int, budget: float, batch: int) -> str | None:
    """Why not to ask about the next batch. Once the agent cannot be AHEAD any more, further answers change nothing."""
    spent, dearest = sum(r.get("cost_usd") or 0 for r in results), max((r.get("cost_usd") or 0 for r in results), default=0.35)
    if cases - wrong < rules_right + AHEAD:
        return f"{wrong} wrong: the agent cannot be {AHEAD} ahead any more"
    if spent + batch * max(dearest, 0.35) > budget:
        return f"USD {spent:.2f} spent: the next batch could pass the limit of {budget:g}"
    return None


def ask(budget: float, batch: int, keep_config: bool) -> None:
    """In the order of the case ids, which are hashes, so the order says nothing about the kinds."""
    truths = sorted(load_truth(truth_path(NAME, SPLIT)), key=lambda t: t["case_id"])
    root = run_dir("agent", NAME, SPLIT)
    for limit in range(batch, len(truths) + batch, batch):
        report, results = score(), [r for t in truths if (r := read_json(root / t["case_id"] / "result.json"))]
        if why := stop_reason(results, report["agent_wrong"], report["rules_on_all"], len(truths), budget, batch):
            print("stopped:", why)
            return
        run_split(folder(NAME, SPLIT), root, DEFAULT_COMMAND, batch, limit, model="claude-sonnet-5-6", keep_config=keep_config,
                  prompt=PROMPT, labels=LABELS)
    print("every case asked")


def score() -> dict[str, Any]:
    """Over the cases the agent was asked. `rules_on_all` covers every case, asked or not."""
    every, root = load_truth(truth_path(NAME, SPLIT)), run_dir("agent", NAME, SPLIT)
    by_rules = answers("rule", NAME, SPLIT, every)
    truths = [t for t in every if (root / t["case_id"] / "result.json").exists()]
    given = {who: answers(who, NAME, SPLIT, truths) for who in ("rule", "agent")}
    right = {who: {t["case_id"]: g[t["case_id"]] == t["cause"] for t in truths} for who, g in given.items()}
    rows: dict[str, Counter] = {}
    for t in truths:
        rows.setdefault(t["kind"], Counter()).update({"cases": 1, **{w: int(r[t["case_id"]]) for w, r in right.items()}})
    a = sum(right["agent"][c] and not right["rule"][c] for c in right["rule"])
    b = sum(right["rule"][c] and not right["agent"][c] for c in right["rule"])
    results = [r for t in truths if (r := read_json(root / t["case_id"] / "result.json"))]
    # An error is not an answer: it may be asked again, twice at most. Everything else that is not right is wrong.
    wrong = sum(r["status"] != "error" and not right["agent"][r["case_id"]] for r in results)
    return {"cases": len(every), "rules_on_all": sum(by_rules[t["case_id"]] == t["cause"] for t in every), "right": {w: sum(r.values()) for w, r in right.items()},
            "false_alarms": {w: sum(g[t["case_id"]] != "no_fault" for t in truths if t["cause"] == "no_fault") for w, g in given.items()},
            "agent_only": a, "rules_only": b, "p": mcnemar(a, b), "go_on": len(truths) == len(every) and a - b >= AHEAD, "asked": len(results), "agent_wrong": wrong, "kinds": {k: dict(v) for k, v in rows.items()},
            "status": dict(Counter(r["status"] for r in results)), "cost_usd": round(sum(r.get("cost_usd") or 0 for r in results), 2),
            "answers": [{**{k: t[k] for k in ("case_id", "kind", "monday")}, **{w: g[t["case_id"]] for w, g in given.items()}} for t in truths]}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.station_agent")
    parser.add_argument("command", choices=("build", "agent", "score"))
    parser.add_argument("--budget", type=float, default=0, help="most to spend in all, USD at list price, earlier runs included")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--keep-config", action="store_true", help="use your own claude config folder, if your sign-in is stored there")
    args = parser.parse_args()
    if args.command == "build":
        everything = [m for m in load() if m.at.year == YEARS["dev"]]
        weeks = {datetime.combine(k, datetime.min.time()): v for k, v in by_week(everything, YEARS["dev"]).items()}
        for old in folder(NAME, SPLIT).glob("*.db"):
            old.unlink()
        habit = habits(everything)
        truths, made = build(weeks, habit, folder(NAME, SPLIT))
        for cid, cause in rules_answer(weeks, habit, truths, made, args.jobs).items():
            _answer(NAME, SPLIT, cid, cause)
        path = truth_path(NAME, SPLIT)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(t) + "\n" for t in sorted(truths, key=lambda t: t["case_id"])), encoding="utf-8")
        print(len(truths), "cases:", dict(Counter(t["kind"] for t in truths)), "not the first choice:", sum(not t["first_choice"] for t in truths))
    elif args.command == "agent":
        ask(args.budget, args.jobs, args.keep_config)
    else:
        report = score()
        write_json(run_dir("agent", NAME, SPLIT).with_suffix(".json"), report)
        print(json.dumps({k: v for k, v in report.items() if k != "answers"}, indent=1))


if __name__ == "__main__":
    main()
