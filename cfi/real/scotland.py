"""ChargePlace Scotland: seventy monthly files in many layouts, made into two tidy tables. Plan: docs/SCOTLAND_PLAN.md.

    .tools/mlenv/bin/python -m cfi.real.scotland          reads data/real/scotland/raw, writes data/real/scotland/tidy

Practice months only. A row that starts, or is reported, on 1 October 2024 or later is dropped as it is read and never counted.
A closing time from then on is kept only as "still open". Nothing here is judged: this only reads, names and counts.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Iterator

from cfi.eval.common import write_json
from cfi.real.sources import RAW

HOME = RAW / "scotland"
FIRST, CLOSED = datetime(2022, 10, 1), datetime(2024, 10, 1)
SESSION = ("month", "charger", "connector", "type", "kwh", "seconds", "start", "amount")
TICKET = ("month", "id", "charger", "group", "status", "source", "cause", "opened", "closed", "still_open")
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
# The publisher's names do not always give the month, or give it wrongly; these were settled from the first rows.
NAMED = {"Sessions-PUBLIC.xlsx": "2023-05", "Sessions-OCT-24.xlsx": "2023-10", "October-Sessions.xlsx": "2022-10", "November-Sessions.xlsx": "2022-11",
         "April-Sessions-PUBLIC.xlsx": "2023-04", "March-Public-Sessions.xlsx": "2023-03", "CPS-JULY-Sessions.xlsx": "2024-07", "December-Tickets-1-1.csv": "2022-12"}
HEADS = {"cp id": "charger", "cpid": "charger", "cp_id": "charger", "display id": "charger", "charging point": "charger",
         "connector": "connector", "connector id": "connector", "connector_id": "connector", "connecto id": "connector", "connector type": "type",
         "consum(kwh)": "kwh", "consum": "kwh", "consumed": "kwh", "duration": "seconds", "start": "start", "start time": "start", "starttime": "start",
         "amount": "amount", "amt": "amount", "id": "id", "group": "group", "status": "status", "source": "source", "root cause": "cause",
         "date reported": "opened", "closed date": "closed"}


def month_of(name: str) -> str:
    if name in NAMED:
        return NAMED[name]
    found = re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-_ ]?(?:20)?(2[2-4])", name, re.I)
    if not found:
        raise ValueError(f"no month in the name {name}")
    return f"20{found[2]}-{MONTHS[found[1].lower()]:02d}"


def text(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())


def moment(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    if isinstance(v, date):
        return datetime.combine(v, time())
    s = text(v)
    for shape in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, shape)
        except ValueError:
            pass
    return None


def seconds(v: Any) -> float | None:
    """A length of time. Plain numbers are seconds (September 2024 only)."""
    if isinstance(v, timedelta):
        return v.total_seconds()
    if isinstance(v, datetime):  # over 24 hours, kept by the spreadsheet as a date
        return (v - datetime(1899, 12, 31)).total_seconds()
    if isinstance(v, time):
        return v.hour * 3600 + v.minute * 60 + v.second
    if isinstance(v, (int, float)):
        return float(v)
    found = re.fullmatch(r"(?:(\d+) days? ?,? ?)?(\d+):(\d\d):(\d\d)(?:\.\d+)?", text(v))
    if found:
        d, h, m, s = (int(x or 0) for x in found.groups())
        return d * 86400 + h * 3600 + m * 60 + s
    try:
        return float(text(v))
    except ValueError:
        return None


def number(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def grid(path: Path) -> Iterator[list[Any]]:
    if path.suffix == ".csv":
        raw = path.read_bytes()
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            body = raw.decode("cp1252", "replace")
        yield from csv.reader(body.splitlines())
        return
    from python_calamine import CalamineWorkbook
    book = CalamineWorkbook.from_path(str(path))
    sheet = "Public View Only" if "Public View Only" in book.sheet_names else book.sheet_names[0]
    yield from book.get_sheet_by_name(sheet, load_merged_cells=False).to_python()


def table(path: Path) -> Iterator[dict[str, Any]]:
    rows = (r for r in grid(path) if any(text(c) for c in r))
    names = [HEADS.get(text(c).lower()) for c in next(rows)]
    for r in rows:
        yield {n: c for n, c in zip(names, r) if n}


def charger_names(paths: list[Path]) -> tuple[dict[str, str], set[str]]:
    """Which public name (Display ID) a back office name (Com-ID) stands for, and all public names, from the monthly reports."""
    seen: dict[str, Counter] = {}
    shown = set()
    for p in paths:
        rows = (r for r in grid(p) if any(text(c) for c in r))
        head = [text(c).lower() for c in next(rows)]
        if "com-id" not in head:
            continue
        a, b = head.index("com-id"), head.index("display id")
        for r in rows:
            com, name = text(r[a]).upper(), text(r[b]).upper()
            if com and name:
                seen.setdefault(com, Counter())[name] += 1
                shown.add(name)
    return {com: c.most_common(1)[0][0] for com, c in seen.items() if com not in shown}, shown


def named(v: Any, names: dict[str, str], shown: set[str]) -> str:
    s = text(v).upper()
    if s in shown:
        return s
    if s in names:
        return names[s]
    bare = re.sub(r"^(APT|EFA)(?=\d{5}$)", "", s)
    return bare


def within(month: str, at: datetime) -> bool:
    return f"{at:%Y-%m}" == month


def swapped(at: datetime) -> datetime | None:
    return at.replace(month=at.day, day=at.month) if at.day <= 12 else None


def tidy() -> dict[str, Any]:
    files = sorted((HOME / "raw").iterdir())
    kind = lambda p: "tickets" if "ticket" in p.name.lower() else "sessions" if "session" in p.name.lower() else "reports"
    names, shown = charger_names([p for p in files if kind(p) == "reports"])
    out = HOME / "tidy"
    out.mkdir(exist_ok=True)
    notes: dict[str, Any] = {"public names": len(shown), "back office names": len(names), "files": {}}
    for what, columns, when in (("sessions", SESSION, "start"), ("tickets", TICKET, "opened")):
        with (out / f"{what}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, columns, extrasaction="ignore")
            writer.writeheader()
            for p in (p for p in files if kind(p) == what):
                month, n = month_of(p.name), Counter()
                for row in table(p):
                    at = moment(row.get(when))
                    if at is None:
                        n["no time"] += 1
                        continue
                    if not within(month, at) and (other := swapped(at)) and within(month, other):
                        at, _ = other, n.update(["day and month swapped"])
                    if at >= CLOSED:
                        continue
                    n["rows"] += 1
                    n["other month"] += not within(month, at)
                    row |= {"month": month, "charger": named(row.get("charger", ""), names, shown), when: at.isoformat(sep=" ")}
                    n["no charger"] += not row["charger"]
                    if what == "sessions":
                        long, kwh = seconds(row.get("seconds", "")), number(row.get("kwh"))
                        n["no length"] += long is None
                        n["no energy"] += kwh is None
                        n["no type"] += not text(row.get("type", ""))
                        row |= {"seconds": "" if long is None else round(long), "kwh": "" if kwh is None else kwh, "connector": text(row.get("connector", "")), "type": text(row.get("type", ""))}
                    else:
                        end = moment(row.get("closed"))
                        # A closing time gets the same swap only where it would otherwise lie before the opening.
                        if end and end < at.replace(second=0) and (other := swapped(end)) and other >= at:
                            end, _ = other, n.update(["closing swapped"])
                        late = end is not None and end >= CLOSED
                        n["no closing time"] += end is None
                        row |= {"closed": "" if end is None or late else end.isoformat(sep=" "), "still_open": int(late), "cause": text(row.get("cause", "")),
                                "id": text(row.get("id", "")), "group": text(row.get("group", ""))}
                    writer.writerow(row)
                notes["files"][p.name] = {"month": month, "kind": what, **{k: v for k, v in n.items() if v}}
    write_json(out / "notes.json", notes)
    return notes


def main() -> None:
    notes = tidy()
    print(notes["public names"], "public names,", notes["back office names"], "back office names")
    for name, n in sorted(notes["files"].items(), key=lambda x: (x[1]["kind"], x[1]["month"])):
        print(n["kind"], n["month"], name, {k: v for k, v in n.items() if k not in ("kind", "month")})


if __name__ == "__main__":
    main()
