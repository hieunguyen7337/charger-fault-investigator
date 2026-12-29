"""Part A of docs/REPAIR_LIST_PLAN.md: every check on the repair list. Prints one line per check and fails if one fails.

    OMP_NUM_THREADS=4 uv run --group ml python -m cfi.real.repair_check --source jiaxing

The figures are worked out again here from the operator's file, without the code that made the list.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Callable

import numpy as np

from cfi.real import ml
from cfi.real.everyweek import held_back
from cfi.real.repair import LEARN_WEEKS, make, page
from cfi.real.sessions import ACCOUNT, AROUND, PLAIN, Session, describe, learner, load
from cfi.real.sources import CHARGER, OK, PERIODS, RAW
from cfi.real.weeks import Week, weeks

WEEK = timedelta(days=7)


def raw(source: str) -> list[dict[str, Any]]:
    """The operator's file as plain rows, with the same rows left out as in docs/REAL_DATA_PLAN.md."""
    first, last = (d.isoformat() for d in PERIODS[source, "dev"])
    path = RAW / ("jiaxing/x/Dataset/Charging_Data.csv" if source == "jiaxing" else "jeju/raw.csv")
    out, seen = [], set()
    with path.open(encoding="gbk" if source == "jiaxing" else "cp949", errors="replace", newline="") as handle:
        rows = csv.reader(handle)
        head = next(rows)
        for x in rows:
            if tuple(x) in seen:
                continue
            seen.add(tuple(x))
            if source == "jiaxing":
                v = dict(zip(head, x))
                post, kind, user = v["Charging Post ID"], "DC", v["UserID"].strip()
                a, b, kwh = v["Start Time"].strip(), v["End Time"].strip(), float(v["Transaction power/kwh"])
                if not first <= a[:10] <= last or held_back(Week(source, post, PERIODS[source, "dev"][0], (), (), None)):
                    continue
            else:
                if not first <= x[6] <= last or x[5] not in ("DC콤보", "DC차데모") or not x[15] or x[15].startswith("통신오류"):
                    continue
                post, kind, user = f"{x[1]}/{x[3]}/{x[5]}", x[5], ""
                a, b, kwh = f"{x[6]} {int(x[7]):02d}:{x[8]}", f"{x[9]} {int(x[10]):02d}:{x[11]}", float(x[13])
            start, end = datetime.fromisoformat(a), datetime.fromisoformat(b)
            if start <= end <= start + timedelta(hours=24) and kwh >= 0:
                out.append({"post": post, "kind": kind, "user": user, "start": start, "end": end, "kwh": kwh,
                            "short": kwh < 1 or end - start < timedelta(minutes=3)})
    return out


