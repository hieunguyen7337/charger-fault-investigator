# Brief F: close the environment leak, freeze, then score the test split once

## Goal
A trustworthy answer to one question: on cases nobody tuned on, does the agent find the cause of a charger fault better
than fixed rules? Any answer is fine. A poor agent result is reported exactly as it is.

## Read first
`cfi/eval/run_agent.py`, `cfi/eval/score.py`, `docs/RESULTS_BASELINE.md`.

## Steps, in this order
1. Reproduce the starting point: build dev, run the baselines, score `baseline-rules-dev` (expected 88/88), run the full
   pytest suite. If it does not reproduce, stop and report.
2. `agent_env()` in `run_agent.py`: pass an allow-list instead of a copy of the parent environment. Keep what the
   operating system, Python, proxy and certificate settings and `claude` sign-in need; drop the rest, including the
   user's email, the effort setting, partial-message streaming, messaging tokens and anything that marks a parent
   session. Never print, log or commit the value of any environment variable; names only. If sign-in needs a variable,
   allow it by name and list the name in the report. If the agent cannot sign in without the leaked settings, stop
   and report. Do not work around a refusal. Add tests with fake values: an unlisted variable is dropped, a listed one kept.
3. Dev check, 22 cases: `--split dev --name agent-dev22 --limit 22 --jobs 3 --model claude-sonnet-5-6`. It looks for harness
   faults only (errors, timeouts, turn limit reached, a tool reply that misleads). `--limit` takes the first ids in
   order, so report how many of each cause came up. You may fix a harness or tool fault and rerun once.
   Do not improve the prompt to raise the score, and do not put fault signatures or thresholds in the prompt or tools.
4. Freeze. Before building test, commit `docs/TEST_PLAN.md` (at most 40 lines): model, exact command, settings,
   `git rev-parse HEAD` of the frozen code, the primary measure (accuracy, rules against agent, on the same 66 cases, with an
   exact McNemar test on the discordant pairs) and the secondary ones score.py already prints. Name what would count as
   no clear difference. Nothing under `cfi/` changes after this commit.
5. Build test. Run all three baselines and the agent on it, once: `--split test --name agent-test --jobs 3
   --model claude-sonnet-5-6`. `--retry-errors` may be used only for status `error` (the process or service failed), never for a wrong,
   missing or timed-out diagnosis. Count and report each retry. Score each run.
6. `docs/RESULTS_TEST.md`: accuracy with Wilson intervals for each run, the paired table and exact p-value, per-cause
   table, needless truck rolls, real faults missed, evidence share, tokens, cost, wall time, retries. Then read the
   transcripts of up to eight wrong agent answers and say in a line each what went wrong, separating what you saw
   from what you infer. State the limits: simulated data, one simulator written by the same project as the rules, 66
   cases, one model, one run each.
7. `README.md` (at most 90 lines, plain words, Australian spelling, no em or en dashes): what it is, a diagram in text of simulator ->
   OCPP 1.6J messages -> store -> MCP server -> agent -> scoring, how to run it, the test result in one table with its limits,
   what it does not do. No claim that is not in the docs. No employer named. Check the OCPP version in the code first.

## Spending
Agent runs: 22 + 66 cases, about USD 13 at list price. If the dev check averages more than USD 0.30 a case, stop after step 3
and report. If a usage limit is reached, stop and report; do not switch model.

## Scope
In: `cfi/eval/run_agent.py`, `tests/`, `docs/`, `README.md`; `cfi/mcp/` only for a real fault found in step 3.
Out: `cfi/sim/`, `cfi/cases.py`, `cfi/labels.py`, `cfi/eval/baselines.py`, `cfi/eval/score.py`. `data/` and `runs/` stay
uncommitted. Only score.py reads `data/truth`, until step 6 is written. No new dependencies. No pull request.

## Verify
    uv run pytest -q -n 4
    uv run python -m cfi.eval.score --split test --name baseline-rules-test
    uv run python -m cfi.eval.score --split test --name agent-test
    git log --oneline -8
(The baseline run may write a different folder name; use the real one.) `git diff <frozen> HEAD -- cfi` must be empty.

## Return
At most 90 lines: files changed; real output of each verify command; the freeze commit; names of variables allowed; dev-check
counts; the test table; the paired test; retries; tokens and cost; deviations; what is unresolved.
