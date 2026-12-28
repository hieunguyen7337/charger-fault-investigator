# Charger fault investigator

Uptime figures count an EV charger as fine when it reports "Available", even if drivers get half power or their sessions fail early.
This project asks: can an AI agent, reading only the messages a charger sends over OCPP 2.0.1, find the cause, and how often is it right?

Everything is simulated. The fault signatures are our assumptions about how such faults look, not field data.

## How it fits together
    cfi/sim     simulated charging stations, a week of sessions, one injected fault (or none)
        |
        |  OCPP 2.0.1 messages over a local websocket
        v
    cfi/csms    central system: stores every message in SQLite, one file per case
        |
        v
    cfi/mcp     read-only MCP server over one case (summaries, comparisons, message search)
        |
        v
    agent       `claude` with only that server's tools; it submits one diagnosis
        |
        v
    cfi/eval    scoring against the truth, which the agent never sees; baselines for comparison

Each case has 6 stations on 2 sites. The answer is one of ten causes or `no_fault`; the agent may also say it cannot tell.
See `DESIGN.md` for the causes and the rules that keep cause names out of the data.

## How to run it
Needs Python 3.12 or later, `uv`, and for the agent a signed-in `claude` command. Agent runs cost money (about USD 0.13 a case here).

    uv run pytest -q -n 4
    uv run python -m cfi.cases build --split dev --jobs 4
    uv run python -m cfi.eval.baselines --split dev
    uv run python -m cfi.eval.score --split dev --name baseline-rules-dev
    uv run python -m cfi.eval.run_agent --split dev --name my-run --limit 3 --model claude-sonnet-5-6
    uv run python -m cfi.eval.score --split dev --name my-run

Use `--split test` for the held-out split. If `claude` says it is not logged in, add `--keep-config`; your account email address may
then be visible to the agent.

## Test result
66 cases the rules were not tuned on, 6 per cause, run once.

| | agent (`claude-sonnet-5-6`) | rules tuned on dev | uptime only |
|---|---|---|---|
| correct | 58/66 = 87.9% | 55/66 = 83.3% | 6/66 = 9.1% |
| Wilson 95% interval | 77.9 to 93.7 | 72.6 to 90.4 | 4.2 to 18.4 |
| real faults missed | 4/48 | 8/48 | 48/48 |
| needless truck rolls | 0/18 | 0/18 | 0/18 |
| cited messages in the right station and time | 92.8% | 100% (corrected, see details) | cites none |

**There is no clear difference between the agent and the rules** (exact McNemar test on the same cases, p = 0.61: the agent alone
was right on 9, the rules alone on 6).

Limits of this result:
- Simulated data, from one simulator written by the same project as the rules.
- 66 cases, one model, one run each. Per-cause figures rest on 6 cases.
- Faults too weak to show were redrawn, so the set is easier than faults at random.
- Two cases were restarted after the test run was stopped part way; the conclusion does not change if they count as wrong.

Details, the eight wrong answers and costs: `docs/RESULTS_TEST.md`. Rules on dev: `docs/RESULTS_BASELINE.md`. Simulator: `docs/RESULTS_SIM.md`.

## Live charger (virtual so far)
`cfi/live` lets the AI read one connected charger over OCPP 2.0.1: status, variables and log. It can propose a restart or taking the charger
out of service, but nothing is sent until a person says yes. Only a virtual charger has been connected. See `docs/LIVE.md`.

## How it was built and checked
AI coding agents (Claude Code) wrote the code from the written briefs in `briefs/`, one piece at a time. Each piece was reviewed against its
brief before the next one started. The checks found real problems:

- **The data gave an answer away.** Only cases with a vehicle fault had one car model visiting the station often. Now every station has a regular.
- **Private details reached the agent.** It could see the account email address of whoever ran it. It now gets a short list of allowed settings
  and an empty config folder, with tests for both.
- **A tool description was incomplete.** It did not name its grouping options, so 12 tool calls were refused in a trial. Naming them fixed it.
- **A perfect score that was not real.** The rules got 88/88 on the cases they were tuned on, and 55/66 on new ones.

The model, settings and statistical test were written down, and the code frozen, before the test cases were built (`docs/TEST_PLAN.md`).

## What it does not do
- It does not read real chargers or a real central system.
- The tools used in the tests are read-only apart from submitting a diagnosis. Only `cfi/live` can change a charger, one approved action at a time.
- It does not handle more than one fault at a station.
- It does not show how either method would do on field data.