def recount(rows: list[dict[str, Any]], made: dict[str, Any]) -> list[str]:
    """Every figure on the list that differs from a fresh count."""
    begin = datetime.fromisoformat(made["week"])
    now, before, by_user = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        if begin <= r["start"] < begin + WEEK:
            now[r["post"]].append(r)
            by_user[r["user"]].append(r)
        elif begin - 4 * WEEK <= r["start"] < begin:
            before[r["post"]].append(r)
    enough = {p: v for p, v in now.items() if len(v) >= 15}
    kinds = defaultdict(int)
    for v in enough.values():
        kinds[v[0]["kind"]] += 1
    enough = {p: v for p, v in enough.items() if kinds[v[0]["kind"]] >= 6}
    share = {p: sum(r["short"] for r in v) / len(v) for p, v in enough.items()}
    wrong = [] if made["scored"] == len(enough) else [f"scored {made['scored']} != {len(enough)}"]
    if made["ranking"] == "dead share":
        best = sorted(share.values(), reverse=True)[:made["listed"]]
        if [round(v, 4) for v in best] != [e["score"] for e in made["chargers"]]:
            wrong.append("not the highest dead shares")
    low, past = defaultdict(int), defaultdict(list)
    if any("accounts" in e for e in made["chargers"]):
        for q in rows:
            if q["start"] < begin and q["user"] in by_user:
                past[q["user"]].append(q)
        for post, v in enough.items():
            for r in v:
                last = sorted(past[r["user"]], key=lambda q: (q["start"], q["post"], q["end"]))[-50:]
                good = [q["kwh"] for q in last if not q["short"]]
                low[post] += bool(not r["short"] and len(good) >= 5 and r["kwh"] < median(good) / 2)
    for e in made["chargers"]:
        mine = sorted(enough[e["charger"]], key=lambda r: (r["start"], r["end"]))
        run = longest = 0
        for r in mine:
            run = run + 1 if r["short"] else 0
            longest = max(longest, run)
        others = [share[p] for p, v in enough.items() if p != e["charger"] and v[0]["kind"] == mine[0]["kind"]]
        old = before[e["charger"]]
        true = {"sessions": len(mine), "dead": sum(r["short"] for r in mine), "others_dead_share": median(others),
                "before_sessions": len(old), "before_dead": sum(r["short"] for r in old),
                "before_weeks": len({(begin - r["start"]).total_seconds() // WEEK.total_seconds() if (begin - r["start"]) % WEEK else
                                     (begin - r["start"]) // WEEK - 1 for r in old}),
                "longest_run": longest, "days_with_dead": len({r["start"].date() for r in mine if r["short"]})}
        if made["ranking"] == "dead share":
            true["score"] = round(share[e["charger"]], 4)
        if "accounts" in e:
            here = away = 0
            for r in mine:
                key = lambda q: (q["start"], q["post"], q["end"])
                later = [q for q in by_user[r["user"]] if q["start"] >= r["end"] and key(q) > key(r)]
                if r["short"] and later:
                    q = min(later, key=key)
                    if q["start"] - r["end"] <= timedelta(minutes=30):
                        here, away = here + (q["post"] == r["post"]), away + (q["post"] != r["post"])
            true |= {"accounts": len({r["user"] for r in mine}), "dead_then_here": here, "dead_then_elsewhere": away, "under_half_usual": low[e["charger"]],
                     "others_under_half_share": median(low[p] / len(v) for p, v in enough.items() if p != e["charger"])}
        wrong += [f"{made['week']} {e['charger']} {k}: list {e[k]}, count {v}" for k, v in true.items() if abs(e[k] - v) > 1e-9]
        if set(e) - set(true) - {"place", "charger", "score", "look_at"}:
            wrong.append(f"{made['week']} {e['charger']} has a field that nobody counts again")
        shown = [(s["start"], s["minutes"], s["kwh"]) for s in e["look_at"]]
        as_shown = lambda r: (r["start"].isoformat(" "), round((r["end"] - r["start"]).total_seconds() / 60, 1), r["kwh"])
        if made["ranking"] == "dead share":
            if shown != [as_shown(r) for r in sorted((r for r in mine if r["short"]), key=lambda r: (r["kwh"], r["end"] - r["start"]))[:5]]:
                wrong.append(f"{made['week']} {e['charger']} look_at: not the emptiest sessions")
        elif len(shown) != 5 or set(shown) - {as_shown(r) for r in mine}:
            wrong.append(f"{made['week']} {e['charger']} look_at: not five sessions of this charger")
    return wrong


def reranked(source: str, sessions: list[Session], lists: dict[date, dict[str, Any]]) -> list[str]:
    """The session model's lists again, from one model over the whole period and with a ranking of its own."""
    f, ws = describe(sessions), weeks(source, [s.r for s in sessions])
    x = np.column_stack([f[c] for c in PLAIN + AROUND + (ACCOUNT if source == "jiaxing" else ())]).astype(np.float32)
    rows, inside = defaultdict(list), {(w.post, w.monday) for w in ws}
    for i, s in enumerate(sessions):
        rows[s.r.post, s.monday].append(i)
    last = sorted({w.monday for w in ws})[LEARN_WEEKS - 1]
    on = [i for i, s in enumerate(sessions) if s.monday <= last and (s.r.post, s.monday) in inside]
    p = learner().fit(x[on], np.array([sessions[i].r.outcome == CHARGER for i in on])).predict_proba(x)[:, 1]
    wrong = []
    for m, made in lists.items():
        best = sorted(((-p[rows[w.post, m]].mean(), w.records[0].kind, w.post) for w in ws if w.monday == m))[:made["listed"]]
        if [(b[2], round(-b[0], 4)) for b in best] != [(e["charger"], e["score"]) for e in made["chargers"]]:
            wrong.append(f"{m}: other chargers or scores")
        for e in made["chargers"]:
            top = sorted(rows[e["charger"], m], key=lambda i: -p[i])[:5]
            if [s["start"] for s in e["look_at"]] != [sessions[i].r.start.isoformat(" ") for i in top]:
                wrong.append(f"{m} {e['charger']} look_at: not the five highest chances")
    return wrong


def loaded_until(source: str, sunday: date) -> list[Session]:
    """The operator's file, read as if it had ended on that Sunday."""
    whole = PERIODS[source, "dev"]
    PERIODS[source, "dev"] = (whole[0], sunday)
    try:
        return load(source)
    finally:
        PERIODS[source, "dev"] = whole


def changed(maker: Callable[[list[Session], date], dict[str, Any]], lists: dict[date, dict[str, Any]], given: dict[date, list[Session]]) -> list[str]:
    """The weeks whose list comes out different from other sessions."""
    return [str(m) for m, s in given.items() if maker(s, m) != lists[m]]


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.repair_check", description="Practice periods only.")
    parser.add_argument("--source", choices=ml.SOURCES, required=True)
    parser.add_argument("--model", action="store_true", help="check the lists ranked by the session model, not those by dead share")
    parser.add_argument("--weeks", type=int, default=4, help="weeks drawn for the slow checks")
    args = parser.parse_args()
    sessions, rows = load(args.source), raw(args.source)
    mondays = sorted({w.monday for w in weeks(args.source, [s.r for s in sessions])})
    failed = 0

    def say(name: str, bad: list[str], count: str) -> None:
        nonlocal failed
        failed += bool(bad)
        print(f"{'FAIL' if bad else 'ok  '} {name}: {count}", *bad[:5], sep="\n     " if bad else "", flush=True)

    learnt = datetime.combine(mondays[LEARN_WEEKS - 1] + WEEK, datetime.min.time())
    # Every later session gets the opposite outcome, and a reason that exists nowhere.
    swapped = [s if s.r.start < learnt else replace(s, r=replace(s.r, outcome=OK if s.r.outcome == CHARGER else CHARGER, reason="?")) for s in sessions]
    drawn = sorted(random.Random("repair-v1").sample(mondays[LEARN_WEEKS:], args.weeks))
    use_model = args.model
    name, every = "session model" if use_model else "dead share", mondays[LEARN_WEEKS:] if use_model else mondays
    # `make` throws later sessions away itself. Here they are removed, or changed, before it sees them.
    lists = {m: make(args.source, sessions, m, use_model) for m in (every[::3] if use_model else every)} | {m: make(args.source, sessions, m, use_model) for m in drawn}
    maker = lambda s, m: make(args.source, s, m, use_model)
    say(f"{name}, nothing from later weeks", changed(maker, lists, {m: loaded_until(args.source, m + timedelta(days=6)) for m in drawn}), f"{len(drawn)} weeks")
    say(f"{name}, stop reasons stay hidden", changed(maker, lists, {m: swapped for m in drawn}), f"{len(drawn)} weeks")
    say(f"{name}, repeatable", changed(maker, lists, {m: sessions for m in drawn}), f"{len(drawn)} weeks")
    say(f"{name}, every figure is right", [w for made in lists.values() for w in recount(rows, made)], f"{len(lists)} lists, {sum(v['listed'] for v in lists.values())} chargers")
    if use_model:
        say(f"{name}, scores and order are right", reranked(args.source, sessions, lists), f"{len(lists)} lists")
    say(f"{name}, right number of chargers", [str(m) for m, v in lists.items() if v["listed"] != max(1, int(v["scored"] * 0.1 + 0.5))], f"{len(lists)} lists")
    # Every account gets a new, unmistakable name. The list must stay the same and show none of them.
    number: dict[str, int] = {}
    marked = [replace(s, user=f"ACCT_{number.setdefault(s.user, len(number))}_") for s in sessions]
    shown = [str(m) for m in drawn if "ACCT_" in json.dumps(made := maker(marked, m)) + page(made)]
    say(f"{name}, no account number", shown + changed(maker, lists, {m: marked for m in drawn}), f"{len(drawn)} weeks, {len(number)} accounts")
    sys.exit(failed > 0)


if __name__ == "__main__":
    main()
