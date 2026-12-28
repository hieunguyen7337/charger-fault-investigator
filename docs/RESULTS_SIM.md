# Simulator results (dev split only)

Built: 88 dev cases, 66 test cases, deterministic, leak grep clean. Station-in-question uptime: dev min 99.85%, test min 99.89%.
Case size at most 23.0 MB (dev), 19.7 MB (test); build time at most 5.3 s per case.

Baselines were run unchanged, on dev only; nothing was tuned and no test-split score was looked at.

| cause | rules correct (n=8) | rules answers | uptime-only correct | majority(no_fault) correct |
|---|---|---|---|---|
| cooling_degraded | 5 | cooling 5, no_fault 1, site_power 2 | 0 | 0 |
| power_module_lost | 3 | no_fault 5 | 0 | 0 |
| ccs_comms_intermittent | 8 | | 0 | 0 |
| contactor_not_closing | 8 | | 0 | 0 |
| isolation_monitor_false_trip | 8 | | 0 | 0 |
| connector_temp_sensor_drift | 8 | | 0 | 0 |
| backend_link_flapping | 7 | no_fault 1 | 0 | 0 |
| payment_auth_timeout | 8 | | 0 | 0 |
| vehicle_side_limit | 5 | no_fault 3 | 0 | 0 |
| site_power_limit | 4 | no_fault 4 | 0 | 0 |
| no_fault | 8 | | 8 | 8 |
| total | 72/88 = 81.8% (Wilson 72.5-88.5) | | 8/88 = 9.1% | 8/88 = 9.1% |

Rules baseline: needless truck rolls 0/24, real faults missed 9/64, evidence in station and window 205/328 = 62.5%.
Uptime-only misses every real fault (64/64).

Commands: `python -m cfi.eval.baselines --split dev`, then `python -m cfi.eval.score --split dev --name baseline-<which>-dev`.
