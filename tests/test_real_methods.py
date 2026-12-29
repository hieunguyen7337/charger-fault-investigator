import json
import sys

import pytest
from test_real import fleet, group, rec

from cfi.real import compare, oneshot
from cfi.real.features import History, shape, week_features
from cfi.real.weeks import weeks


def failing_week():
    return next(w for w in weeks("x", fleet()) if w.post == "a")


def test_shape_counts_dead_sessions_streaks_and_retries():
    s = shape(tuple([rec("a", 0, 1.0, 0.0), rec("a", 0.1, 1.0, 0.0), rec("a", 5), rec("a", 6)]))
    assert (s["dead"], s["streak"], s["retries"]) == (0.5, 2, 0.25)  # the second dead session has no quick follow-up
    assert s["kw"] == 30.0  # 15 kWh in 30 minutes


def test_features_never_change_with_the_operators_reason():
    good = {w.post: week_features(w) for w in weeks("x", fleet())}
    hidden = {w.post: week_features(w) for w in weeks("x", [r.__class__(**{**r.__dict__, "outcome": "ok", "reason": "?"}) for r in fleet()])}
    assert good == hidden


def test_history_reads_only_earlier_weeks():
    week = failing_week()
    this_and_later = History([*fleet(), *(rec("a", 7 * 24 + i, 1.0, 0.0) for i in range(5))])
    assert this_and_later.features(week) == {"past_sessions": 0.0, "past_dead": -1.0, "last_week_dead": -1.0}
    before = History([rec("a", -24, 1.0, 0.0), rec("a", -20)])
    assert before.features(week)["last_week_dead"] == 0.5


def test_the_question_text_hides_reason_label_and_names():
    text = oneshot.text(failing_week())
    assert "secret reason" not in text and "2021" not in text and "score" not in text
    assert text.count("\nMon ") == 20
    assert "one in ten was under" not in text and "one in ten was under" in oneshot.text(failing_week(), informed=True)
    assert "at 0.70" in oneshot.text(failing_week(), 0.7)


def test_reply_parsing_takes_the_last_valid_answer():
    assert oneshot.parse('{"cause": "no_fault"} then {"cause": "charger_fault", "confidence": 0.7}')["cause"] == "charger_fault"
    assert oneshot.parse('{"cause": "aliens"}') is None and oneshot.parse("no idea") is None


def test_a_failed_call_is_counted_and_a_bad_reply_is_not_an_answer(tmp_path):
    broken = [sys.executable, "-c", "print('not json')"]
    assert oneshot.ask(broken, "q", tmp_path) == "error" and oneshot.ask(broken, "q", tmp_path) == "error"
    assert json.loads((tmp_path / "result.json").read_text())["attempts"] == 2
    vague = [sys.executable, "-c", "print('{\"result\": \"maybe\"}')"]
    assert oneshot.ask(vague, "q", tmp_path) == "no_answer" and not (tmp_path / "diagnosis.json").exists()


def test_gate_and_vote():
    assert compare.gate(0.95, "no_fault") == "charger_fault" and compare.gate(0.1, "charger_fault") == "no_fault"
    assert compare.gate(0.6, "no_fault") == "no_fault" and compare.gate(0.2, "missing") == "missing"
    assert compare.vote("charger_fault", "no_fault", "charger_fault") == "charger_fault"
    assert compare.vote("charger_fault", "no_fault", "missing") == "insufficient_evidence"


def test_holm_and_auc():
    assert compare.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    assert compare.auc([0.9, 0.5], [0.5, 0.1]) == 0.875 and compare.auc([], [0.1]) is None


def test_strict_label_drops_causes_that_may_be_the_cars():
    bad = tuple(rec("a", i, 1.0, 0.0, "charger", "BMS failure") for i in range(4))
    assert compare.strict_label((*bad, *group("a")[4:])) is None
    assert compare.strict_label(tuple(group("a", 4))) == "charger_fault"


def test_trained_models_learn_a_plain_pattern_and_weigh_cells_equally():
    ml = pytest.importorskip("cfi.real.ml", reason="needs the ml dependency group")
    ws = [w for k in range(8) for w in weeks("jeju", [r.__class__(**{**r.__dict__, "post": f"{r.post}{k}"}) for r in fleet()])]
    w = ml.weights(ws)
    assert sum(w[[x.label == "charger_fault" for x in ws]]) == pytest.approx(sum(w) / 2)
    plain = [week_features(x) for x in ws]
    x = ml.matrix(ws, plain, {"jeju": History([])}, True)
    p = ml.fit("logistic", ws, x).predict_proba(x)[:, 1]
    assert min(v for v, q in zip(p, ws) if q.label == "charger_fault") > max(v for v, q in zip(p, ws) if q.label == "no_fault")


