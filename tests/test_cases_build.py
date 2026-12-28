import json
import sqlite3

import pytest

from cfi import cases
from cfi.labels import CAUSES, LEAK_TERMS
from cfi.sim.faults import MODULE_CHOICES, ONSET_DAYS, RANGES


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("cases")
    record = cases.build_case("dev", "payment_auth_timeout", 0, root)
    return root, record


def dump(path):
    db = sqlite3.connect(path)
    try:
        return list(db.iterdump())
    finally:
        db.close()


def test_same_split_and_seed_give_identical_rows(built, tmp_path):
    root, record = built
    again = cases.build_case("dev", "payment_auth_timeout", 0, tmp_path)
    assert again == record
    name = f"cases/dev/{record['case_id']}.db"
    assert dump(root / name) == dump(tmp_path / name)


def test_no_leaks_and_uptime_floor(built):
    root, record = built
    db = sqlite3.connect(root / "cases" / "dev" / f"{record['case_id']}.db")
    meta = dict(db.execute("SELECT key, value FROM meta"))
    assert set(meta) == {"case_id", "station_in_question", "window_start", "window_end", "complaint"}
    assert meta["station_in_question"] == record["station"]
    assert cases.leaks(db) == []
    stations = [r[0] for r in db.execute("SELECT station_id FROM stations")]
    assert len(stations) == 6
    for station in stations:
        assert cases.uptime(db, station) >= cases.MIN_UPTIME
    db.close()
    assert (root / "cases" / "dev" / f"{record['case_id']}.db").stat().st_size < 25e6


def test_effects_redraws_and_regulars_stay_out_of_the_database(built):
    root, record = built
    assert record["effects"]["drivers_left"] >= 4 and record["redraws"] >= 0
    world, _, _ = cases.draw_case("dev", "payment_auth_timeout", 0)
    db = sqlite3.connect(root / "cases" / "dev" / f"{record['case_id']}.db")
    columns = [r[1] for t in ("meta", "stations") for r in db.execute(f"PRAGMA table_info({t})")]
    text = json.dumps([columns] + [db.execute(f"SELECT * FROM {t}").fetchall() for t in ("meta", "stations")]).lower()
    db.close()
    for word in ("effect", "redraw", "regular", *record["effects"], *(s.regular.lower() for s in world.stations)):
        assert word not in text, word


def test_complaints_cannot_give_the_cause_away():
    every = {p for pool in cases.POOLS.values() for p in pool} | set(cases.GENERAL)
    for phrase in every:
        assert not [t for t in LEAK_TERMS if t in phrase.lower()]
        sharing = [c for c in CAUSES if phrase in cases.POOLS[c] + cases.GENERAL]
        assert len(sharing) >= 3 and "no_fault" in sharing


def test_splits_use_different_ids_and_shifted_ranges():
    ids = [cases.case_id_for(s, c, i) for s, n in cases.PER_CAUSE.items() for c in CAUSES for i in range(n)]
    assert len(ids) == len(set(ids)) == 88 + 66
    assert ONSET_DAYS["dev"] != ONSET_DAYS["test"] and MODULE_CHOICES["dev"] != MODULE_CHOICES["test"]
    for cause in CAUSES:
        for key, value in RANGES[cause]["dev"].items():
            assert RANGES[cause]["test"][key] != value, (cause, key)


def test_cli_build_and_check(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cases, "work_causes", lambda: ("no_fault",))
    cases.main(["build", "--split", "dev", "--per-cause", "1", "--root", str(tmp_path)])
    lines = (tmp_path / "truth" / "dev.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["cause"] for x in lines] == ["no_fault"]
    cases.main(["check", "--split", "dev", "--root", str(tmp_path)])
    assert "1 cases: OK" in capsys.readouterr().out
