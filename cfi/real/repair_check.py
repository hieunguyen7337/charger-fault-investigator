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
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from cfi.real import ml
from cfi.real.everyweek import held_back
from cfi.real.repair import LEARN_WEEKS, make, page
from cfi.real.sessions import load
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
    if any("customers" in e for e in made["chargers"]):
        for q in rows:
            if q["start"] < begin and q["user"] in by_user:
                past[q["user"]].append(q)
        for post, v in enough.items():
            for r in v:
                last = sorted(past[r["user"]], key=lambda q: (q["start"], q["post"], q["end"]))[-50:]
                good = [q["kwh"] for q in last if not q["short"]]
                low[post] += bool(not r["short"] and good and r["kwh"] < median(good) / 2)
    for e in made["chargers"]:
        mine = sorted(enough[e["charger"]], key=lambda r: (r["start"], r["end"]))
        run = longest = 0
        for r in mine:
            run = run + 1 if r["short"] else 0
            longest = max(longest, run)
        others = [share[p] for p, v in enough.items() if p != e["charger"] and v[0]["kind"] == mine[0]["kind"]]
        true = {"sessions": len(mine), "dead": sum(r["short"] for r in mine), "others_dead_share": median(others),
                "before_sessions": len(before[e["charger"]]), "before_dead": sum(r["short"] for r in before[e["charger"]]),
                "longest_run": longest, "days_with_dead": len({r["start"].date() for r in mine if r["short"]})}
        if "customers" in e:
            here = away = 0
            for r in mine:
                later = [q for q in by_user[r["user"]] if q is not r and (q["start"], q["post"], q["end"]) > (r["start"], r["post"], r["end"])]
                if r["short"] and later:
                    q = min(later, key=lambda q: (q["start"], q["post"], q["end"]))
                    if q["start"] - r["end"] <= timedelta(minutes=30):
                        here, away = here + (q["post"] == r["post"]), away + (q["post"] != r["post"])
            true |= {"customers": len({r["user"] for r in mine}), "dead_then_here": here, "dead_then_elsewhere": away, "under_half_usual": low[e["charger"]],
                     "others_under_half_share": median(low[p] / len(v) for p, v in enough.items() if p != e["charger"])}
        wrong += [f"{made['week']} {e['charger']} {k}: list {e[k]}, count {v}" for k, v in true.items() if abs(e[k] - v) > 1e-9]
        known = {(r["start"].isoformat(" "), r["kwh"]) for r in mine}
        wrong += [f"{made['week']} {e['charger']} unknown session" for s in e["look_at"] if (s["start"], s["kwh"]) not in known]
    return wrong


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.repair_check", description="Practice periods only.")
    parser.add_argument("--source", choices=ml.SOURCES, required=True)
    parser.add_argument("--model", action="store_true", help="check the lists ranked by the session model, not those by dead share")
    parser.add_argument("--weeks", type=int, default=4, help="weeks drawn for the slow checks")
    args = parser.parse_args()
    sessions, rows = load(args.source), raw(args.source)
    mondays = sorted({w.monday for w in weeks(args.source, [s.r for s in sessions])})
    users, failed = {s.user for s in sessions} if args.source == "jiaxing" else set(), 0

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
    cut = {m: [s for s in sessions if s.r.start < datetime.combine(m + WEEK, datetime.min.time())] for m in drawn}
    say(f"{name}, nothing from later weeks", [str(m) for m in drawn if make(args.source, cut[m], m, use_model) != lists[m]], f"{len(drawn)} weeks")
    say(f"{name}, stop reasons stay hidden", [str(m) for m in drawn if make(args.source, swapped, m, use_model) != lists[m]], f"{len(drawn)} weeks")
    say(f"{name}, repeatable", [str(m) for m in drawn if make(args.source, sessions, m, use_model) != lists[m]], f"{len(drawn)} weeks")
    say(f"{name}, every figure is right", [w for made in lists.values() for w in recount(rows, made)], f"{len(lists)} lists, {sum(v['listed'] for v in lists.values())} chargers")
    say(f"{name}, right number of chargers", [str(m) for m, v in lists.items() if v["listed"] != max(1, int(v["scored"] * 0.1 + 0.5))], f"{len(lists)} lists")
    text = {m: json.dumps(v) + page(v) for m, v in lists.items()}
    words = {m: set("".join(c if c.isalnum() else " " for c in t).split()) for m, t in text.items()}
    say(f"{name}, no account number", [str(m) for m, w in words.items() if any(len(u) > 4 and u in w for u in users)], f"{len(users)} accounts")
    sys.exit(failed > 0)


if __name__ == "__main__":
    main()
