import json
import random
import sqlite3
from datetime import date, datetime, timedelta

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from cfi.mcp.tools import Toolbox
from cfi.real import epfl, rule, suite
from cfi.real.casefile import write_week
from cfi.real.sources import CHARGER, OK, VEHICLE, Record, jeju, jiaxing
from cfi.real.weeks import FAULT_SHARE, label, sample, weeks

MON = datetime(2021, 3, 1)


def rec(post="a", hour=0, minutes=30.0, kwh=15.0, outcome=OK, reason="secret reason"):
    start = MON + timedelta(hours=hour)
    return Record(post, "CCS", start, start + timedelta(minutes=minutes), kwh, outcome, reason)


def group(post, bad=0, n=20, outcome=CHARGER):
    return [rec(post, i, 1.0, 0.0, outcome) if i < bad else rec(post, i) for i in range(n)]


def fleet(bad=5):
    return [r for p in "abcdef" for r in group(p, bad if p == "a" else 0)]


def test_labels_come_from_the_operators_reasons():
    assert label(tuple(group("a", 4))) == "charger_fault" and 4 / 20 == FAULT_SHARE
    assert label(tuple(group("a", 3))) is None  # some faults, too few to call failing
    assert label(tuple(group("a", 0))) == "no_fault"
    assert label(tuple(group("a", 5, outcome=VEHICLE))) is None  # the car's fault is neither


def test_weeks_need_enough_sessions_and_five_peers():
    assert len(weeks("x", fleet())) == 6
    assert weeks("x", [r for r in fleet() if r.post != "f"]) == []
    assert "a" not in {w.post for w in weeks("x", fleet() + group("g") + []) if len(w.records) < 15}


def test_sample_is_balanced_repeatable_and_one_per_charger():
    found = [w for w in weeks("x", fleet()) if w.label]
    one = sample(found, 30, "s")
    assert [w.label for w in one] == ["charger_fault", "no_fault"] and one == sample(found, 30, "s")


def test_rule_needs_both_share_and_ratio():
    assert rule.decide(0.25, 0.0) == "charger_fault"
    assert rule.decide(0.05, 0.0) == "no_fault"
    assert rule.decide(0.25, 0.20) == "no_fault"  # the peers are as bad
    assert rule.tune([w for w in weeks("x", fleet()) if w.label])[0] in rule.GRID_SHARE


def test_case_hides_the_answer_and_missing_power(tmp_path):
    week = next(w for w in weeks("x", fleet()) if w.post == "a")
    truth = write_week(week, tmp_path)
    db = sqlite3.connect(tmp_path / f"{truth['case_id']}.db")
    text = "\n".join(db.iterdump()).lower()
    for word in ("secret reason", "charger_fault", "no_fault", "stoppedreason", "x/a"):
        assert word not in text
    assert db.execute("SELECT COUNT(*), COUNT(peak_kw), COUNT(stop_reason) FROM sessions").fetchone() == (120, 0, 0)
    mine = db.execute("SELECT COUNT(*) FROM sessions WHERE station_id=? AND energy_kwh < 1", (truth["station"],))
    assert mine.fetchone()[0] == 5


def test_submission_uses_the_labels_of_the_set(tmp_path):
    truth = write_week(weeks("x", fleet())[0], tmp_path)
    box = Toolbox(tmp_path / f"{truth['case_id']}.db", tmp_path / "d.json", suite.LABELS)
    with pytest.raises(ToolError):
        box.submit_diagnosis("cooling_degraded", 0.5, [], "x")
    assert "recorded" in box.submit_diagnosis("charger_fault", 0.5, [1], "x")
    assert json.loads((tmp_path / "d.json").read_text())["cause"] == "charger_fault"


