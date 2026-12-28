"""Checks each real source against itself. Dev periods by default, so the test periods stay unread until the test.

    python -m cfi.real.quality --split dev
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from cfi.real import epfl
from cfi.real.sources import JEJU_COMMS, JEJU_KIND, PERIODS, RAW


def _share(good: int, n: int) -> str:
    return f"{good}/{n} = {100 * good / n:.2f}%" if n else "none"


def jeju(split: str) -> dict[str, Any]:
    low, high = (d.isoformat() for d in PERIODS["jeju", split])
    n = clock = priced = price_n = power_n = power = overlap = 0
    seen, last, rates, rows = set(), {}, Counter(), []
    with (RAW / "jeju" / "raw.csv").open(encoding="cp949", newline="") as handle:
        reader = csv.reader(handle)
        next(reader)
        for x in reader:
            if low <= x[6] <= high and x[5] in JEJU_KIND and x[15] and x[15] != JEJU_COMMS:
                rows.append(x)
    for x in rows:
        start = datetime.fromisoformat(f"{x[6]}T{int(x[7]):02d}:{x[8]}")
        end = datetime.fromisoformat(f"{x[9]}T{int(x[10]):02d}:{x[11]}")
        h, m, s = map(int, x[12].split(":"))
        n += 1
        clock += abs((end - start).total_seconds() - (h * 3600 + m * 60 + s)) <= 2
        kwh = float(x[13])
        if kwh >= 1 and x[14] and float(x[14]) > 0:
            rates[round(float(x[14]) / kwh)] += 1
        if (end - start).total_seconds() >= 300 and kwh > 0:
            power_n += 1
            power += kwh / ((end - start).total_seconds() / 3600) <= 200
        seen.add(tuple(x))
        last.setdefault((x[1], x[3]), []).append((start, end))
    pairs = 0
    for spans in last.values():
        spans.sort()
        for a, b in zip(spans, spans[1:]):
            pairs += 1
            overlap += b[0] < a[1]
    top = rates.most_common(6)
    return {"rows": n, "repeated rows": n - len(seen), "recorded duration = end - start (2 s)": _share(clock, n),
            "average power at most 200 kW": _share(power, power_n),
            "next session starts before the last ended": _share(overlap, pairs),
            "won per kWh, commonest": top, "rows at those prices": _share(sum(v for _, v in top), sum(rates.values()))}


def jiaxing(split: str) -> dict[str, Any]:
    low, high = (d.isoformat() for d in PERIODS["jiaxing", split])
    flags = ("is_full_charge", "is_user_stop", "is_nonsystem_fault", "is_system_issue", "is_EV_fault", "is_other_fault")
    n = one = bill = order = abnormal = power = power_n = overlap = pairs = 0
    reasons, spans, seen = defaultdict(Counter), defaultdict(list), set()
    with (RAW / "jiaxing" / "x" / "Dataset" / "Charging_Data.csv").open(encoding="gbk", errors="replace", newline="") as f:
        for x in csv.DictReader(f):
            if not low <= x["Start Time"].strip()[:10] <= high:
                continue
            n += 1
            seen.add(tuple(x.values()))
            on = tuple(k for k in flags if x[k].strip() == "1")
            one += len(on) == 1
            abnormal += (x["is_abnormal"].strip() == "1") == (on not in (("is_full_charge",), ("is_user_stop",)))
            reasons[x["end_cause"]][on] += 1
            bill += abs(float(x["Electricity cost/Yuan"]) + float(x["Service charge/Yuan"])
                        - float(x["Transaction Amount/Yuan"])) <= 0.011
            start, end = (datetime.fromisoformat(x[k].strip()) for k in ("Start Time", "End Time"))
            order += end >= start
            kwh, hours = float(x["Transaction power/kwh"]), (end - start).total_seconds() / 3600
            if hours >= 5 / 60 and kwh > 0:
                power_n += 1
                power += kwh / hours <= 200
            spans[x["Charging Post ID"]].append((start, end))
    for v in spans.values():
        v.sort()
        for a, b in zip(v, v[1:]):
            pairs += 1
            overlap += b[0] < a[1]
    return {"rows": n, "repeated rows": n - len(seen), "exactly one end-cause flag": _share(one, n),
            "abnormal flag agrees with the cause": _share(abnormal, n),
            "end causes that always map to one flag": f"{sum(len(v) == 1 for v in reasons.values())}/{len(reasons)}",
            "electricity + service = amount": _share(bill, n), "ends after it starts": _share(order, n),
            "average power at most 200 kW": _share(power, power_n),
            "next session starts before the last ended": _share(overlap, pairs)}


def epfl_station(split: str) -> dict[str, Any]:
    year = str(epfl.YEARS[split])
    with (RAW / "epfl" / "Session.csv").open(newline="") as handle:
        # The table numbers the second plug's sessions on from the first's, so match on plug and arrival minute.
        rows = {(r["CCS"], epfl.when(r["Arrival"])): r for r in csv.DictReader(handle)}
    groups = defaultdict(list)
    for m in epfl.load():
        groups[m.session].append(m)
    groups = {k: v for k, v in groups.items() if str(v[0].at.year) == year}
    ratio, steady, over, minutes, matched, level = [], 0, 0, 0, 0, 0
    for number, v in groups.items():
        row = rows.get((number.split("-")[0], v[0].at))
        matched += row is not None
        level += row is not None and abs(float(row["SOC arrival"]) - v[0].soc) < 1.5
        stated = float(row["Energy (Wh)"] or 0) / 1000 if row else 0
        if stated > 5:
            ratio.append(sum(m.kw for m in v) / 60 / stated)
        steady += all(b.soc >= a.soc - 1 for a, b in zip(v, v[1:]))
        minutes += len(v)
        over += sum(m.kw > epfl.RATED_KW * 1.02 for m in v)
    ratio.sort()
    return {"sessions": len(groups), "in the session table": _share(matched, len(groups)),
            "charge level on arrival agrees": _share(level, len(groups)),
            "energy from power / stated energy, 5th, 50th, 95th percentile":
                [round(ratio[int(q * (len(ratio) - 1))], 3) for q in (0.05, 0.5, 0.95)],
            "charge level never falls": _share(steady, len(groups)),
            "minutes above the rating": _share(over, minutes)}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cfi.real.quality")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    split = parser.parse_args().split
    for name, check in (("Jeju", jeju), ("Jiaxing", jiaxing), ("EPFL", epfl_station)):
        print(f"\n{name}, {split}")
        for key, value in check(split).items():
            print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
