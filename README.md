# Charger fault investigator

Uptime figures count an EV charger as fine when it reports "Available", even if drivers get half power or their sessions fail early.
This project asks: can an AI agent, reading only the messages a charger sends over OCPP 2.0.1, find the cause, and how often is it right?

A two-page overview is in `docs/PROJECT_SUMMARY.md`. There are two tests, kept apart:
- **Simulated faults.** Ten causes, where the answer is known exactly. The fault signatures are our assumptions about how such faults look.
- **Recorded sessions from real chargers.** Public data from Korea, China and Switzerland. The question is simpler: was this charger failing that week?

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

## Test on simulated faults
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

## Test on recorded sessions from real chargers
Each case is one charger's week next to five others, with the operator's stop reasons hidden. 120 cases from Jeju and Jiaxing, plan written first.

| method | correct | Wilson 95% interval |
|---|---|---|
| Opus, asked once, with three facts about earlier weeks | 106/120 = 88.3% | 81 to 93 |
| trained model (gradient boosting with history) | 105/120 = 87.5% | 80 to 92 |
| Sonnet, asked once, with the same facts | 103/120 = 85.8% | 78 to 91 |
| one fixed rule | 99/120 = 82.5% | 75 to 88 |
| agent with tools (Sonnet), without the facts | 93/120 = 77.5% | 69 to 84 |
| Sonnet, asked once, without the facts | 86/120 = 71.7% | 63 to 79 |

**The main test, rule against agent, shows no clear difference** (p = 0.26). After correcting for the number of comparisons, no other method
clearly beat the rule on these cases either. On the 929 clear weeks from Jiaxing the trained model found
92% of failing weeks and the rule 64%. **That lead is gone when the unclear weeks are included**: at the same number of alarms, 41% of the model's
were right and 42% of the rule's.

The label is the operator's stop reason, not an engineer's finding, and unclear weeks were left out. The test covers later dates at mostly
the same chargers, so it says little about new ones. All 17 methods, limits, sources and what
went wrong: `docs/RESULTS_REAL.md`. The records are not in this repository; the results document names each source.

    uv run python -m cfi.real.suite build --split dev        # after the raw files are in data/real
    uv run --group ml python -m cfi.real.ml                  # trained models, practice periods only
    uv run python -m cfi.real.leaks                          # does any single number give the answer away?

From those records the project also makes a weekly repair list: the one charger in ten most worth a visit, with the figures behind each
choice. It never names a cause, because start, end and energy cannot show one. The plan, the checks it passed and why a paid
test of the agent is on hold are in `docs/REPAIR_LIST_PLAN.md`.

    uv run --group ml python -m cfi.real.repair --source jiaxing --week 2020-10-12

On minute-by-minute power from one Swiss station, with a fault we added, the agent got 31 of 31 cases right. Rules made for that station got
29, so there is no clear difference there either. We then asked whether the agent does better when nobody
wrote a rule for the fault. In practice it got 19 of 24 and the rules 22, so we stopped before the full test: `docs/STATION_PLAN.md`.
We also planned to let the agent explain each alarm. A page of figures written without AI turned out to be enough: from it alone an AI reader
named 13 of 14 practice faults that no rule covers and rejected 7 of 7 planted false alarms (`docs/EXPLAIN_PLAN.md`).
The same idea then helped with judging: given one page of the rules' own figures, an AI got 66 of 70 practice cases right and the rules 61. In the
real check, with four new kinds of fault written by a separate session, that lead was gone: 111 of 143 against 110, no clear difference. Both missed the
two faults in which charging is missing and not power, because the page held no figures on that: `docs/PAGE_PLAN.md`.
With such figures added, the rules catch 79% and 88% of those two in practice, for one more false alarm in 14 healthy weeks. An AI given the same
figures got 63 of 70 practice cases right and those rules 60, again no clear difference. That shows the repair works on faults we now know, not on
unexpected ones: `docs/SESSION_FIGURES_PLAN.md`.

In practice, limits fixed on the Korean network worked on the Chinese one and the other way round, for the rule and for one small decision tree. No trained
model clearly beat the rule there: `docs/CARRY_OVER_PLAN.md`. A larger graded practice set is described in `docs/EVAL_SET.md`.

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
- **Our own scoring favoured the agent.** Repeated citations counted as wrong, which made the rules look worse on evidence. Found and corrected
  after the result was written up, with the first figure left in `docs/RESULTS_TEST.md`.
- **We tested on the easy weeks.** Three of four Jiaxing weeks are neither clearly failing nor clean, and were left out. A review showed that the trained
  model's lead disappears when they are put back. The advice to use it was withdrawn.
- **A perfect score that was not real.** The rules got 88/88 on the cases they were tuned on, and 55/66 on new ones.

The model, settings and statistical test were written down, and the code frozen, before the test cases were built (`docs/TEST_PLAN.md`).

## What it does not do
- It has not been connected to a real charger or a real central system. The real data are recorded files.
- The tools used in the tests are read-only apart from submitting a diagnosis. Only `cfi/live` can change a charger, one approved action at a time.
- It does not handle more than one fault at a station.
- It does not name the cause of a fault in real records. They hold too little to check such an answer.

## Licence
The code and documents are under the MIT licence, see `LICENSE`. The charging records are not in this repository and keep their publishers' own terms;
each source is named in the documents.
