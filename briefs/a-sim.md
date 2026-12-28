# Brief A: simulator, central system and case builder
Read DESIGN.md first: it is the contract. This unit creates every database the other unit reads.

## Goal
`python -m cfi.cases build --split dev --jobs 4` builds the 88 dev cases (8 per cause) and `--split test` the 66 test cases,
each a SQLite file that follows DESIGN.md, made from real OCPP 2.0.1 messages sent over a local websocket.

## Files
In scope: cfi/sim/**, cfi/csms/**, cfi/cases.py, cfi/labels.py (the cause list, one place), tests/test_sim*.py, tests/test_csms*.py, tests/test_cases*.py.
Out of scope: cfi/mcp/**, cfi/eval/** (another worker is writing them now), DESIGN.md, pyproject.toml. Do not install packages. Do not commit.

## Constraints
- Use the `ocpp` package (ocpp.v201) for messages and its schema validation, `websockets` for transport on 127.0.0.1 with an
  OS-chosen port. Messages carry simulated timestamps and are sent as fast as the socket allows. Use BootNotification, Heartbeat,
  StatusNotification, Authorize, TransactionEvent (Started/Updated/Ended with meterValue), NotifyEvent for component variables
  (temperatures, module state, humidity) that a real station could plausibly report. Put non-standard readings in NotifyEvent, not in invented fields.
  A small number of standard fields may use customData only if there is no standard home; list each such use in your report.
- Model the physics simply but make each signature EMERGE from state (a thermal model, a charge curve, a module count, a site power
  allocator), not from writing the symptom straight into the output. Charge curves taper above 80 percent state of charge.
- Do not make cases trivially easy: vary severity and onset, keep noise on peers, and let causes overlap in appearance (for example
  cooling_degraded against connector_temp_sensor_drift against site_power_limit). `test` shifts severity and onset ranges from `dev`.
- Never let a label or an obvious synonym reach a database (DESIGN rule 1). A real power module event such as "PowerModule 3 Problem"
  must not appear: that would give the answer away. The complaint text in `meta` is in a driver's or site host's words and is the
  same small set of phrases for several causes, `no_fault` included.
- Deterministic: the same split and seed give identical rows. One case builds in 10 seconds or less; no real sleeps.
- `cfi/cases.py` also writes data/truth/<split>.jsonl with json.dumps: case_id, station, cause, active window(s), parameters.
- Sampling: about one telemetry reading per simulated minute in a session, so a case database stays under about 25 MB.
- Plain, small modules with type hints. Comments only where the reason is not obvious.

## Verify (run all, and paste the real output)
    uv run --no-sync pytest -q -n 4 tests/test_sim*.py tests/test_csms*.py tests/test_cases*.py
    uv run --no-sync python -m cfi.cases build --split dev --per-cause 1 --jobs 4
    uv run --no-sync python -m cfi.cases check --split dev
`check` prints, per case: messages, sessions, uptime of the station in question (must be 97 percent or more), database size, leak grep result.
Tests must cover: schema matches DESIGN, rebuild gives identical rows, determinism, no leaks, uptime floor, and one signature test per cause
that compares the station in question with its peers.

## Return
Files changed; verifier commands with real output; the signature you chose per cause in one line each with the parameter ranges for dev and test;
every deviation from DESIGN.md; anything unresolved.
