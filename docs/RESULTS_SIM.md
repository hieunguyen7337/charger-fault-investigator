# Simulator results

Built: 88 dev cases and 66 test cases, deterministic, leak grep clean. Uptime of the station in question: dev min 99.83%, test min 99.89%.
Case size at most 24.6 MB (dev) and 19.6 MB (test), against a limit of 25 MB.

Baselines were run unchanged, on dev only. Nothing was tuned, and no baseline was run on the test split.

## What changed between "before" and "after"
- Rule 6: every station in every case has a regular vehicle model (30 percent of visits). Before, only the station in question of a
  `vehicle_side_limit` case had one, which gave the cause away.
- Rule 7: a draw whose fault changes too little is redrawn. The floors are in `cfi/sim/faults.py`.

This makes the set fairer and somewhat easier than faults at random, because faults too weak to matter are left out.

## Rules baseline on dev, before and after (n=8 per cause)
| cause | correct before | answers before | correct after | answers after |
|---|---|---|---|---|
| cooling_degraded | 5 | cooling 5, no_fault 1, site_power 2 | 6 | cooling 6, no_fault 2 |
| power_module_lost | 3 | module 3, no_fault 5 | 2 | module 2, no_fault 6 |
| ccs_comms_intermittent | 8 | | 8 | |
| contactor_not_closing | 8 | | 8 | |
| isolation_monitor_false_trip | 8 | | 8 | |
| connector_temp_sensor_drift | 8 | | 8 | |
| backend_link_flapping | 7 | link 7, no_fault 1 | 7 | link 7, no_fault 1 |
| payment_auth_timeout | 8 | | 8 | |
| vehicle_side_limit | 5 | vehicle 5, no_fault 3 | 6 | vehicle 6, no_fault 2 |
| site_power_limit | 4 | site_power 4, no_fault 4 | 4 | site_power 4, no_fault 4 |
| no_fault | 8 | | 7 | no_fault 7, connector_temp_sensor_drift 1 |
| total | 72/88 = 81.8% (Wilson 72.5-88.5) | | 72/88 = 81.8% (Wilson 72.5-88.5) | |

| rules baseline, dev | before | after |
|---|---|---|
| needless truck rolls | 0/24 | 1/24 |
| real faults missed | 9/64 | 9/64 |
| evidence in station and window | 205/328 = 62.5% | 210/325 = 64.6% |

The uptime-only and the always-`no_fault` baselines score 8/88 = 9.1% before and after, and miss every real fault (64/64).

Only one dev case was redrawn, so on dev nearly all of the difference comes from the regular models. With 8 cases per cause, a
change of one case is within noise. The rules miss 6 of 8 `power_module_lost` cases although each has at least 171 short minutes, so
those misses are not explained by faults that are too weak.

## Redraws
Sub-seed 0 is the case's own seed. "Cases" counts those that needed at least one redraw.

| cause | dev redraws | dev cases | test redraws | test cases | most for one test case |
|---|---|---|---|---|---|
| cooling_degraded | 0 | 0/8 | 20 | 4/6 | 14 |
| power_module_lost | 0 | 0/8 | 2 | 2/6 | 1 |
| ccs_comms_intermittent | 0 | 0/8 | 3 | 2/6 | 2 |
| contactor_not_closing | 0 | 0/8 | 1 | 1/6 | 1 |
| isolation_monitor_false_trip | 1 | 1/8 | 3 | 1/6 | 3 |
| connector_temp_sensor_drift | 0 | 0/8 | 20 | 4/6 | 8 |
| backend_link_flapping | 0 | 0/8 | 0 | 0/6 | 0 |
| payment_auth_timeout | 0 | 0/8 | 3 | 2/6 | 2 |
| vehicle_side_limit | 0 | 0/8 | 0 | 0/6 | 0 |
| site_power_limit | 0 | 0/8 | 3 | 3/6 | 1 |
| no_fault (no floor) | 0 | 0/8 | 0 | 0/6 | 0 |
| total | 1 | 1/88 | 55 | 19/66 | 14 |

The redraws matter mostly on test: at the test severities, most draws of `cooling_degraded` and `connector_temp_sensor_drift` fall
below the floor. The test cases of these two causes are therefore a selected, stronger part of their range.

## Effects after onset
Counted by the simulator against what the same moment would have given without the fault.

| cause | effect | floor | dev min | dev median | test min | test median |
|---|---|---|---|---|---|---|
| cooling_degraded | short minutes | 60 | 90 | 330.5 | 61 | 73.5 |
| power_module_lost | short minutes | 60 | 171 | 409.5 | 82 | 101 |
| connector_temp_sensor_drift | short minutes | 60 | 104 | 204.5 | 70 | 87 |
| site_power_limit | short minutes | 60 | 82 | 190 | 98 | 117 |
| site_power_limit | short minutes at the worst hit neighbour | 30 | 93 | 217 | 86 | 137.5 |
| ccs_comms_intermittent | failed sessions | 4 | 7 | 12 | 4 | 6 |
| contactor_not_closing | failed sessions | 4 | 7 | 8 | 4 | 6.5 |
| isolation_monitor_false_trip | false stops | 3 | 4 | 8 | 3 | 3.5 |
| payment_auth_timeout | drivers who left | 4 | 14 | 24 | 5 | 8.5 |
| backend_link_flapping | drops that delayed a message | 5 | 8 | 23.5 | 5 | 7.5 |
| vehicle_side_limit | sessions of the model there | 4 | 10 | 18.5 | 8 | 12.5 |
| vehicle_side_limit | sessions of the model at peers, together | 3 | 23 | 50 | 18 | 23.5 |

How they are counted:
- A short minute is one minute of one charging session at 90 percent or less of its fault-free power. Two cars charging at once count
  as two. The fault-free power uses the same sessions and state of charge, with module and connector temperatures tracked as they
  would have been without the fault.
- Failures, stops and departures that would have happened anyway are not counted.
- Drops that overlap count as one. A message that an ordinary drop would also have delayed does not count.

Commands: `python -m cfi.cases build --split <split> --jobs 4` (counts are in `data/truth/<split>.jsonl`),
`python -m cfi.eval.baselines --split dev`, then `python -m cfi.eval.score --split dev --name baseline-<which>-dev`.

Correction, 28 December 2026: the evidence shares above count a message cited several times as several citations, only one of
which could be right. They are too low. See `docs/RESULTS_TEST.md`.
