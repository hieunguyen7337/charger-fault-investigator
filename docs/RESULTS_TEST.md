# Test split result

66 cases the rules were not tuned on (6 per cause), run once. Plan: `docs/TEST_PLAN.md`. Frozen code: `3930b92`.
Per-case answers and each run's `score.json` are in `results/test/`.

## Answer
The agent got 58/66 and the tuned rules 55/66. The exact McNemar test gives p = 0.61, so by the plan this is **no clear difference**.
The data do not show that the agent finds causes better than the fixed rules.

## Accuracy
| run | correct | Wilson 95% |
|---|---|---|
| agent (`claude-sonnet-5-6`) | 58/66 = 87.9% | 77.9 to 93.7 |
| rules, tuned on dev | 55/66 = 83.3% | 72.6 to 90.4 |
| uptime and status only | 6/66 = 9.1% | 4.2 to 18.4 |
| always `no_fault` | 6/66 = 9.1% | 4.2 to 18.4 |

The rules got 88/88 on dev and 83.3% here, so the dev figure was a fit to dev.

## Paired, same 66 cases
| | agent right | agent wrong |
|---|---|---|
| rules right | 49 | 6 |
| rules wrong | 9 | 2 |

Discordant pairs: 15 (agent only 9, rules only 6). Exact two-sided McNemar p = 0.607.

## Per cause (6 cases each)
| cause | rules | agent | agent's wrong answers |
|---|---|---|---|
| cooling_degraded | 6 | 6 | |
| power_module_lost | 5 | 6 | |
| ccs_comms_intermittent | 6 | 6 | |
| contactor_not_closing | 6 | 5 | isolation_monitor_false_trip 1 |
| isolation_monitor_false_trip | 5 | 6 | |
| connector_temp_sensor_drift | 3 | 6 | |
| backend_link_flapping | 4 | 4 | no_fault 2 |
| payment_auth_timeout | 4 | 4 | no_fault 2 |
| vehicle_side_limit | 4 | 4 | no_fault 2 |
| site_power_limit | 6 | 5 | no_fault 1 |
| no_fault | 6 | 6 | |

## Other measures
| measure | rules | agent |
|---|---|---|
| needless truck rolls | 0/18 | 0/18 |
| real faults missed (no technician sent) | 8/48 | 4/48 |
| cited messages in the right station and window | 175/175 = 100% (corrected) | 478/515 = 92.8% |
| answers that cited nothing (`no_fault` cases excluded) | 10 | 0 |

**Correction, 28 December 2026.** The rules' share was first given as 175/244 = 71.7%. The rules often cite one message several times,
and the scorer counted each repeat as a wrong citation. They cited 175 different messages, all in the right station and window. The
agent never repeats an id, so its share stands. The first version made the agent look better than the rules on this measure; it is not.
No answer, accuracy figure or p value changes. The scorer now counts a message once; `results/test/*.score.json` keep the first figures.

The uptime and commonest-label runs miss 48/48 real faults, send 0/18 needlessly and cite nothing.

## Agent use
| measure | 66 test cases |
|---|---|
| tokens: input / output / cache read / cache write | 1,008 / 232,178 / 7,202,402 / 1,441,450 |
| cost at list price | USD 8.71 over 65 cases (mean 0.13, max 0.21); one case has no cost record |
| turns, tool calls (mean) | 23.3, 22.6 (most turns 35, limit 40) |
| seconds per case (mean, max) | 28.6, 50.7 |
| wall time, 3 at a time | about 13 minutes, including a stop of about 2 minutes |
| tool errors (refused arguments) | 7; the agent carried on each time |

The dev check cost USD 5.88 more (two runs of 22).

## Retries and the one interruption
No case ended with status `error`, so `--retry-errors` was never used. No wrong or timed-out answer was rerun.

