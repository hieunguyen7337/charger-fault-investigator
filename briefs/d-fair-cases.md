# Brief D: remove one giveaway and make every fault visible
Read DESIGN.md first (the contract), above all honesty rules 6 and 7, which are new. The simulator is in cfi/sim and cfi/cases.py.

## Goal
1. Rule 6. `World._pick_vehicle` today sends the affected model to the station in question 30 percent of the time, only for
   vehicle_side_limit, and from before the onset. Give EVERY station in EVERY case a regular model: one drawn from LIMITABLE with its own
   random stream, visiting with probability 0.3. For vehicle_side_limit, the station in question's regular is the affected model.
2. Rule 7. The simulator records what the fault really changed after onset, and a draw below its floor is redrawn deterministically
   (sub-seed 0, 1, 2 ...; give up with an error after 50). Record `effects` and `redraws` in the truth record, never in a database.
   Compare each minute or session with what the same moment would have given without the fault. Do not run a second world.

## Floors at the station in question (fixed now; do not change them)
- cooling_degraded, power_module_lost, connector_temp_sensor_drift, site_power_limit: at least 60 charging minutes with delivered power
  10 percent or more below what it would have been without the fault. site_power_limit also needs 30 such minutes at a neighbour.
- ccs_comms_intermittent, contactor_not_closing: at least 4 sessions failed because of the fault.
- isolation_monitor_false_trip: at least 3 stops caused by it. payment_auth_timeout: at least 4 drivers left because of it.
- backend_link_flapping: at least 5 separate drops that each delayed one message or more.
- vehicle_side_limit: at least 4 charging sessions of the model there after onset, and at least 3 at peers.

## Files
In scope: cfi/sim/world.py, cfi/sim/faults.py, cfi/cases.py, cfi/csms/server.py (docstring only), tests/test_sim*.py, tests/test_cases*.py,
docs/RESULTS_SIM.md. Out of scope: everything else, cfi/mcp, cfi/eval, DESIGN.md, pyproject.toml and uv.lock included.

## Constraints
- You are in a Linux VM: run `uv sync` once (locked dependencies only, add none). Commit as your git contract says.
- Do not change the parameter ranges, onsets or the baselines. Do not run any baseline on the test split.
- The server docstring says every message is checked. In fact each list is checked by its first item, and one test checks a whole case in
  full. Make the docstring say so.
- Case ids stay opaque and unchanged. The same split and seed still give identical rows.
- Never weaken, skip or delete a test to make it pass. If a floor cannot be met, stop and report it.

## New tests
- For every cause, on index 0 of BOTH splits: effects meet the floor. Reuse built worlds; do not build databases for this.
- In no_fault and in one other cause, every station has a regular model whose share is clearly above its catalogue weight.
- `effects`, `redraws` and the regular model names never appear as such in a case database's meta or stations tables.

## Verify (run all; paste the real output, failures included)
    uv run pytest -q -n 4
    uv run python -m cfi.cases build --split dev --jobs 4
    uv run python -m cfi.cases build --split test --jobs 4
    uv run python -m cfi.cases check --split dev
    uv run python -m cfi.cases check --split test
    uv run python -m cfi.eval.baselines --split dev
    uv run python -m cfi.eval.score --split dev --name baseline-rules-dev
Rewrite docs/RESULTS_SIM.md: the dev table before (keep the old numbers) and after, redraws per cause and split, and the smallest and median
effect per cause and split.

## Return
Files changed; verifier output; the before and after dev table; redraws per cause and split; deviations; anything unresolved.
