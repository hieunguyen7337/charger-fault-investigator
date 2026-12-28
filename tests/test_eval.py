from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

from fixtures_mcp import make_db

from cfi.eval import baselines, run_agent, score

FAKE_AGENT = r'''
import json, sys, time
from pathlib import Path
config, mode, log = sys.argv[1], sys.argv[2], Path(sys.argv[3])
args = json.loads(Path(config).read_text())["mcpServers"]["cfi"]["args"]
db, out = Path(args[args.index("--db") + 1]), Path(args[args.index("--out") + 1])
assert db.is_file() and not list(Path.cwd().iterdir()) and "investigating" in sys.stdin.read()
with log.open("a") as handle:
    handle.write(str(Path.cwd()) + "\n")
use = {"type": "tool_use", "id": "t1", "name": "mcp__cfi__fleet_overview", "input": {}}
usage = {"input_tokens": 10, "output_tokens": 5}
for _ in range(2):  # a repeated message must be counted once
    print(json.dumps({"type": "assistant", "message": {"id": "m1", "usage": usage, "content": [use]}}), flush=True)
if mode == "crash":
    sys.exit(3)
if mode == "hang":
    time.sleep(60)
out.write_text(json.dumps({"cause": "no_fault", "confidence": 1, "evidence_message_ids": [1], "reasoning": "r"}))
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 2, "total_cost_usd": 0.01,
                  "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 7}}))
'''


@pytest.fixture
def setup(tmp_path: Path):
    cases = tmp_path / "data" / "cases" / "dev"
    cases.mkdir(parents=True)
    for name in ("a1", "b2", "c3"):
        make_db(cases / f"{name}.db")
    agent = tmp_path / "fake_agent.py"
    agent.write_text(FAKE_AGENT, encoding="utf-8")
    log = tmp_path / "calls.log"
    command = lambda mode: [sys.executable, str(agent), "{mcp_config}", mode, str(log)]
    return cases, tmp_path / "runs", command, log


def test_runner_saves_results_and_resumes(setup):
    cases, runs, command, log = setup
    first = run_agent.run_split(cases, runs / "r", command("ok"), limit=2, jobs=2)
    assert [r["status"] for r in first] == ["ok", "ok"]
    saved = json.loads((runs / "r" / "a1" / "result.json").read_text())
    assert saved["tool_calls"] == 1 and saved["tokens"]["input_tokens"] == 100 and saved["wall_s"] >= 0
    assert (runs / "r" / "a1" / "transcript.jsonl").stat().st_size > 0
    assert (runs / "r" / "a1" / "diagnosis.json").is_file()

    second = run_agent.run_split(cases, runs / "r", command("ok"))
    assert [r["case_id"] for r in second] == ["c3"]
    assert run_agent.run_split(cases, runs / "r", command("ok")) == []
    folders = [Path(line) for line in log.read_text().splitlines()]
    assert len(folders) == 3 and len(set(folders)) == 3
    for folder in folders:
        assert not folder.resolve().is_relative_to(run_agent.REPO) and not folder.exists()


def test_runner_crash_timeout_and_retry(setup):
    cases, runs, command, _ = setup
    [crash] = run_agent.run_split(cases, runs / "r", command("crash"), limit=1)
    assert crash["status"] == "error" and crash["returncode"] == 3 and crash["tokens"]["input_tokens"] == 10
    assert run_agent.run_split(cases, runs / "r", command("ok"), limit=1) == []  # finished, not rerun unasked
    [again] = run_agent.run_split(cases, runs / "r", command("ok"), limit=1, retry_errors=True)
    assert again["status"] == "ok"
    [slow] = run_agent.run_split(cases, runs / "s", command("hang"), limit=1, timeout=3)
    assert slow["status"] == "timeout" and slow["wall_s"] < 30


def test_default_command_allows_only_this_server():
    command = run_agent.DEFAULT_COMMAND
    assert command[command.index("--tools") + 1] == ""
    assert all(n.startswith("mcp__cfi__") for n in command[command.index("--allowedTools") + 1].split(","))
    assert "--strict-mcp-config" in command and "--max-turns" in command


def test_agent_env_keeps_only_listed_variables(monkeypatch):
    monkeypatch.setattr(run_agent.os, "environ", {
        "PATH": "/fake/bin", "https_proxy": "http://fake:1", "ANTHROPIC_API_KEY": "fake-key",
        "CLAUDECODE": "1", "CLAUDE_CODE_USER_EMAIL": "fake@example.invalid", "CLAUDE_EFFORT": "max",
        "CLAUDE_CODE_INCLUDE_PARTIAL_MESSAGES": "1", "CLAUDE_CODE_MESSAGING_TOKEN": "fake", "SOME_SECRET": "fake",
    })
    env = run_agent.agent_env()
    assert env == {
        "PATH": "/fake/bin", "https_proxy": "http://fake:1", "ANTHROPIC_API_KEY": "fake-key",
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "ENABLE_TOOL_SEARCH": "false",
    }


@pytest.mark.parametrize("keep", [False, True])
def test_runner_gives_the_agent_an_empty_config_folder_unless_told_not_to(setup, monkeypatch, keep):
    cases, runs, _, log = setup
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/fake/config")
    code = ("import os, sys; d = os.environ['CLAUDE_CONFIG_DIR']; "
            "open(sys.argv[1], 'w').write(d + ' ' + str(os.path.isdir(d) and not os.listdir(d)))")
    run_agent.run_split(cases, runs / "r", [sys.executable, "-c", code, str(log)], limit=1, keep_config=keep)
    folder, empty = log.read_text().split()
    assert (folder == "/fake/config", empty == "True") == (keep, not keep)


