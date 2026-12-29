from datetime import timedelta

import pytest

pytest.importorskip("numpy")
from cfi.real import session_figures as sf  # noqa: E402
from cfi.real import station as st  # noqa: E402
from tests.test_station import HABIT, MON, week  # noqa: E402

FINE = [sf.figures(week())]


def test_a_normal_week_has_plain_figures():
    f = FINE[0]
    assert f[1]["sessions"] == f[2]["sessions"] == 21 and f[1]["length"] == 30 and f[1]["end level"] == 49 and f[1]["short"] == 0
    assert f[1]["quiet"] == pytest.approx(7.5, abs=0.1) and f[1]["passed over"] == 1 and sf.odd(f, FINE) == []


def test_a_silent_plug_is_noticed_also_at_the_end_of_the_week():
    dead = [m for m in week() if m.plug == 1 or m.at < MON + timedelta(days=5)]
    f = sf.figures(dead)
    assert f[2]["quiet"] > 40 and f[2]["passed over"] == 6 and {"quiet 2", "passed over 2"} <= set(sf.odd(f, FINE))
    assert sf.figures([m for m in week() if m.plug == 1])[2]["passed over"] == 21


def test_charges_that_stop_when_a_car_arrives_are_counted():
    long = [m for n in range(8) for m in week(1, minutes=60) for m in [m.__class__(**{**m.__dict__, "at": m.at + timedelta(hours=4 * n), "session": f"a{n}"})]]
    late = [m.__class__(**{**m.__dict__, "at": m.at + timedelta(minutes=30), "plug": 2, "session": f"b{m.session}"}) for m in long]
    both = sorted(long + late, key=lambda m: (m.at, m.plug))
    cut = [m for m in both if m.plug == 2 or m.at.minute <= 30]
    assert sf.figures(both)[0] == {"met": 8, "stopped": 0}
    assert sf.figures(cut)[0] == {"met": 8, "stopped": 1} and sf.odd(sf.figures(cut), [sf.figures(both)]).count("stopped 0") == 1


def test_the_old_answer_stands_unless_it_was_no_fault():
    bad = sf.figures([m for m in week() if m.plug == 1])
    assert sf.decide("no_fault", bad, FINE) == "other_fault" and sf.decide("cable_overheating", bad, FINE) == "cable_overheating"
    assert sf.decide("no_fault", FINE[0], FINE) == "no_fault"


def test_the_fuller_page_is_the_old_one_with_more_figures_and_no_verdict():
    rules = st.Station([week()])
    healthy, known = [rules.look(week())], [(c, rules.look(st.case(c, MON, week(), HABIT, "k")[0])) for c in st.FAULTS]
    rules.fit(healthy, known)
    old, new = sf.page(week(), rules, healthy, known, [week()]), sf.fuller_page(week(), rules, healthy, known, [week()])
    assert all(line in new for line in old.splitlines()) and "longest quiet spell" in new and new.endswith(old.splitlines()[-1])
    assert not any(w in new for w in (*st.FAULTS, *st.OTHERS, *sf.KINDS, "other_fault", "no_fault"))
