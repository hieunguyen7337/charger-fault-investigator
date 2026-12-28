"""Puts the simulator next to real records (dev periods only): sessions, and what failed sessions look like.

    python -m cfi.real.audit
"""
from __future__ import annotations

import csv
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from cfi.cases import build_case
from cfi.mcp.db import CaseDB, epoch
from cfi.real import epfl
from cfi.real.rule import DEAD_KWH, DEAD_MIN
from cfi.real.sources import OK, RAW, read

Pair = tuple[float, float]  # kWh, minutes


def row(name: str, pairs: list[Pair]) -> str:
    def at(values: list[float]) -> str:
        values = sorted(values)
        return " / ".join(f"{values[int(q * (len(values) - 1))]:.1f}" for q in (0.1, 0.5, 0.9))

    speed = [k * 60 / m for k, m in pairs if m >= 5 and k > 0]
    dead = sum(k < DEAD_KWH or m < DEAD_MIN for k, m in pairs) / len(pairs)
    return f"| {name} | {len(pairs)} | {at([k for k, _ in pairs])} | {at([m for _, m in pairs])} | {at(speed) if speed else '-'} | {100 * dead:.1f}% |"


def simulated(cause: str, root: Path, cases: int = 4) -> tuple[list[Pair], list[Pair]]:
    """(sessions that ran, sessions at the station in question that died after the fault began)."""
    ran, died = [], []
    for i in range(cases):
        truth = build_case("dev", cause, i, root)
        db = CaseDB(root / "cases" / "dev" / f"{truth['case_id']}.db")
        onset = epoch(truth["windows"][0][0]) if truth["windows"] else float("inf")
        for s in db.sessions():
            if not s["end_ts"]:
                continue
            pair = (s["energy_kwh"] or 0.0, (epoch(s["end_ts"]) - epoch(s["start_ts"])) / 60)
            faulty = s["station_id"] == truth["station"] and epoch(s["start_ts"]) >= onset
            (died if faulty and pair[0] < 0.2 else ran).append(pair)
    return ran, died


def overheating() -> None:
    hours, months, chargers = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    with (RAW / "kepco" / "raw.csv").open(encoding="utf-8-sig", newline="") as handle:
        for x in csv.DictReader(handle):
            code = x["고장코드번호"]
            at = datetime.fromisoformat(x["발생시간"])
            hours[code][at.hour // 3] += 1
            months[code][at.month] += 1
            chargers[code][x["충전기ID"]] += 1
    print("\nConnector over its allowed temperature, KEPCO KDN")
    for code, what in (("908", "output reduced"), ("909", "cannot charge")):
        print(f"  {what}: {sum(hours[code].values())} events, {len(chargers[code])} charger(s)")
        print("    from hour 0, 3, 6 ... 21:", [hours[code][h] for h in range(8)])
        print("    by month, January first:", [months[code][m] for m in range(1, 13)])


def main() -> None:
    print("10th / 50th / 90th percentile\n\n| sessions | n | kWh | minutes | average kW | ended at once |\n|---|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as tmp:
        print(row("simulator, healthy", simulated("no_fault", Path(tmp))[0]))
        dead = {c: simulated(c, Path(tmp))[1] for c in ("ccs_comms_intermittent", "contactor_not_closing")}
    jeju, jiaxing = read("jeju", "dev"), read("jiaxing", "dev")
    for name, records in (("Jeju, normal end", jeju), ("Jiaxing, normal end", jiaxing)):
        print(row(name, [(r.kwh, r.minutes) for r in records if r.outcome == OK]))
    groups = defaultdict(list)
    for m in epfl.load():
        if m.at.year == 2022:
            groups[m.session].append(m)
    print(row("EPFL, all", [(sum(m.kw for m in v) / 60, float(len(v))) for v in groups.values()]))
    print(row("simulator, failed by communication fault", dead["ccs_comms_intermittent"]))
    print(row("simulator, failed by contactor", dead["contactor_not_closing"]))
    for reason in ("Vehicle communications failure", "DC switching device failure", "Power conversion unit failure",
                   "DC Output Fault"):
        print(row(f"Jiaxing, {reason}", [(r.kwh, r.minutes) for r in jiaxing if r.reason == reason]))
    print(row("Jeju, charger error", [(r.kwh, r.minutes) for r in jeju if r.outcome == "charger"]))
    overheating()


if __name__ == "__main__":
    main()
