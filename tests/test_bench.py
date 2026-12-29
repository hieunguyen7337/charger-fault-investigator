from datetime import date, datetime, timedelta

import pytest

pytest.importorskip("numpy")
from cfi.real import bench  # noqa: E402
from cfi.real.sources import CHARGER, OK, Record  # noqa: E402
from cfi.real.weeks import Week  # noqa: E402


def week(n, faults, disputed=0):
    start = datetime(2021, 3, 1, 8)
    reasons = ["BMS failure"] * disputed + ["DC Output Fault"] * (faults - disputed) + ["fine"] * (n - faults)
    rs = tuple(Record("a", "DC", start + timedelta(hours=i), start + timedelta(hours=i, minutes=30), 20.0, OK if r == "fine" else CHARGER, r) for i, r in enumerate(reasons))
    return Week("jiaxing", "a", date(2021, 3, 1), rs, (), None)


@pytest.mark.parametrize("n, faults, disputed, unknown, want", [
    (20, 8, 0, 0, ("firm", [])),
    (20, 4, 0, 0, ("borderline", ["one session decides"])),
    (20, 8, 6, 0, ("borderline", ["disputed reasons decide"])),
    (20, 8, 0, 30, ("borderline", ["unknown reasons decide"])),
    (20, 5, 1, 0, ("borderline", ["only together"])),
    (20, 0, 0, 0, ("firm", [])),
    (20, 3, 0, 0, ("borderline", ["one session decides"])),
    (20, 1, 0, 10, ("borderline", ["unknown reasons decide"])),
])
def test_grades(n, faults, disputed, unknown, want):
    assert bench.grade(week(n, faults, disputed), unknown) == want


def test_a_firm_label_is_the_same_label():
    for faults in range(21):
        for disputed in range(faults + 1):
            w = week(20, faults, disputed)
            if bench.grade(w)[0] == "firm" and bench.failing(faults, 20):
                assert bench.failing(faults - disputed - 1, 20)
