import pytest

pytest.importorskip("numpy")
from cfi.real import station as st  # noqa: E402
from cfi.real import station_page as sp  # noqa: E402
from tests.test_station import HABIT, MON, week  # noqa: E402


def text(kind):
    rules = st.Station([week()])
    healthy = [rules.look(week())]
    known = [(c, rules.look(st.case(c, MON, week(), HABIT, "k")[0])) for c in st.FAULTS]
    rules.fit(healthy, known)
    return sp.page(week() if kind == "no_fault" else st.case(kind, MON, week(), HABIT, "t")[0], rules, healthy, known, [week()])


@pytest.mark.parametrize("kind", ("no_fault", *st.FAULTS, "outlet_limited"))
def test_the_page_gives_figures_and_no_verdict(kind):
    page = text(kind)
    assert not any(word in page for word in (*st.FAULTS, *st.OTHERS, "other_fault", "no_fault", "ALARM", "rules", "again-", "verdict"))
    assert "left if module lost" in page and len(page) < 6000


def test_the_question_names_each_label_once_and_no_practice_kind():
    assert all(sp.QUESTION.count(label) == 1 for label in sp.LABELS)
    assert not any(kind in sp.QUESTION for kind in st.OTHERS)


def test_only_the_six_labels_are_read():
    assert sp.parse('So: {"cause": "other_fault", "reason": "x"}')["cause"] == "other_fault"
    assert sp.parse('{"cause": "dropouts"}') is None and sp.parse("no_fault") is None


def test_a_missing_answer_is_wrong_and_too_few_answers_never_go_on(tmp_path, monkeypatch):
    truths = [{"case_id": f"c{i}", "kind": "dropouts", "monday": "-", "cause": "other_fault"} for i in range(7)]
    monkeypatch.setattr(sp, "ROOT", tmp_path)
    monkeypatch.setattr(sp, "load_truth", lambda path: truths)
    monkeypatch.setattr(sp, "answers", lambda *a: {t["case_id"]: "no_fault" for t in truths})
    monkeypatch.setattr(sp, "run_dir", lambda *a: tmp_path / "agent")
    for i in range(7):
        (tmp_path / "answers" / f"c{i}").mkdir(parents=True)
    for i in range(6):
        sp.write_json(tmp_path / "answers" / f"c{i}" / "result.json", {"status": "ok", "spent_usd": 0.03})
        if i < 5:
            sp.write_json(tmp_path / "answers" / f"c{i}" / "diagnosis.json", {"cause": "other_fault"})
    got = sp.score()
    assert got["right"] == {"page": 5, "rule": 0} and not got["go_on"] and got["asked"] == 6
    sp.write_json(tmp_path / "answers" / "c6" / "result.json", {"status": "no_answer", "spent_usd": 0.03})
    assert sp.score()["go_on"]
