# Rules baseline tuned on dev, and a three-case agent trial

Only the dev split was built, tuned on or run. The test split was not touched.

## Result
The tuned rules get 88/88 on dev (Wilson 95%: 95.8 to 100). Read this as a fit to dev, not as expected accuracy:

- Leave-one-index-out gives 86/88. It refits the thresholds only. The rules themselves were redesigned while looking at all 88 cases.
- Some starting values of the new settings, and the settings outside the tuner's grid, were also picked by hand with all 88 in view.
  So 86/88 is optimistic. (Restarting the search from the old values of `site_busy` and `module_min_sessions` also gives 86/88.)
- On dev the agent can at best tie the rules. Only the test split can separate them.

## Dev, per cause
| cause | before | after | leave-one-index-out |
|---|---|---|---|
| cooling_degraded | 6/8 | 8/8 | 8/8 |
| power_module_lost | 2/8 | 8/8 | 8/8 |
| ccs_comms_intermittent | 8/8 | 8/8 | 8/8 |
| contactor_not_closing | 8/8 | 8/8 | 8/8 |
| isolation_monitor_false_trip | 8/8 | 8/8 | 8/8 |
| connector_temp_sensor_drift | 8/8 | 8/8 | 8/8 |
| backend_link_flapping | 7/8 | 8/8 | 7/8 (one read as no_fault) |
| payment_auth_timeout | 8/8 | 8/8 | 8/8 |
| vehicle_side_limit | 6/8 | 8/8 | 8/8 |
| site_power_limit | 4/8 | 8/8 | 8/8 |
| no_fault | 7/8 | 8/8 | 7/8 (one read as connector_temp_sensor_drift) |
| total | 72/88 | 88/88 | 86/88 |

| dev | before | after |
|---|---|---|
| needless truck rolls | 1/24 | 0/24 |
| real faults missed | 9/64 | 0/64 |
| evidence in station and window | 210/325 = 64.6% | 283/400 = 70.8% |

## What changed
| rule | change | physical reason |
|---|---|---|
| power_module_lost | looks for a trailing run of high-demand sessions that never pass (N-1)/N of rated power, not a share of the whole week | a dead module stays dead |
| site_power_limit | compares "no neighbour charging" with "any neighbour charging" (was: both neighbours) | a shared connection is split as soon as others draw |
| vehicle_side_limit | also fires when a model asks far less than in its own best sessions, here and elsewhere | the car sets what it asks for, and takes that with it |
| cooling_degraded | module temperature far above peers, with a shortfall; the "late in the session" test is gone | less coolant flow runs the modules hot |
| all | cite the latest five signs, not the first five | a fault that started is still there at the end |

Three thresholds were changed by the code search: `link_share` 0.02 to 0.0075, `site_station_rise` 0.25 to 0.125, and
`drift_temp_excess_c` 6 to 15.

The search (`python -m cfi.eval.baselines --split dev --tune`, after scoring `baseline-rules-dev`) is a coordinate search over `GRID`.
A value stays unless another scores strictly higher; then it takes the middle of the best run of grid values. Labels come from
`score.py`'s report, and the case index from `case_id_for`.

## Risks on the test split
- Test severities are milder and onsets differ. The shares taken over the whole week (vehicle, drift, cooling shortfall) shrink with a
  later onset, and the module rule needs at least 8 high-demand sessions after onset.
- The vehicle rule relies on cars of one model asking for nearly the same power. Real fleets are noisier.
- `_loaded_temp` counts a station reading twice when both connectors are busy. This was already so and was left as is.

## Agent trial (harness check, not a measurement)
`claude` 2.1.358, `--model claude-sonnet-5-6`, 3 dev cases, 3 jobs, run once. All three ended with `success`, one submitted diagnosis,
empty stderr and no permission denials. `--max-turns` is accepted although `claude --help` does not list it.

| case | tool calls | turns | input | output | cache read | cache write | cost USD | wall s |
|---|---|---|---|---|---|---|---|---|
| 021fc17bb5aa | 27 | 28 | 16 | 3718 | 119601 | 31830 | 0.176 | 29.7 |
| 09c34c035ffa | 13 | 14 | 12 | 2041 | 53914 | 17777 | 0.097 | 17.8 |
| 117ed7a210d7 | 26 | 27 | 18 | 4333 | 129386 | 30879 | 0.180 | 37.3 |

**Offered tools** (init event): the nine `mcp__cfi__*` tools and no others. One MCP server (`cfi`), no skills, no slash commands. The
event also names agent types and built-in plugins (one is `cc-plugin-agents-md`), but no tool that could start an agent.

**Context:** no CLAUDE.md, memory, repo or brief text appears anywhere in the three transcripts, and no user message other than tool
results. The stream does not include the system prompt, so this cannot prove the prompt is clean. The first request was 5756 tokens in
all three runs. The tool schemas (about 5.7k characters) and the task (730 characters) explain only part of it.

**Tool replies:** at most 3.7 kB. Long lists were paged with a clear "N more not shown, use offset=" line, so `limit=60` returns fewer
rows. One error, an agent passing `group_by: "hour"`, got a clear message and was corrected on the next call. Two points can confuse:
`fleet_overview` lists attempts with no vehicle as model `None`, and `search_messages` shortens payloads, so the agent made many
one-message calls to read them.

**Found in the harness, not fixed** (`run_agent.py` was only to change if a flag was rejected): the nested `claude` inherits the calling
session's environment. From inside a cloud session that includes many `CLAUDE_CODE_*` variables, among them the user's email, a session
token file path, an effort setting and partial-message streaming (hence the `stream_event` lines in the transcripts). Run the real
evaluation from a clean shell, or have `agent_env` pass an allow-list.

## Estimate for the full evaluation
At the average of the three runs (0.151 USD, about 131k tokens, of which 101k are cache reads, 27k cache writes and 3.4k output):

| split | cases | tokens | cost USD |
|---|---|---|---|
| dev | 88 | 11.5M | 13 |
| test | 66 | 8.7M | 10 |
| both | 154 | 20M | 23 |

At 3 jobs, about 25 minutes. Three cases are a thin base, so treat this as an order of size.

Correction, 28 December 2026: the evidence shares above count a message cited several times as several citations, only one of
which could be right. They are too low. See `docs/RESULTS_TEST.md`.
