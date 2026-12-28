# Brief C: finish the simulator half, then prove both halves join
Read DESIGN.md (the contract) and briefs/a-sim.md (the full constraints, all still in force except the two lines replaced below).
A previous worker was stopped part way. Its unreviewed work is committed: cfi/sim, cfi/csms, cfi/cases.py, cfi/labels.py and three test files.
Treat it as a draft: read it against DESIGN.md, keep what is right, fix or rewrite what is not.

## Goal
1. Everything in a-sim.md's Goal and Verify works: 88 dev cases and 66 test cases build, deterministic, no leaks, uptime 97 percent or more.
2. The databases work with the reviewed half: cfi/mcp and cfi/eval run on them unchanged. If they disagree with DESIGN.md, report it, do not edit them.

## Files
In scope: cfi/sim/**, cfi/csms/**, cfi/cases.py, cfi/labels.py, tests/test_sim*.py, tests/test_csms*.py, tests/test_cases*.py, docs/RESULTS_SIM.md.
Out of scope: cfi/mcp/**, cfi/eval/**, DESIGN.md, pyproject.toml, uv.lock.

## Constraints that replace a-sim.md's
- You are in a Linux VM: run `uv sync` once at the start (locked dependencies only, add none). Commit as your git contract says.
- Do not tune the simulator to help or hurt any baseline, and do not tune the baselines. Never adjust anything after looking at test-split scores.
- Never weaken, skip or delete a test to make it pass. A signature that does not emerge is reported, not faked.

## Verify (run all; paste the real output, failures included)
    uv run pytest -q -n 4
    uv run python -m cfi.cases build --split dev --jobs 4
    uv run python -m cfi.cases build --split test --jobs 4
    uv run python -m cfi.cases check --split dev
    uv run python -m cfi.cases check --split test
Then run the existing baselines on the dev split only, using the commands in cfi/eval, and put the per-cause table in docs/RESULTS_SIM.md.
data/ is ignored by git and stays in the VM.

## Return
Files changed; verifier output; the signature per cause in one line with its dev and test parameter ranges; dev baseline scores as they are;
what you changed in the draft and why; every deviation from DESIGN.md; anything unresolved.
