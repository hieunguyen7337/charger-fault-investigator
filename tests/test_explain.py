from datetime import timedelta

import pytest

pytest.importorskip("numpy")
from cfi.real import explain as ex  # noqa: E402
from cfi.real import station as st  # noqa: E402
from tests.test_station import HABIT, MON, week  # noqa: E402


def judge():
    rules = st.Station([week()])
    return rules, [rules.look(week())]


def test_a_stretch_is_found_where_power_was_lost():
    rules, _ = judge()
    cut = [m if not 4 <= i < 14 else m.__class__(**{**m.__dict__, "kw": m.kw / 2}) for i, m in enumerate(week())]
    found = ex.stretches(cut, rules)
    assert len(found) == 1 and ex.stretches(week(), rules) == []
    assert (found[0]["plug"], found[0]["minutes"], found[0]["after"], found[0]["from"]) == (1, 10, 4, MON + timedelta(minutes=4))
    assert found[0]["lost"] == pytest.approx(0.97 * 172.5 / 2 * 10 / 60, rel=0.01)


@pytest.mark.parametrize("kind", st.FAULTS + st.OTHERS[:1])
def test_the_page_gives_the_alarm_and_not_the_answer(kind):
    rules, healthy = judge()
    rules.fit(healthy)
    text = ex.page("other_fault", st.case(kind, MON, week(), HABIT, "t")[0], rules, healthy, [week()])
    assert text.startswith("ALARM: something is wrong") and len(text) < 5000
    assert not any(word in text for word in (*st.FAULTS, *st.OTHERS, "other_fault", "no_fault"))


def test_the_question_has_every_description_once_and_no_label():
    text, letters = ex.question("B-0411", "the page")
    assert sorted(letters.values()) == sorted(ex.CHOICES) and all(text.count(d) == 1 for d in ex.CHOICES.values())
    assert not any(k in text for k in ex.CHOICES) and letters != ex.question("B-0418", "")[1]


def test_answers_are_read_and_nonsense_is_not():
    assert ex.parse('Well: {"choice": "C", "reason": "x"}')["choice"] == "C"
    assert ex.parse('{"choice": "Z"}') is None and ex.parse("C") is None


def test_no_page_is_read_without_a_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "ROOT", tmp_path)
    monkeypatch.setattr(ex, "ask", lambda *a, **k: pytest.fail("it asked"))
    ex.read([{"id": "B-1", "group": "B", "page": ""}], 0, 3)