@pytest.mark.parametrize("successes, n, low, high", [
    (5, 10, 0.2366, 0.7634), (0, 10, 0.0, 0.2775), (10, 10, 0.7225, 1.0), (81, 263, 0.2553, 0.3662),
])
def test_wilson_known_values(successes, n, low, high):
    assert score.wilson(successes, n) == pytest.approx((low, high), abs=5e-4)


def test_score_counts_crashed_and_missing_runs(setup, capsys):
    cases, runs, command, _ = setup
    run_agent.run_split(cases, runs / "r", command("ok"), limit=1)
    run_agent.run_split(cases, runs / "r", command("crash"), limit=2)
    truth = cases.parents[1] / "truth" / "dev.jsonl"
    truth.parent.mkdir()
    rows = [("a1", "no_fault"), ("b2", "cooling_degraded"), ("c3", "site_power_limit")]
    truth.write_text("".join(json.dumps({"case_id": c, "station": "S1", "cause": k}) + "\n" for c, k in rows))
    score.main(["--split", "dev", "--name", "r", "--data-dir", str(cases.parents[1]), "--runs-dir", str(runs)])
    report = json.loads((runs / "r" / "score.json").read_text())
    assert (report["n"], report["correct"]) == (3, 1)
    assert report["missing"] == [{"case_id": "b2", "status": "error"}, {"case_id": "c3", "status": "missing"}]
    assert report["confusion"]["cooling_degraded"] == {"missing": 1}
    assert report["truck_rolls"] == {"needless": 0, "no_dispatch_cases": 2, "missed": 1, "real_fault_cases": 1}
    assert "Missing or crashed: b2 (error), c3 (missing)" in capsys.readouterr().out


def test_evidence_and_truck_rolls(tmp_path):
    make_db(tmp_path / "a1.db")
    folder = tmp_path / "run" / "a1"
    folder.mkdir(parents=True)
    # id 1 is from the station in question, id 70 from another station that was never compared.
    (folder / "diagnosis.json").write_text(json.dumps({"cause": "no_fault", "evidence_message_ids": [1, 1, 70]}))
    truth = {"case_id": "a1", "station": "S1", "cause": "power_module_lost",
             "windows": [{"start": "2026-03-02T00:00:00Z", "end": "2026-03-09T00:00:00Z"}]}
    report = score.score([truth], tmp_path / "run", tmp_path)
    assert (report["evidence"]["good"], report["evidence"]["cited"]) == (1, 2)
    assert report["truck_rolls"]["missed"] == 1


@pytest.mark.parametrize("fault, expected", [
    ("none", "no_fault"), ("capped", "power_module_lost"), ("late", "backend_link_flapping"),
])
def test_rules_baseline(tmp_path, fault, expected):
    cause, evidence = baselines.rules(make_db(tmp_path / "a.db", fault=fault))
    assert cause == expected
    assert bool(evidence) == (expected != "no_fault")


def test_baselines_write_runs_that_score(setup):
    cases, runs, _, _ = setup
    baselines.main(["--split", "dev", "--cases-dir", str(cases), "--runs-dir", str(runs)])
    for which in ("uptime", "rules", "majority"):
        saved = json.loads((runs / f"baseline-{which}-dev" / "a1" / "diagnosis.json").read_text())
        assert saved["cause"] == "no_fault"


def test_module_ceiling_is_found_when_it_starts_mid_week(tmp_path):
    db = make_db(tmp_path / "a.db", fault="capped", sessions_per_station=12)
    with closing(sqlite3.connect(db)) as conn, conn:  # the first three sessions still reach full power
        conn.execute("UPDATE telemetry SET value = 100 WHERE measure = 'power_kw' AND session_id IN "
                     "('S1-0000', 'S1-0001', 'S1-0002')")
    cause, evidence = baselines.rules(db)
    assert cause == "power_module_lost" and evidence


def test_no_module_ceiling_when_a_later_session_passes_it(tmp_path):
    db = make_db(tmp_path / "a.db", fault="capped", sessions_per_station=12)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE telemetry SET value = 100 WHERE measure = 'power_kw' AND session_id = 'S1-0011'")
    assert baselines.rules(db)[0] == "no_fault"


def test_a_car_asking_less_than_usual_here_and_elsewhere_is_its_own_limit(tmp_path):
    db = make_db(tmp_path / "a.db")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE telemetry SET value = 40 WHERE measure IN ('power_kw', 'power_requested_kw') AND "
                     "substr(session_id, -4) >= '0004'")
    assert baselines.rules(db)[0] == "vehicle_side_limit"


def test_fit_keeps_a_value_unless_beaten_and_then_takes_the_middle():
    assert baselines.fit(lambda t: 0) == baselines.START
    assert baselines.fit(lambda t: int(t["drift_temp_excess_c"] >= 10))["drift_temp_excess_c"] == 15.0


def test_every_tuned_setting_exists():
    names = [name for grid in baselines.GRID.values() for name in grid]
    assert len(names) == len(set(names)) and set(names) <= set(baselines.START)
    assert set(baselines.THRESHOLDS) == set(baselines.START)
    assert set(baselines.GRID) == set(baselines.DECISION_ORDER)
