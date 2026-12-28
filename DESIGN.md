# Charger fault investigator: design

## Why
Uptime figures count a charger as fine when it reports "Available", even if drivers get half power or their
sessions fail in the first minute. This project asks: can an AI agent, given only the messages a charger already
sends over OCPP 2.0.1, find the cause of a fault that uptime misses, and how often is it right?

Everything is simulated. The fault signatures are our assumptions about how such faults look, not field data.

## Shape
    cfi/sim/      charging stations: OCPP 2.0.1 clients over a real local websocket, simulated clock
    cfi/csms/     central system: accepts the messages, appends each one to SQLite, derives tables from them
    cfi/cases.py  builds a case: a small fleet, a week of simulated sessions, one station in question
    cfi/mcp/      read-only MCP server over one case database
    cfi/eval/     baselines, agent runner, scoring, report
    data/cases/<split>/<case_id>.db      what the agent may read
    data/truth/<split>.jsonl             the injected cause; only cfi/eval/score.py and cfi/cases.py open it

## Case
- 6 stations on 2 sites, 2 connectors each, 7 simulated days, 6 to 14 sessions per station per day.
- Vehicles come from a small invented catalogue with different battery size, voltage and charge curve.
- One station is "in question". It has one cause from the list below, or none.
- Everything is reproducible from (split, seed). Case ids are opaque (hash), so they reveal nothing.
- Splits: `dev` (tune anything on it) and `test` (run once at the end). `test` uses different seeds AND shifted
  severity and onset ranges, so a rule tuned to dev thresholds is really tested.
- 8 dev and 6 test cases per cause.

## Causes (the label the agent must return)
| label | what is physically wrong | how it shows |
|---|---|---|
| cooling_degraded | coolant flow falls slowly | power module temperature climbs, power derates late in long sessions, worse on hot afternoons |
| power_module_lost | one of N modules offline | power capped at (N-1)/N from the start of every session, whatever the temperature |
| ccs_comms_intermittent | noisy pilot/PLC line on ONE connector | sessions on that connector end before energy flows; the other connector is fine |
| contactor_not_closing | contactor fails some closes | handshake completes, voltage ramps, current stays at zero, then stop |
| isolation_monitor_false_trip | isolation monitor too sensitive in humid hours | mid-session stops at night and early morning, across vehicles, normal power until then |
| connector_temp_sensor_drift | sensor reads high | derating follows connector temperature although module temperature and current do not explain it |
| backend_link_flapping | network link drops | message gaps, late queued events with offline=true, energy delivered is normal |
| payment_auth_timeout | authorisation is slow | driver leaves before the transaction starts; no electrical sign |
| vehicle_side_limit | one vehicle model asks for low power | low power only with that model, and the same at other stations |
| site_power_limit | the site shares a power cap | low power only when neighbours on the same site are busy; peers are hit too |
| no_fault | nothing | ordinary noise: a few driver stops, slow charging above 80 percent |
Three of these (`vehicle_side_limit`, `site_power_limit`, `no_fault`) mean: do not send a technician to this station.

## Rules that keep the test honest
1. No message, event text, table, column, file name or tool description may contain a cause label or an obvious
   synonym. A test greps every case database for them.
2. Status stays `Available`/`Occupied` for all causes except short, realistic `Faulted` spells, so every station in
   question keeps at least 97 percent uptime. A test checks that.
3. Peers carry ordinary noise too: driver stops, slow old cars, rare one-off failures.
4. The MCP server opens the database read-only, and never opens anything under data/truth.
5. Every derived row keeps the id of the message it came from, so a diagnosis can cite evidence.

6. Every station in every case has a regular vehicle model that visits it more often, so an unusual vehicle mix never points to a cause.
7. Every injected fault has a visible effect after its onset (floors in `cfi/sim/faults.py`). A draw below its floor is redrawn from the
   next sub-seed, and the redraws are counted in the results. The floor uses the simulator's own record of what the fault changed. It never
   uses a baseline or agent score. This makes the set fairer and somewhat easier than faults at random, and the report says so.

## SQLite contract (one file per case; timestamps are simulated UTC, ISO 8601 with Z)
    meta(key TEXT PRIMARY KEY, value TEXT)          -- case_id, station_in_question, window_start, window_end, complaint
    stations(station_id TEXT PRIMARY KEY, site_id TEXT, model TEXT, firmware TEXT, rated_kw REAL, module_count INT, connectors INT)
    messages(id INTEGER PRIMARY KEY, station_id TEXT, ts TEXT, received_ts TEXT, direction TEXT, action TEXT, payload TEXT)
    status(message_id INT, station_id TEXT, connector_id INT, ts TEXT, status TEXT)
    sessions(session_id TEXT PRIMARY KEY, station_id TEXT, connector_id INT, vehicle_model TEXT, start_ts TEXT, end_ts TEXT,
             stop_reason TEXT, energy_kwh REAL, peak_kw REAL, soc_start REAL, soc_end REAL, first_message_id INT, last_message_id INT)
    telemetry(message_id INT, station_id TEXT, connector_id INT, session_id TEXT, ts TEXT, measure TEXT, value REAL, unit TEXT)
    events(message_id INT, station_id TEXT, ts TEXT, component TEXT, variable TEXT, value TEXT, severity INT)
- `measure` is one of: power_kw, power_requested_kw, voltage_v, current_a, soc_pct, module_temp_c, connector_temp_c, ambient_temp_c, humidity_pct.
- `messages` is append only. The other tables are derived from `messages` alone; `python -m cfi.csms.rebuild <db>` rebuilds
  them and must give identical rows (a test checks that).
- `sessions` holds failed attempts too (energy 0). Attempts with no transaction (authorisation given up) appear as
  Authorize messages and status changes only.

## MCP tools (read-only except the last)
fleet_overview, uptime_report, list_sessions, session_detail, telemetry_summary, compare_with_peers, list_events,
search_messages, submit_diagnosis(cause, confidence 0..1, evidence_message_ids[], reasoning).
Answers are short and paged: no tool returns more than about 4 KB. `submit_diagnosis` rejects unknown causes and message ids
that do not exist, accepts one submission per run, and never says whether the answer is right.
`insufficient_evidence` is an allowed cause; it scores as not correct but is counted apart from a wrong answer.

## Scoring
- Accuracy per split with a Wilson 95 percent interval, a confusion table, accuracy per cause.
- "Truck rolls": how often a technician would be sent for nothing, and how often a real fault would be missed.
- Evidence check: share of cited messages that belong to the station in question or a peer used in a comparison and fall
  in the window where the cause was active.
- Baselines: (a) uptime and status only; (b) hand-written rules, tuned on dev only; (c) always the commonest label.
- The agent has to beat (b) to be worth its cost. If it does not, the report says so.
