"""The weekly repair list: which chargers to visit first, and what their records show. Plan: docs/REPAIR_LIST_PLAN.md.

    uv run --group ml python -m cfi.real.repair --source jiaxing --week 2020-10-05
    OMP_NUM_THREADS=4 uv run --group ml python -m cfi.real.repair --source jiaxing --week 2020-10-05 --model

Ranks by dead share. With `--model` the session model ranks, taught on the first 26 weeks and nothing later. Reads practice periods
only. The figures come from start, end, energy and counts of accounts. No stop reason of the week is used, and no cause is named.
Make it on the Monday after, once the sessions that began on Sunday have ended.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

import numpy as np

from cfi.eval.common import REPO
from cfi.real import ml
from cfi.real.ranked import MAIN, flag
from cfi.real.sessions import AROUND, ACCOUNT, PLAIN, SOON, Session, describe, learner, load
from cfi.real.sources import CHARGER
from cfi.real.weeks import weeks

LEARN_WEEKS, BEFORE_WEEKS, LOOK_AT = 26, 4, 5
ENOUGH_BEFORE, ENOUGH_USUAL = 15, 5  # sessions needed before "the weeks before" or "what this account usually takes" is mentioned


def chances(sessions: list[Session], f: dict[str, np.ndarray], scored: dict[date, list[str]], monday: date, accounts: bool) -> np.ndarray:
    """Per session, the chance of a charger fault. Reads the stop reasons of the first 26 weeks only."""
    first = sorted(scored)[:LEARN_WEEKS]
    if len(first) < LEARN_WEEKS or first[-1] >= monday:
        raise ValueError(f"the model needs {LEARN_WEEKS} earlier weeks with stop reasons; use the plain ranking")
    x = np.column_stack([f[c] for c in PLAIN + AROUND + (ACCOUNT if accounts else ())]).astype(np.float32)
    on = [i for i, s in enumerate(sessions) if s.monday <= first[-1] and s.r.post in scored.get(s.monday, ())]
    return learner().fit(x[on], np.array([sessions[i].r.outcome == CHARGER for i in on])).predict_proba(x)[:, 1]


def little(sessions: list[Session], person: dict[str, list[int]], rows: list[int], begin: datetime) -> int:
    """Sessions that gave less than half of what that account usually takes, without the short or empty ones.
    Usual: the median of its sound sessions among the last 50 before this week, if there are at least five."""
    out = 0
    for i in rows:
        good = [sessions[j].r.kwh for j in [j for j in person[sessions[i].user] if sessions[j].r.start < begin][-50:] if not sessions[j].dead]
        out += not sessions[i].dead and len(good) >= ENOUGH_USUAL and sessions[i].r.kwh < median(good) / 2
    return out


def moved_on(sessions: list[Session], person: dict[str, list[int]], dead: list[int]) -> tuple[int, int]:
    """After a short or empty session had ended, the same account's next one began within 30 minutes: (here, at another charger).
    A session that began while the short one was still running does not count."""
    here = away = 0
    for i in dead:
        r = sessions[i].r
        after = next((sessions[j].r for j in person[sessions[i].user] if j != i and sessions[j].r.start >= r.end and j > i), None)
        if after and after.start - r.end <= timedelta(minutes=SOON):
            here, away = here + (after.post == r.post), away + (after.post != r.post)
    return here, away


def evidence(sessions: list[Session], person: dict[str, list[int]], rows: list[int], before: list[int], others: list[float],
             low: list[float], chance: np.ndarray | None, few: int | None) -> dict[str, Any]:
    """Plain figures for one charger's week. `few` counts its low sessions, or is None without accounts. `others` and `low` hold the other chargers' shares of dead and of low sessions."""
    dead = [i for i in rows if sessions[i].dead]
    run = longest = 0
    for i in rows:
        run = run + 1 if sessions[i].dead else 0
        longest = max(longest, run)
    order = sorted(rows, key=lambda i: -chance[i]) if chance is not None else sorted(dead, key=lambda i: (sessions[i].r.kwh, sessions[i].r.minutes))
    out: dict[str, Any] = {
        "sessions": len(rows), "dead": len(dead), "others_dead_share": median(others),
        "before_sessions": len(before), "before_dead": sum(sessions[i].dead for i in before),
        "before_weeks": len({sessions[i].monday for i in before}),
        "longest_run": longest, "days_with_dead": len({sessions[i].r.start.date() for i in dead}),
        "look_at": [{"start": sessions[i].r.start.isoformat(" "), "minutes": round(sessions[i].r.minutes, 1), "kwh": sessions[i].r.kwh}
                    for i in order[:LOOK_AT]]}
    if few is not None:
        here, away = moved_on(sessions, person, dead)
        out |= {"accounts": len({sessions[i].user for i in rows}), "dead_then_here": here, "dead_then_elsewhere": away,
                "under_half_usual": few, "others_under_half_share": median(low)}
    return out


def make(source: str, sessions: list[Session], monday: date, use_model: bool, budget: float = MAIN) -> dict[str, Any]:
    """The list for the week that starts on `monday`. Later sessions are thrown away first."""
    begin = datetime.combine(monday, datetime.min.time())
    end = begin + timedelta(days=7)
    sessions = [s for s in sessions if s.r.start < end]
    accounts, rows, scored, person = source == "jiaxing", defaultdict(list), defaultdict(list), defaultdict(list)
    ws = weeks(source, [s.r for s in sessions])
    for w in ws:
        scored[w.monday].append(w.post)
    for i, s in enumerate(sessions):
        rows[s.r.post, s.monday].append(i)
        person[s.user].append(i)
    now = [w for w in ws if w.monday == monday]
    if not now:
        raise ValueError(f"no charger has enough sessions in the week of {monday}")
    chance = chances(sessions, describe(sessions), {k: set(v) for k, v in scored.items()}, monday, accounts) if use_model else None
    share = {w.post: float(np.mean([sessions[i].dead for i in rows[w.post, monday]])) for w in now}
    few = {w.post: little(sessions, person, rows[w.post, monday], begin) if accounts else 0 for w in now}
    half = {p: n / len(rows[p, monday]) for p, n in few.items()}
    score = np.array([chance[rows[w.post, monday]].mean() if chance is not None else share[w.post] for w in now])
    picked = np.flatnonzero(flag(score, [monday] * len(now), budget))
    entries = []
    for place, at in enumerate(sorted(picked, key=lambda i: (-score[i], i)), 1):
        post, kind = now[at].post, now[at].records[0].kind
        before = [i for k in range(1, BEFORE_WEEKS + 1) for i in rows.get((post, monday - timedelta(days=7 * k)), [])]
        near = [w.post for w in now if w.post != post and w.records[0].kind == kind]
        others, low = ([v[p] for p in near] for v in (share, half))
        entries.append({"place": place, "charger": post, "score": round(float(score[at]), 4),
                        **evidence(sessions, person, rows[post, monday], before, others, low, chance, few[post] if accounts else None)})
    return {"source": source, "week": monday.isoformat(), "ranking": "session model" if use_model else "dead share",
            "scored": len(now), "listed": len(entries), "chargers": entries}


def reasons(e: dict[str, Any]) -> list[str]:
    """The figures as sentences. They say what was recorded and never why."""
    share, out = e["dead"] / e["sessions"], []
    out.append(f"{e['dead']} of its {e['sessions']} sessions ({share:.0%}) were short or empty. "
               f"At the typical other charger that week it was {e['others_dead_share']:.0%}.")
    if e["before_sessions"] >= ENOUGH_BEFORE:
        out.append(f"In the {BEFORE_WEEKS} weeks before it was {e['before_dead'] / e['before_sessions']:.0%} here "
                   f"({e['before_sessions']} sessions in {e['before_weeks']} of those weeks).")
    if e["dead"]:
        out.append(f"They fell on {e['days_with_dead']} {'day' if e['days_with_dead'] == 1 else 'days'}. Most in a row: {e['longest_run']}.")
    if e.get("dead_then_here") or e.get("dead_then_elsewhere"):
        out.append(f"After such a session had ended, the same account started again within {SOON:.0f} minutes. Here: {e['dead_then_here']}. "
                   f"At another charger: {e['dead_then_elsewhere']}.")
    if e.get("under_half_usual"):
        out.append(f"{e['under_half_usual']} more ({e['under_half_usual'] / e['sessions']:.0%}) gave less than half of what that account usually takes. "
                   f"At the typical other charger: {e['others_under_half_share']:.0%}.")
    if share <= e["others_dead_share"]:
        out.append("That share is not above the typical other charger's. It is on the list because of the ranking's score.")
    return out


def page(made: dict[str, Any]) -> str:
    lines = [f"# Repair list, {made['source']}, week of {made['week']}", "",
             f"{made['listed']} of {made['scored']} chargers, ranked by {made['ranking']}. Practice records, not a live service.",
             "Short or empty means under 1 kWh or 3 minutes. The records cannot show which part is broken, or that one is."]
    for e in made["chargers"]:
        lines += ["", f"## {e['place']}. Charger {e['charger']}", *(f"- {r}" for r in reasons(e))]
        if e["look_at"]:
            lines += ["- Look at these sessions first: " + "; ".join(f"{s['start'][:16]} ({s['minutes']:g} min, {s['kwh']:g} kWh)" for s in e["look_at"])]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.repair", description="Practice periods only.")
    parser.add_argument("--source", choices=ml.SOURCES, required=True)
    parser.add_argument("--week", type=date.fromisoformat, required=True, help="its Monday")
    parser.add_argument("--model", action="store_true", help="rank by the session model; it needs 26 earlier weeks")
    args = parser.parse_args()
    if args.week.weekday():
        parser.error("--week must be a Monday")
    try:
        made = make(args.source, load(args.source), args.week, args.model)
    except ValueError as exc:
        parser.error(str(exc))
    out = REPO / "runs" / "repair" / f"{args.source}-{args.week}{'-model' if args.model else ''}"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(made, indent=1, ensure_ascii=False), encoding="utf-8")
    out.with_suffix(".md").write_text(page(made), encoding="utf-8")
    print(page(made))


if __name__ == "__main__":
    main()
