# Test plan (written before the test split was built)

Frozen code: `git rev-parse HEAD` = `3930b92329ad37b372615f929e107d62aab42f4d`.
Nothing under `cfi/` changes after this commit.

## Run once
    uv run python -m cfi.cases build --split test --jobs 4
    uv run python -m cfi.eval.baselines --split test
    uv run python -m cfi.eval.run_agent --split test --name agent-test --jobs 3 --model claude-sonnet-5-6
    uv run python -m cfi.eval.score --split test --name <baseline-uptime-test|baseline-rules-test|baseline-majority-test|agent-test>

## Settings
- Model `claude-sonnet-5-6`, `claude` 2.1.358, no effort setting (the model's default), one run per case.
- Time limit 900 s and 40 turns per case (the runner's defaults), 3 cases at a time.
- Agent environment: the allow-list in `run_agent.py`, and an empty config folder per case.
- Retries: `--retry-errors` only for status `error` (process or service failed), at most twice, each one counted.
  A wrong, missing or timed-out diagnosis is never rerun. A usage limit stops the work and is reported.

## Primary measure
Accuracy of the tuned rules against the agent on the same 66 cases. A missing answer counts as wrong.
Exact McNemar test, two-sided, on the discordant pairs (binomial with p = 0.5).
**No clear difference:** p >= 0.05. That covers any result with fewer than 6 discordant pairs.
A higher point estimate with p >= 0.05 is reported as no clear difference, not as a win.

## Secondary (as `score.py` prints them)
Wilson 95% intervals, per-cause accuracy and confusion, needless truck rolls, real faults missed, evidence share,
answers that cited nothing. Also the uptime-only and commonest-label baselines, tokens, cost and wall time.

## Dev check behind the freeze (22 cases, not a measurement)
Run twice; the one fix between was naming the `group_by` values in a tool description. Both runs: 19/22.
