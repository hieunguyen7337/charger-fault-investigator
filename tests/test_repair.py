import copy
import json
from datetime import timedelta

import pytest
from test_real import MON, rec

pytest.importorskip("cfi.real.sessions", reason="needs the ml dependency group")
from cfi.real import repair, repair_check  # noqa: E402
from cfi.real.sessions import Session  # noqa: E402

DAY = getattr(MON, "date", lambda: MON)()


def fleet(outcome="ok", weeks=1):
    """Twenty chargers, twenty sessions each. Charger p00 has 6 short ones, p01 has 3. Two customers go on to p05."""
    out = []
    for w in range(weeks):
        for c in range(20):
            for i in range(20):
                bad = i < {0: 6, 1: 3}.get(c, 0)
                out.append(Session(rec(f"p{c:02d}", 168 * w + 5 * i + c / 100, 1.0 if bad else 30.0, 0.0 if bad else 15.0, outcome),
                                   f"user-{c}-{i}", "site"))
        out += [Session(rec("p05", 168 * w + 5 * i + 0.2), f"user-0-{i}", "site") for i in range(2)]
    return sorted(out, key=lambda s: (s.r.start, s.r.post, s.r.end))


def rows(sessions):
    return [{"post": s.r.post, "kind": s.r.kind, "user": s.user, "start": s.r.start, "end": s.r.end, "kwh": s.r.kwh, "short": s.dead} for s in sessions]


def test_the_list_takes_one_in_ten_worst_first_with_figures_from_the_records():
    made = repair.make("jiaxing", fleet(), DAY, False)
    assert (made["scored"], made["listed"]) == (20, 2) and [e["charger"] for e in made["chargers"]] == ["p00", "p01"]
    first = made["chargers"][0]
    assert (first["sessions"], first["dead"], first["longest_run"], first["others_dead_share"]) == (20, 6, 6, 0)
    assert (first["dead_then_here"], first["dead_then_elsewhere"], len(first["look_at"])) == (0, 2, 5)
    assert repair_check.recount(rows(fleet()), made) == []


def test_later_weeks_and_stop_reasons_do_not_change_the_list():
    made = repair.make("jiaxing", fleet(weeks=1), DAY, False)
    assert repair.make("jiaxing", fleet("charger", weeks=2), DAY, False) == made
    second = repair.make("jiaxing", fleet(weeks=2), DAY + timedelta(days=7), False)["chargers"][0]
    assert (second["before_sessions"], second["before_dead"]) == (20, 6)


@pytest.mark.parametrize("name", ["sessions", "dead", "others_dead_share", "longest_run", "days_with_dead", "before_dead", "before_weeks", "accounts",
                                  "dead_then_here", "dead_then_elsewhere", "under_half_usual", "others_under_half_share", "score"])
def test_the_recount_notices_a_wrong_figure(name):
    made = copy.deepcopy(repair.make("jiaxing", fleet(), DAY, False))
    made["chargers"][0][name] += 1
    assert any(f" {name}: " in w for w in repair_check.recount(rows(fleet()), made))


def test_the_page_shows_no_customer_and_names_no_cause():
    made = repair.make("jiaxing", fleet(), DAY, False)
    text = json.dumps(made) + repair.page(made)
    assert "user-" not in text and "secret reason" not in text
    assert "6 of its 20 sessions (30%) were short or empty" in text


def test_the_model_needs_26_earlier_weeks():
    with pytest.raises(ValueError, match="26 earlier weeks"):
        repair.make("jiaxing", fleet(weeks=3), DAY + timedelta(days=14), True)


def test_the_recount_notices_swapped_figures_and_wrong_sessions():
    right = repair.make("jiaxing", fleet(), DAY, False)
    swapped = copy.deepcopy(right)
    a, b = swapped["chargers"]
    a["charger"], b["charger"] = b["charger"], a["charger"]
    assert repair_check.recount(rows(fleet()), swapped)
    for change in (lambda s: s.clear(), lambda s: s[0].update(minutes=999), lambda s: s.reverse()):
        made = copy.deepcopy(right)
        change(made["chargers"][0]["look_at"])
        assert any("look_at" in w for w in repair_check.recount(rows(fleet()), made))


def test_a_list_that_reads_later_weeks_is_caught():
    honest = lambda s, m: repair.make("jiaxing", s, m, False)
    leaking = lambda s, m: honest(s, m) | {"scored": len(s)}
    for maker, caught in ((honest, []), (leaking, [str(DAY)])):
        assert repair_check.changed(maker, {DAY: maker(fleet(weeks=2), DAY)}, {DAY: fleet(weeks=1)}) == caught


def test_a_session_that_overlaps_the_short_one_is_not_after_it():
    short, person = Session(rec("a", 1, 10.0, 0.5), "u", "s"), {"u": [0, 1]}
    for hour, want in ((1.1, (0, 0)), (1 + 10 / 60, (0, 1)), (1.6, (0, 1)), (1.7, (0, 0))):
        assert repair.moved_on([short, Session(rec("b", hour), "u", "s")], person, [0]) == want


def test_sentences_stay_quiet_when_there_is_too_little_to_go_on():
    e = {"sessions": 100, "dead": 10, "others_dead_share": 0.12, "before_sessions": 14, "before_dead": 14, "before_weeks": 1,
         "longest_run": 1, "days_with_dead": 1}
    text = " ".join(repair.reasons(e))
    assert "weeks before" not in text and "not above the typical other charger's" in text and "check this one last" not in text
    past = [Session(rec("b", i, kwh=40.0), "u", "s") for i in range(5)] + [Session(rec("a", 200, kwh=5.0), "u", "s")]
    begin = past[0].r.start + timedelta(days=7)
    assert repair.little(past, {"u": list(range(6))}, [5], begin) == 1
    assert repair.little(past[1:], {"u": list(range(5))}, [4], begin) == 0  # four earlier sessions are not enough
