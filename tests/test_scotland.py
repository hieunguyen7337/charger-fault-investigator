"""The Scottish files: names, times, odd weeks and the comparison with similar chargers. Made-up rows only."""
from collections import Counter
from datetime import date, datetime, time, timedelta

import pytest

from cfi.real import scotland as s


def test_month_comes_from_the_name_or_the_settled_list():
    assert s.month_of("Tickets-SEPT-24-CLEAN-1.xlsx") == "2024-09"
    assert s.month_of("All-Tickets-March-2023.csv") == "2023-03"
    assert s.month_of("Sessions-OCT-24.xlsx") == "2023-10"  # the publisher's name is a year ahead of its content
    with pytest.raises(ValueError):
        s.month_of("Sessions.xlsx")


def test_lengths_and_moments_in_every_form_the_files_use():
    assert s.seconds("02:43:33") == s.seconds(time(2, 43, 33)) == s.seconds(timedelta(seconds=9813)) == s.seconds(9813.0) == 9813
    assert s.seconds("rubbish") is None
    assert s.moment("05/11/2023 23:55") == s.moment("2023-11-05T23:55:00") == datetime(2023, 11, 5, 23, 55)
    assert s.moment("") is None


def test_one_charger_has_one_name():
    names, shown = {"2757": "51100"}, {"51100", "50793"}
    assert s.named(50793.0, names, shown) == s.named("APT50793", names, shown) == "50793"
    assert s.named("2757", names, shown) == "51100"
    assert s.named("CMU2033", names, shown) == "CMU2033"


def test_closed_months_are_dropped_and_a_late_closing_is_only_marked(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "Sessions-Sept-24.csv").write_text("CP ID,Connector Type,Connector,Amount,Consum,Duration,Start\n51,Rapid,1,0,5,600,30/09/2024 23:00\n51,Rapid,1,0,5,600,13/10/2024 01:00\n")
    (raw / "Tickets-SEPT-24.csv").write_text("ID,Charging point,Root cause,Date reported,Closed date\n1,51,CPS Fault,30/09/2024 10:00,14/10/2024 09:00\n")
    monkeypatch.setattr(s, "HOME", tmp_path)
    notes = s.tidy()
    assert notes["files"]["Sessions-Sept-24.csv"]["rows"] == 1
    for name in ("sessions.csv", "tickets.csv"):
        assert "2024-10" not in (tmp_path / "tidy" / name).read_text()
    assert (tmp_path / "tidy" / "tickets.csv").read_text().splitlines()[1].endswith(",1")


def test_odd_weeks_and_the_trace_of_a_ticket():
    pytest.importorskip("numpy")
    from cfi.real import scotland_gates as g
    first = date(2024, 1, 1)
    days = Counter({first + timedelta(days=i): 100 for i in range(70)})
    days[date(2024, 1, 17)], days[date(2024, 2, 7)] = 10, 190
    assert {date(2024, 1, 15), date(2024, 2, 5)} == {w for w in g.odd_weeks(days) if w < date(2024, 3, 4)}
    weeks = {f"c{i}": {first + k * g.WEEK: g.Tally(20, 1) for k in range(9)} for i in range(8)}
    good, hit = [first + k * g.WEEK for k in range(9)], first + 6 * g.WEEK
    weeks["c0"][hit] = g.Tally(5, 1)
    marks = {("c0", hit): Counter({"CPS Fault - Power Supply Issue": 1}), ("c1", hit): Counter({"CPS Remote charge": 1})}
    cs = g.cases(weeks, good, marks, weeks)
    assert Counter(c.group for c in cs) == {"none": 38, "machine": 1, "help": 1}
    found = g.trace("machine", cs, weeks, marks)
    assert found["sessions against usual"]["against similar chargers"] == pytest.approx(-0.75)
    assert g.trace("help", cs, weeks, marks)["sessions against usual"]["against similar chargers"] == pytest.approx(0.0)
