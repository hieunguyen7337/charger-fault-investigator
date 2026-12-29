import sqlite3
from collections import Counter
from datetime import timedelta

import pytest

pytest.importorskip("numpy")
from cfi.labels import LEAK_TERMS  # noqa: E402
from cfi.real import station_agent as sa  # noqa: E402
from cfi.real.station import FAULTS, OTHERS  # noqa: E402
from tests.test_station import HABIT, MON, week  # noqa: E402


def weeks(n=14):
    return {MON + timedelta(weeks=i): [m.__class__(**{**m.__dict__, "at": m.at + timedelta(weeks=i)}) for m in week()] for i in range(n)}


def test_the_plan_is_balanced():
    first = Counter(kinds[0] for _, _, kinds in sa.plan(list(weeks())))
    assert first["no_fault"] == 14 and {first[c] for c in FAULTS} == {7} and sorted(first[c] for c in OTHERS) == [9, 9, 10]


def test_the_task_names_every_label_once_more():
    assert all(sa.PROMPT.count(label) == 2 for label in sa.LABELS) and not any(kind in sa.PROMPT for kind in OTHERS)


def test_a_case_does_not_say_what_was_added(tmp_path):
    truths, made = sa.build(weeks(7), HABIT, tmp_path)
    assert len(made) == len(truths) and len(list(tmp_path.glob("*.db"))) == len(truths)
    words = [w for w in LEAK_TERMS if w != "power_module_lost"] + [*FAULTS, *OTHERS, "again", "other_fault"]
    for t in truths:
        db = sqlite3.connect(tmp_path / f"{t['case_id']}.db")
        text = "\n".join(db.iterdump()).lower()
        db.close()
        assert not [w for w in words if w in text], t["kind"]


def test_it_stops_at_the_limit_or_when_the_outcome_is_settled():
    paid = [{"cost_usd": 0.3}] * 10
    assert sa.stop_reason(paid, 4, 61, 70, 8, 4) is None
    assert "cannot" in sa.stop_reason(paid, 5, 61, 70, 8, 4)
    assert "limit" in sa.stop_reason(paid * 2 + paid[:3], 0, 61, 70, 8, 4)
    assert "limit" in sa.stop_reason([], 0, 61, 70, 0, 4)