def test_give_away_check_sees_a_separating_number_and_not_noise():
    from cfi.real import leaks
    good = leaks.cut([5.0, 6.0], [1.0, 2.0])
    assert good == (5.0, True) and leaks.balanced([5.5, 9.0], [0.0, 4.0], good) == 1.0
    assert leaks.cut([1.0], [5.0])[1] is False  # lower means failing
    assert leaks.balanced([1.0, 9.0], [1.0, 9.0], good) == 0.5


def test_every_week_check_compares_at_the_same_number_of_alarms():
    everyweek = pytest.importorskip("cfi.real.everyweek", reason="needs the ml dependency group")
    np = pytest.importorskip("numpy")
    sick = np.array([True, False, True, False])
    raised = everyweek.top(np.array([0.9, 0.8, 0.1, 0.8]), 2)
    assert raised.tolist() == [True, True, False, False]
    assert everyweek.alarms(raised, sick) == {"alarms": 2, "right": 0.5, "found": 0.5}


def test_rankings_flag_a_fixed_share_in_each_week():
    ranked = pytest.importorskip("cfi.real.ranked", reason="needs the ml dependency group")
    np = pytest.importorskip("numpy")
    scores, when = np.array([0.1, 0.7, 0.7, 0.9, 0.9, 0.2]), [1, 1, 1, 2, 2, 2]
    flags = ranked.flag(scores, when, 0.1)
    assert flags.tolist() == [False, True, False, True, False, False]  # at least one a week, and ties go to the first
    assert ranked.flag(np.arange(25.0), [1] * 25, 0.1).sum() == 3  # 2.5 is rounded up
    ruled = np.array([True, False, False, False, False, False])
    assert ranked.flag(scores, when, ruled).tolist() == [False, True, False, False, False, False]  # none where the rule had none
    sick = np.array([False, True, True, False, False, False])
    assert ranked.gain(flags, ruled, sick, list("aabccc"), when, 50)["gain"] == 0.5
    same = ranked.gain(flags, flags, sick, list("aabccc"), when, 50)
    assert set(same.values()) == {0.0}


def test_interval_redraws_weeks_as_well_as_chargers():
    ranked = pytest.importorskip("cfi.real.ranked", reason="needs the ml dependency group")
    np = pytest.importorskip("numpy")
    # Every charger fails every week. The method finds all of week 1 and none of week 2, so only the weeks matter.
    when = [1, 2] * 10
    out = ranked.gain(np.array([w == 1 for w in when]), np.zeros(20, bool), np.ones(20, bool), [str(i // 2) for i in range(20)], when, 400)
    assert out["gain"] == 0.5 and out["sd_chargers"] == 0.0 and (out["low"], out["high"]) == (0.0, 1.0)


def test_session_inputs_use_no_later_week_and_no_outcome():
    sessions = pytest.importorskip("cfi.real.sessions", reason="needs the ml dependency group")
    np = pytest.importorskip("numpy")
    make = lambda i, hour, dead, outcome="ok": sessions.Session(
        rec("ab"[i % 2], hour, 1.0 if dead else 30.0, 0.0 if dead else 15.0, outcome), "uvw"[i % 3], "s", 5.0)
    early = [make(i, 3 * i, i % 4 == 0) for i in range(50)]  # Monday to Sunday
    late = [make(i, 170 + 3 * i, True) for i in range(20)]
    changed = [make(i, 3 * i, i % 4 == 0, "charger") for i in range(50)]
    alone, more, other = (sessions.describe(s) for s in (early, early + late, changed))
    for name in alone:
        np.testing.assert_array_equal(alone[name], more[name][:50], err_msg=name)
        np.testing.assert_array_equal(alone[name], other[name], err_msg=name)


def test_a_driver_who_moves_to_the_next_charger_is_seen():
    sessions = pytest.importorskip("cfi.real.sessions", reason="needs the ml dependency group")
    f = sessions.describe([sessions.Session(rec("a", 0, 1.0, 0.0), "u", "s"), sessions.Session(rec("b", 0.1), "u", "s"),
                           sessions.Session(rec("b", 30), "u", "s")])
    assert f["again_else"].tolist() == [1, 0, 0] and f["again_here"].tolist() == [0, 0, 0]
    assert f["came_from_dead"].tolist() == [0, 1, 0] and f["again_kwh"][0] == 15.0