The shell running the test had a 10 minute limit, set by mistake by the person running it, and was stopped with 60 cases done.
- `d719a0f96e53` had already called `submit_diagnosis`. Its answer was recovered from the temporary folder, checked against the
  transcript and kept. It was not run again. It has no cost or wall time record.
- `e1f01c9d4051` and `ec04454d9817` had submitted nothing. The same command restarted them: **2 restarts**. Their partial
  transcripts are kept locally in `runs/agent-test-interrupted`; those tokens are not in the table above.
- The other 3 cases had not started.

Both restarted cases were answered correctly. Counting both as wrong would give the agent 56/66 against 55/66: the same conclusion.

## The eight wrong agent answers
"Saw" is from the transcript or the case database. "Infer" is a guess about why. Truth labels come from `score.py`.

| case (truth, answer) | saw | infer |
|---|---|---|
| 22371ad076cf (vehicle limit, no_fault) | Its reasoning says Fjord X peaks fell and "the limit is on the vehicle side and is not a station fault", then answers no_fault. | It found the signal and chose the wrong label: the task lists `vehicle_side_limit` without saying what it means. |
| 4b140da37602 (vehicle limit, no_fault) | It noted the Fjord X drop, and that other stations show it too, and concluded it is not specific to this station. | Same label confusion. |
| 237d986d6cb0 (site limit, no_fault) | One shortfall was put down to two connectors sharing; it never grouped power by `neighbours_busy`. | It did not test the site cap. |
| af4bdac3b60f (contactor, isolation monitor) | It described failed starts with voltage ramp and no current, then gave weight to one trip mid-charge. | One event it could not fit to a contactor tipped the answer. |
| bbeeab571e7f (backend link, no_fault) | 12 of this station's messages arrived over 60 s late (other stations: 0 or 1); it never searched for delayed messages. | It followed the "slower than it should" complaint and looked at power only. |
| 66f344fd578a (backend link, no_fault) | It saw late NotifyEvent messages (up to 1754 s) and set them aside; 5 messages here were over 60 s late, 8 at CH-102. The rules also said no_fault. | A weak signal with a similar one at a neighbour. |
| c062e271173d (payment, no_fault) | This station has 10 more Authorize messages than two per session; the others have 0 to 2. It reported one zero-energy attempt. The rules also said no_fault. | Drivers who gave up leave no session, and it counted sessions. |
| f59af7531861 (payment, no_fault) | 22 more Authorize messages than two per session (others 0 to 4). It reported "one failed session in 49". | Same as above, with a much stronger signal that the rules caught. |

No fix was made for any of these: the code was frozen.

## Harness work before the freeze
- The agent now gets an allow-list of environment variables (`ALLOWED_ENV` in `run_agent.py`). `claude` signed in here without any
  variable specific to the parent session.
- Dropping variables was not enough: `claude` still put the account's email address into the agent's context, from its config folder.
  Each case now gets an empty config folder (`--keep-config` turns this off for sign-ins stored there). A probe then found no email.
  An earlier probe had found no name or project instruction file.
- Dev check, 22 cases in id order (3 cooling, 3 sensor drift, 3 isolation, 3 no_fault, 2 each of comms, contactor, vehicle, link,
  1 each of site and payment, 0 module): 19/22, no errors, timeouts or turn limit. 12 tool calls failed because a tool description did
  not name its `group_by` values. That was fixed and the check rerun once: 19/22, no `group_by` errors. The prompt was not changed.
  The same three cases were wrong both times (2 vehicle limit, 1 link, all answered no_fault).

## Limits
- All data is simulated. The fault signatures are assumptions, not field data.
- One simulator, written by the same project as the rules. That may favour the rules or the cases they can read.
- 66 cases, 6 per cause. A difference of a few cases is within noise, and per-cause figures are very thin.
- One model, one run per case. Another run would give somewhat different answers.
- Faults too weak to show are redrawn (`docs/RESULTS_SIM.md`), so the set is easier than faults at random.
