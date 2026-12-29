import random
from datetime import datetime, timedelta

import pytest

pytest.importorskip("numpy")
from cfi.real import station as st  # noqa: E402
from cfi.real.epfl import RATED_KW, Minute  # noqa: E402

MON = datetime(2022, 6, 6)


def week(sessions=42, asked=172.5, minutes=30):
    """One car every four hours, plugs in turn, always 97% of what it asks."""
    return [Minute(MON + timedelta(hours=4 * n, minutes=i), 1 + n % 2, f"s{n}", 0.97 * asked, asked, asked, 20.0 + i)
            for n in range(sessions) for i in range(minutes)]


def test_a_fault_changes_nothing_before_it_starts_and_never_adds_power():
    base = week()
    for cause in st.FAULTS + st.OTHERS[:1] + st.OTHERS[2:]:
        new, p = st.case(cause, MON, base, [0.99, 1.0], "t")
        old = {(m.at, m.plug): m for m in base}
        assert all(m.kw <= old[m.at, m.plug].kw + 1e-9 and m.soc <= old[m.at, m.plug].soc for m in new)
        assert [m for m in new if m.at < p["onset"]] == [m for m in base if m.at < p["onset"]]


def test_less_energy_means_less_charge():
    base = week(1)
    half = [m if i < 10 else m.__class__(**{**m.__dict__, "kw": m.kw / 2}) for i, m in enumerate(base)]
    assert st.charge(base, half)[-1].soc == 20 + 9 + 10
    assert st.charge(base, base) == base


def test_a_cut_session_comes_back_with_the_same_car():
    new = st.cut_short(week(), {"plug": 1, "onset": MON, "chance": 1.0}, random.Random(0))
    found = st.cuts(st.charge(week(), new))
    assert set(found) == {1} and len(found) == 21 and st.cuts(week()) == []


@pytest.mark.parametrize("cause", st.FAULTS)
def test_the_rules_name_each_fault_they_know(cause):
    rules = st.Station([week()])
    rules.fit([rules.look(week())])
    assert rules.usual == pytest.approx(0.97, abs=0.01) and rules.decide(rules.look(week())) == "no_fault"
    assert rules.decide(rules.look(st.case(cause, MON, week(), [0.99, 1.0], "t")[0])) == cause


def test_a_fault_nobody_described_is_called_other():
    rules, dead = st.Station([week()]), [m if i % 9 else m.__class__(**{**m.__dict__, "kw": 0.0}) for i, m in enumerate(week())]
    rules.fit([rules.look(week())])
    assert rules.decide(rules.look(dead)) == "other_fault"


def test_two_cars_share_the_rating():
    pair = [Minute(MON, p, f"s{p}", 80.0, 170.0, 86.0, 50.0) for p in (1, 2)]
    assert st.Station(usual=1.0).meant(pair).tolist() == [RATED_KW / 2] * 2