def test_jeju_reader_keeps_dc_drops_placeholders_and_duplicates(tmp_path):
    ok, err = "정상적으로 충전이 완료된 경우", "충전기 Error로 충전이 종료된 경우"
    row = lambda kind, why, minute="10:00": f"o,S1,n,1,n1,{kind},2021-03-01,9,{minute},2021-03-01,9,40:00,00:30:00,12.5,1,{why}"
    lines = ["h", row("DC콤보", ok), row("DC콤보", ok), row("DC콤보", err, "11:00"), row("완속", ok, "12:00"),
             row("DC콤보", "통신오류에 의한 무과금 충전 완료한 경우", "13:00"), row("DC콤보", "", "14:00")]
    path = tmp_path / "j.csv"
    path.write_text("\n".join(lines), encoding="cp949")
    got = list(jeju(date(2021, 1, 1), date(2021, 12, 31), path))
    assert [r.outcome for r in got] == [OK, CHARGER] and got[0].minutes == 30
    assert list(jeju(date(2022, 1, 1), date(2022, 12, 31), path)) == []


def test_jiaxing_reader_tells_charger_from_vehicle_faults(tmp_path):
    flags = ["is_full_charge", "is_user_stop", "is_nonsystem_fault", "is_system_issue", "is_EV_fault", "is_other_fault"]
    head = "Charging Post ID,Transaction power/kwh,Start Time,End Time,end_cause," + ",".join(flags)
    body = [f"7,5.0,2020-03-02 0{i}:00:00\t,2020-03-02 0{i}:20:00\t,c{i}," + ",".join("1" if k == i else "0" for k in range(6))
            for i in range(6)]
    path = tmp_path / "x.csv"
    path.write_text("\n".join([head, *body]), encoding="gbk")
    got = [r.outcome for r in jiaxing(date(2020, 1, 1), date(2020, 12, 31), path)]
    assert got == [OK, OK, CHARGER, CHARGER, VEHICLE, CHARGER]


def test_lost_module_caps_the_station_and_shares_the_rest():
    at = lambda h, plug, kw: epfl.Minute(MON + timedelta(hours=h), plug, str(plug), kw, 200, 172.5, 50)
    before = [at(1, 1, 170), at(30, 1, 170), at(31, 1, 120), at(31, 2, 40)]
    after = epfl.lose_module(before, MON + timedelta(days=1), [1.0], random.Random(1))
    cap = 172.5 * 5 / 6
    assert [round(m.kw, 2) for m in after] == [170, cap, round(cap - 40, 2), 40]
    assert epfl.short_minutes(before, after) == 2


def test_exact_mcnemar_and_summary():
    assert suite.mcnemar(9, 6) == pytest.approx(0.607, abs=1e-3)  # the figure in docs/RESULTS_TEST.md
    assert suite.mcnemar(0, 0) == 1.0
    truths = [{"case_id": c, "cause": t} for c, t in (("1", "charger_fault"), ("2", "charger_fault"), ("3", "no_fault"), ("4", "no_fault"))]
    s = suite.summary(truths, {"1": "charger_fault", "2": "insufficient_evidence", "3": "charger_fault", "4": "missing"})
    assert (s["correct"], s["found"], s["cleared"], s["false_alarms"], s["missing"]) == (1, 1, 0, 1, 1)


def test_epfl_plugs_number_their_own_sessions(tmp_path):
    paths = []
    for plug in (1, 2):
        path = tmp_path / f"{plug}.csv"
        path.write_text(f"Date and time,CCS,Session\n44663.5,CCS{plug},7,50000,172500,90000,1,1,1,800,40\n44663.6,CCS{plug}\n")
        paths.append(path)
    got = epfl.load(tuple(paths))
    assert [m.session for m in got] == ["CCS1-7", "CCS2-7"] and got[0].kw == 50 and got[0].soc == 40


def test_added_fault_wobbles_like_the_real_limit():
    before = [epfl.Minute(MON + timedelta(days=2, minutes=i), 1, "1", 170, 200, 172.5, 50) for i in range(50)]
    after = epfl.lose_module(before, MON, [0.95, 0.96, 0.97, 0.98], random.Random(1))
    assert len({m.kw for m in after}) == 4 and max(m.kw for m in after) <= 172.5 * 5 / 6
