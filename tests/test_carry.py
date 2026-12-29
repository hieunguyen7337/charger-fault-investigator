from datetime import date, datetime, timedelta

import pytest

np = pytest.importorskip("numpy")
from cfi.real import carry  # noqa: E402
from cfi.real.sources import CHARGER, OK, Record  # noqa: E402
from cfi.real.weeks import Week  # noqa: E402

MON = date(2021, 3, 1)


def week(n, post="a", bad=0):
    monday = MON + timedelta(days=7 * n)
    start = datetime(monday.year, monday.month, monday.day, 8)
    rs = tuple(Record(post, "DC", start + timedelta(hours=8 * i), start + timedelta(hours=8 * i, minutes=1 if i < bad else 30), 0.0 if i < bad else 20.0,
                      CHARGER if i < bad else OK, "") for i in range(20))
    return Week("jeju", post, monday, rs, (rs,) * 5, "charger_fault" if bad >= 4 else "no_fault")


def test_quiet_counts_the_edges_of_the_week():
    w = week(0)
    assert carry.quiet(w.records, w.monday) == pytest.approx(8, abs=0.6)
    assert carry.quiet(w.records[:3], w.monday) == pytest.approx(168 - 24.5)


def test_own_past_needs_four_weeks_and_never_looks_ahead():
    ws = [week(n, p) for n in range(8) for p in "abc"]
    x = np.random.default_rng(0).normal(size=(len(ws), 2))
    got = carry.against_past(ws, x)
    assert np.isnan(got[:12]).all() and not np.isnan(got[12:]).any()
    x[15:] += 100  # weeks 5 to 7
    assert np.allclose(carry.against_past(ws, x)[12:15], got[12:15])


def test_a_network_with_a_higher_usual_level_gets_its_own_limit():
    def net(level):
        rng = np.random.default_rng(level)
        sick = np.arange(400) % 4 == 0
        dead = rng.normal(level / 100, 0.01, 400) + 0.08 * sick
        pair = np.column_stack([dead, np.full(400, level / 100)])
        own = np.column_stack([(dead - level / 100) / 0.01, (dead - level / 100) / 0.01])
        return carry.Net([], sick, {}, dict(zip(carry.FIGURES, (pair, own))))
    low, high = net(2), net(30)
    carried, own = (carry.fit("rule", f, low, np.arange(400))(high) for f in carry.FIGURES)
    assert carry.balanced(own, high.sick) > 0.95 and carry.balanced(carried, high.sick) < 0.6


def test_verdicts_need_both_directions():
    way = lambda low, high, home: {"gains": {"g": {"interval": [low, high]}}, "methods": {"m": {"interval": [0.6, 0.8], "balanced": 0.7, "fitted_at_home": home}}}
    assert carry.verdicts([way(0.01, 0.1, 0.72), way(0.02, 0.1, 0.74)]) == {"g": "better", "carries over: m": "yes"}
    assert carry.verdicts([way(0.01, 0.1, 0.72), way(-0.02, 0.1, 0.76)]) == {"g": "no clear difference", "carries over: m": "no"}


def test_redrawing_centres_on_the_score():
    ws = [week(n, p, 5 if p == "a" and n % 2 else 0) for n in range(10) for p in "abcd"]
    net = carry.Net(ws, np.array([w.label == "charger_fault" for w in ws]), {}, {})
    said = net.sick.copy()
    said[1] = True
    assert carry.Redraw(net).share(said, ~net.sick).mean() == pytest.approx(1 / 35, abs=0.01)
