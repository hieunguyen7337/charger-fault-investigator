# Brief E: a fair rules opponent, then a three-case agent trial
Read DESIGN.md first (the contract), then docs/RESULTS_SIM.md. The agent must later beat the rules baseline, so the rules must be as good as
honest tuning makes them.

## Goal
1. Tune the hand-written rules in cfi/eval/baselines.py on the DEV split only. Weakest today: power_module_lost 2/8, site_power_limit 4/8.
   Rules may use only what the MCP tools expose from the case database. Each rule needs a physical reason in one comment line. No rule may
   key on a station id, case id, message count or other accident of the simulator.
2. Because dev is used for tuning, also report a leave-one-index-out check: choose thresholds on 7 of the 8 indices, score the eighth, over
   all 8. If thresholds are not chosen by code, say so and report the plain dev score only.
3. Trial the real agent on 3 dev cases with cfi.eval.run_agent, to prove the harness. This is not a measurement.

## Files
In scope: cfi/eval/baselines.py, cfi/eval/run_agent.py (only if the installed `claude` rejects a flag), tests/test_eval.py,
docs/RESULTS_BASELINE.md (new). Out of scope: everything else, above all cfi/sim, cfi/cases.py, cfi/mcp, cfi/eval/score.py, DESIGN.md.

## Constraints
- NEVER build, open, score or run anything on the test split. It is used once, later, by someone else.
- Do not read data/truth except through cfi/eval/score.py, and never while the agent trial runs.
- Run `uv sync` once; add no dependency. Commit as your git contract says; never commit data/ or runs/.
- Never weaken, skip or delete a test to make it pass.
- The nested `claude` in the trial is the thing under test, not a helper. Start it only through run_agent, for these 3 cases, once. If it is
  not installed, not signed in, or refused by a permission rule, stop that part and report the exact message. Do not look for credentials,
  change settings or work around it.

## Verify (paste the real output, failures included)
    uv run python -m cfi.cases build --split dev --jobs 4
    uv run python -m cfi.eval.baselines --split dev
    uv run python -m cfi.eval.score --split dev --name baseline-rules-dev
    uv run pytest -q -n 4
    claude --version; claude --help | grep -n -E "max-turns|strict-mcp-config|setting-sources|tools"
    uv run python -m cfi.eval.run_agent --split dev --name smoke --limit 3 --jobs 3 --model claude-sonnet-5-6
For the trial, read all 3 transcripts and report: every tool the agent was offered (the init event), whether any text from a CLAUDE.md, a
memory file, this repo or this brief appears in its context, tool calls, turns, tokens, cost, wall time, end reason, and whether any tool
reply was confusing or cut off. Do not report whether the 3 answers were right as a score.

## Return
Files changed; verifier output; the dev table per cause before and after; the leave-one-out result; the trial findings; estimated tokens and
cost for 88 dev plus 66 test cases at that rate; deviations; anything unresolved.
