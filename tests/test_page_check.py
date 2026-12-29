from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")
from cfi.real import page_check as pc  # noqa: E402
from cfi.real import unforeseen  # noqa: E402
from tests.test_station import HABIT, MON, week  # noqa: E402

HALF = pc.Kind(lambda monday, rng: {"onset": monday + timedelta(days=2)},
               lambda minutes, p, habit, rng: [replace(m, kw=m.kw / 2) if m.at >= p["onset"] else m for m in minutes])
GONE = pc.Kind(HALF.draw, lambda minutes, p, habit, rng: [m for m in minutes if m.at < p["onset"] or m.plug == 1])


def test_a_new_kind_makes_a_case_only_if_it_changes_enough():
    assert pc.changed(week(), pc.new_case("half", HALF, MON, week(), HABIT)) == 30 * 30
    assert pc.changed(week(), pc.new_case("gone", GONE, MON, week(), HABIT)) == 15 * 30
    assert pc.new_case("nothing", pc.Kind(HALF.draw, lambda minutes, *_: minutes), MON, week(), HABIT) is None


def test_a_new_kind_may_not_change_anything_before_it_starts():
    early = pc.Kind(HALF.draw, lambda minutes, *_: [replace(m, kw=0.0) for m in minutes])
    with pytest.raises(AssertionError, match="before it starts"):
        pc.new_case("early", early, MON, week(), HABIT)


def cases(ai_right, rules_right):
    """16 weeks: healthy, four known and four new kinds. Each function says for week and kind whether the answer is right."""
    out = []
    for w in range(16):
        for k in ("no_fault", *pc.FAULTS, "n1", "n2", "n3", "n4"):
            cause = "other_fault" if k[0] == "n" and k != "no_fault" else k
            wrong = "cable_overheating" if cause != "cable_overheating" else "no_fault"
            group = "unforeseen" if cause == "other_fault" else "healthy" if k == "no_fault" else "known"
            out.append({"id": f"{w}-{k}", "monday": str(w), "kind": k, "group": group, "cause": cause, "page": "",
                        "rule": cause if rules_right(w, k) else wrong, "ai": cause if ai_right(w, k) else wrong})
    return out


def answered(cs, root, monkeypatch):
    monkeypatch.setattr(pc, "ROOT", root)
    for part, some in (("answers", cs), ("again", pc.repeats(cs))):
        for c in some:
            (root / part / c["id"]).mkdir(parents=True)
            pc.write_json(root / part / c["id"] / "diagnosis.json", {"cause": c["ai"]})
            pc.write_json(root / part / c["id"] / "result.json", {"status": "ok", "spent_usd": 0.01})
    return pc.score(cs)


def test_a_clear_gain_needs_all_four_conditions(tmp_path, monkeypatch):
    got = answered(cases(lambda w, k: True, lambda w, k: k not in ("n1", "n2", "n3") or w % 2), tmp_path / "a", monkeypatch)
    assert got["verdict"] == "clear gain" and got["ai_only"] == 24 and got["repeats_that_agree"] == [20, 20] and got["cost_usd"] == 1.64
    got = answered(cases(lambda w, k: True, lambda w, k: k not in ("n1", "n2")), tmp_path / "b", monkeypatch)
    assert got["verdict"] == "no clear difference" and got["p"] < 0.05 and got["ahead_in"] == ["n1", "n2"]
    got = answered(cases(lambda w, k: k != "no_fault" or w > 1, lambda w, k: k not in ("n1", "n2", "n3") or w % 2), tmp_path / "c", monkeypatch)
    assert got["verdict"] == "no clear difference" and got["false_alarms"] == {"ai": 2, "rules": 0}
    got = answered(cases(lambda w, k: k not in ("n1", "n2", "n3"), lambda w, k: True), tmp_path / "d", monkeypatch)
    assert got["verdict"] == "no clear difference" and got["interval"][1] < 0


def test_nothing_is_scored_before_every_page_is_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="not asked"):
        pc.score(cases(lambda w, k: True, lambda w, k: True))


@pytest.mark.parametrize("name", unforeseen.KINDS)
def test_the_new_faults_keep_the_rules(name):
    """Cars overlap here, so that one plug can disturb the other. `new_case` itself checks that nothing changes before the start."""
    base = sorted((replace(m, at=m.at - timedelta(minutes=225) * (m.plug == 2)) for m in week()), key=lambda m: (m.at, m.plug))
    new, old = pc.new_case(name, unforeseen.KINDS[name], MON, base, HABIT), {(m.at, m.plug): m for m in base}
    assert new == pc.new_case(name, unforeseen.KINDS[name], MON, base, HABIT) and new != base
    assert all(m.kw <= old[m.at, m.plug].kw and m.asked_kw == old[m.at, m.plug].asked_kw and m.session == old[m.at, m.plug].session for m in new)


def test_there_are_four_new_kinds_and_none_is_old():
    assert len(unforeseen.KINDS) == 4 and not {*unforeseen.KINDS} & {*pc.FAULTS, "outlet_limited", "sharing_stuck", "dropouts"}
