"""Reads the downloaded operator records (data/real, not in git) into one shape."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

from cfi.eval.common import REPO

RAW = REPO / "data" / "real"
OK, CHARGER, VEHICLE, OTHER = "ok", "charger", "vehicle", "other"
MAX_HOURS = 24

# Jeju stop reasons. 71% of the 2021 "communication error" rows show exactly 5.0 kWh, a placeholder that would give
# them away, so those rows are left out for every charger.
JEJU_REASON = {
    "정상적으로 충전이 완료된 경우": OK,  # charging completed normally
    "고객이 Stop Button 누른 경우": OK,  # customer pressed stop
    "차량에서 충전 종료를 요구한 경우(급속)": OK,  # vehicle asked to stop (fast charger)
    "충전기 Error로 충전이 종료된 경우": CHARGER,  # ended by a charger error
    "고객이 Emergency Button 경우": OTHER,  # emergency button
}
JEJU_COMMS = "통신오류에 의한 무과금 충전 완료한 경우"
JEJU_KIND = {"DC콤보": "CCS", "DC차데모": "CHAdeMO"}


@dataclass(frozen=True)
class Record:
    post: str
    kind: str
    start: datetime
    end: datetime
    kwh: float
    outcome: str
    reason: str

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


def _sound(r: Record) -> bool:
    return r.start <= r.end <= r.start + timedelta(hours=MAX_HOURS) and r.kwh >= 0


def jeju(first: date, last: date, path: Path = RAW / "jeju" / "raw.csv") -> Iterator[Record]:
    """DC fast charger sessions that started from `first` to `last`, both included."""
    seen = set()
    low, high = first.isoformat(), last.isoformat()
    with path.open(encoding="cp949", newline="") as handle:
        rows = csv.reader(handle)
        next(rows)
        for x in rows:
            if not low <= x[6] <= high or x[5] not in JEJU_KIND or not x[15] or x[15] == JEJU_COMMS:
                continue
            key = tuple(x)
            if key in seen:
                continue
            seen.add(key)
            start = datetime.fromisoformat(f"{x[6]}T{int(x[7]):02d}:{x[8]}")
            end = datetime.fromisoformat(f"{x[9]}T{int(x[10]):02d}:{x[11]}")
            record = Record(f"{x[1]}/{x[3]}/{x[5]}", JEJU_KIND[x[5]], start, end, float(x[13]),
                            JEJU_REASON.get(x[15], OTHER), x[15])
            if _sound(record):
                yield record


def jiaxing(first: date, last: date,
            path: Path = RAW / "jiaxing" / "x" / "Dataset" / "Charging_Data.csv") -> Iterator[Record]:
    seen = set()
    low, high = first.isoformat(), last.isoformat()
    with path.open(encoding="gbk", errors="replace", newline="") as handle:
        for x in csv.DictReader(handle):
            begun = x["Start Time"].strip()
            if not low <= begun[:10] <= high:
                continue
            key = tuple(x.values())
            if key in seen:
                continue
            seen.add(key)
            on = lambda name: x[name].strip() == "1"
            if on("is_nonsystem_fault") or on("is_system_issue") or on("is_other_fault"):
                outcome = CHARGER
            elif on("is_EV_fault"):
                outcome = VEHICLE
            else:
                outcome = OK if on("is_full_charge") or on("is_user_stop") else OTHER
            record = Record(x["Charging Post ID"], "DC", datetime.fromisoformat(begun),
                            datetime.fromisoformat(x["End Time"].strip()), float(x["Transaction power/kwh"]),
                            outcome, x["end_cause"])
            if _sound(record):
                yield record


READERS = {"jeju": jeju, "jiaxing": jiaxing}
# Whole Monday-to-Sunday weeks only. Dev was looked at while the test was designed; test was not.
PERIODS = {
    ("jeju", "dev"): (date(2021, 1, 4), date(2021, 12, 26)),
    ("jeju", "test"): (date(2022, 1, 3), date(2022, 6, 26)),
    ("jiaxing", "dev"): (date(2020, 1, 6), date(2020, 12, 27)),
    ("jiaxing", "test"): (date(2021, 1, 4), date(2021, 12, 26)),
}


def read(source: str, split: str) -> list[Record]:
    return list(READERS[source](*PERIODS[source, split]))
