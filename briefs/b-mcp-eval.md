# Brief B: MCP server, baselines, agent runner and scoring
Read DESIGN.md first: it is the contract. Another worker is building the case databases right now (cfi/sim, cfi/csms, cfi/cases.py),
so build against the SQLite contract in DESIGN.md with your own tiny hand-made fixture databases in tests/fixtures_mcp.py.

## Goal
An MCP server that lets an AI agent investigate one case database read-only and submit one diagnosis, plus the code that runs baselines and
the agent over a split and scores them honestly.

## Files
In scope: cfi/mcp/**, cfi/eval/**, tests/test_mcp*.py, tests/test_eval*.py, tests/fixtures_mcp.py.
Out of scope: cfi/sim/**, cfi/csms/**, cfi/cases.py, cfi/labels.py (import CAUSES from cfi.labels; the other worker creates it as a tuple of the
11 labels in DESIGN order; if it is not there when you test, stub it inside your fixture, do not create the file), DESIGN.md, pyproject.toml.
Do not install packages. Do not commit. Do not run the real agent (`claude`): test the runner with a fake command.

## Constraints
- Use the installed `mcp` package, version 2.4.1. Its API differs from 1.x: read the installed source under .venv before writing code.
- `python -m cfi.mcp --db <file> --out <diagnosis.json>` serves over stdio. Open SQLite with mode=ro. Validate every argument; return short,
  helpful errors. No tool returns more than 4 KB: page or summarise, and say what was cut.
- Tool descriptions say what the tool returns, and never hint which cause goes with which pattern. Domain hints would make the test meaningless.
- Tools and submit rules: DESIGN.md "MCP tools". telemetry_summary gives binned series plus min/median/max; compare_with_peers compares one measure
  or session outcome across stations, with optional grouping by connector, vehicle model, hour of day, or neighbours busy.
- cfi/eval/baselines.py: the three baselines in DESIGN.md. The rules baseline must be a serious attempt (it is the bar the agent must beat):
  one feature function per cause and a readable decision order; thresholds in one dict, to be tuned later on dev only.
- cfi/eval/run_agent.py: for each case, copy the .db to a fresh temporary directory outside the repo, write an MCP config there, and run a configurable
  command (default: `claude -p` with that config, only this server's tools allowed, no built-in tools, a turn limit and a timeout). The agent's
  working directory must not contain the repo or data/truth. Save transcript, diagnosis, wall time, tool calls and token use to runs/<name>/<case_id>/.
  Resume skips finished cases; `--jobs N`; `--limit N`. Check `claude --help` for the current flags.
- cfi/eval/score.py: the only file here that opens data/truth. Everything in DESIGN.md "Scoring". Missing or crashed runs count as not correct and are
  listed. Output runs/<name>/score.json (json.dumps) and a short Markdown table.
- Plain, small modules with type hints. Standard library only besides `mcp`.

## Verify (run all, and paste the real output)
    uv run --no-sync pytest -q tests/test_mcp*.py tests/test_eval*.py
Tests must include: an in-memory or stdio client session that lists and calls every tool; the read-only guarantee; a second submission refused; an unknown
message id refused; output size limit; the runner with a fake agent command, resume included; Wilson interval against known values; score of a crashed run.

## Return
Files changed; verifier output; tool list with one-line descriptions; every deviation from DESIGN.md; anything unresolved.
