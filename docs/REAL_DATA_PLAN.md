# Real data test plan (written before the test periods were read)

## Question
Can the rule and the agent tell a charger that its operator recorded as failing from a healthy one, when the operator's stop
reasons are hidden? The real records do not support naming one of our ten causes, so this test does not ask for one.

## Data
| set | what it is | licence | dev | test |
|---|---|---|---|---|
| Jeju, Korea | DC fast charger sessions with a stop reason | no restriction on use (data.go.kr 15109706) | 2021 | 3 Jan to 26 Jun 2022 |
| Jiaxing, China | sessions with an end cause, 92 charging posts | CC BY 4.0 (doi 10.6084/m9.figshare.28182251.v3) | 2020 | 4 Jan to 26 Dec 2021 |
| EPFL, Switzerland | one 172.5 kW station, power each minute | MIT (github.com/DESL-EPFL) | 2022 | 2023 |

Before this plan, only counts over whole files were seen for the test periods: rows, labels, date ranges, and sessions per post.
Each source was checked against itself on dev (`python -m cfi.real.quality`). The same check runs on test after the test.

## Cases
- One charger, one week (Monday to Sunday), at least 15 sessions, next to five other chargers of the same kind that week.
- `charger_fault`: at least 20 percent of its sessions, and at least 3, ended by a charger fault in the operator's record.
- `no_fault`: every session ended normally. Weeks in between are left out and counted.
- Jiaxing: the charger's side is the paper's non-system, system and other fault flags. Faults on the car's side are neither.
- Left out: Jeju rows ended by a communication error, because 71% (DC, 2021) show exactly 5.0 kWh, a
  placeholder that would give them away.
- For the agent: up to 30 of each label per set, at most one week per charger and label, drawn with a fixed seed.
- EPFL: each 2023 week with 30 or more sessions, as measured and with a lost module added (output held to 5/6 of the rating from
  Tuesday, times the ratio of measured power to set point in real 2022 minutes at the station's limit). A week in which this
  cuts fewer than 20 minutes by a tenth gets no faulty case. Other weeks of the same station stand in for peers. The station's module count is not published; six is assumed.
  This set is real data with a made-up fault, and is always reported apart from the other two.

## Methods, frozen
- Rule: `charger_fault` if at least 10 percent of sessions are under 1 kWh or 3 minutes, and at least twice the median of the peers.
  Both numbers were chosen on Jeju 2021. Nothing was tuned on Jiaxing.
- EPFL rule: the lost module and site limit rules of the simulator test, unchanged. The other rules need readings EPFL lacks.
- Agent: `claude-sonnet-5-6`, `claude` 2.1.358, 40 turns, 900 s, 3 at a time, tools and prompts as in `cfi/real/suite.py`.
  It runs with `--keep-config`, because sign-in on this computer needs it.
- Uptime: no source here has a status fault, so uptime calls every charger healthy.

## Run once
    python -m cfi.real.suite build --split test
    python -m cfi.real.suite agent --split test --keep-config
    python -m cfi.real.suite score --split test
`--retry-errors` only for status `error`, at most twice, each one counted. A wrong or missing answer is never rerun.

## Measures
- Primary: rule against agent on the same Jeju and Jiaxing cases, exact two-sided McNemar test. p >= 0.05 is no clear difference.
  `insufficient_evidence` and a missing answer count as not correct.
- Secondary: faults found and healthy chargers cleared, with Wilson 95% intervals, per set; the rule on every labelled
  charger-week, where failing weeks are as rare as they really are; EPFL.
- Consistency: the first 10 Jeju and 10 Jiaxing cases by id are run twice more. We report how often all three answers agree.

## Known limits
- The label is the operator's stop reason. It is not an engineer's finding.
- Test splits by time, not by charger: the same charger can be in Jeju dev and test. The rule uses no charger identity.
- A failing charger is partly defined by failed sessions, and failed sessions are short. The test asks whether this can be seen
  without the reason, next to healthy chargers that also have short sessions.
- Balanced cases are easier to read than real life, where failing weeks are rare. The full count shows the real rate.

## What practice on dev changed
- The prompt now asks for the more likely label. At first the agent answered `insufficient_evidence` because nothing proves a cause.
- The added EPFL fault first held power at one exact figure, which real power never does, and the agent's reasons pointed at it.
  It now wobbles like the real limit.
- The `list_sessions` description names its page limit, after 14 refused calls.
- Practice answers after these changes: EPFL agent 27/27, rule 20/27. Jeju and Jiaxing, 12 each, before the page limit change:
  agent and rule both 9/12 and 10/12. These are not results.

## Addendum, written while the test was running and before any answer or score was read
A second session that reviews this data pointed out that the Jiaxing paper files "BMS failure" and "Faulty charging connection"
under charger-side faults, while `taxonomy/source_codes.csv` says the first is the car's battery system and the second could be the
car or the driver. The run, its cases and the primary measure stay as they are. One extra figure is added, marked as secondary:
- In Jiaxing, those two causes no longer count as charger faults. They count as neither, like the other faults on the car's side.
- A `charger_fault` case that then falls under 20 percent or under 3 sessions is dropped, because its label is no longer clear.
  Healthy cases do not change: they have no fault of any kind.
- Same answers, no reruns: rule and agent on the cases left, with the paired test, and the rule on all charger-weeks relabelled.

## Second addendum, written after the agent's test run ended and before any answer or score was read
More methods are added on the same Jeju and Jiaxing cases, to see which kind of method suits this task. All were built on dev only.
The primary measure stays rule against agent. Everything here is secondary.

| method | what it is |
|---|---|
| logistic, boosting, boosting-history, boosting-jeju-only | trained on every labelled dev week, `charger_fault` at 0.5 or more. "history" adds the four weeks before; "jeju-only" has never seen Jiaxing |
| haiku, sonnet | asked once, no tools, the whole case as text |
| haiku-, sonnet-, opus-, gemini-helium-, gemini-neon-informed | the same, plus three facts about how dev weeks looked (`KNOWN` in `cfi/real/oneshot.py`) |
| sonnet-informed-ml | the same, plus the score of boosting-history. It did best on dev, so it is the one we expect to beat the rule |
| gate-sonnet-informed, gate-agent | boosting-history answers if its score is under 0.2 or over 0.8, otherwise the language model does |
| vote | the label that two of rule, boosting-history and sonnet-informed give |

Models: `claude-haiku-5-5`, `claude-sonnet-5-6`, `claude-opus-5-6`, `gemini-helium-high`, `gemini-4-neon-high`.

    python -m cfi.real.ml --split test
    python -m cfi.real.oneshot --split test --who <model> [--informed] [--with-score]
    python -m cfi.real.compare --split test

- Each method is compared with the rule on the same 120 cases, exact McNemar, with a Holm correction over all of them but the agent.
  Below 0.05 after the correction is a clear difference. Anything else is not.
- Status `error` is asked again, at most twice, and counted. Any other answer stands, also an unreadable one, which counts as missing.
- The trained models are also run on every labelled charger-week, as the rule is, and get a ROC AUC.
- The stricter Jiaxing label of the first addendum applies to every method.

Practice on dev (120 cases, trained models scored by folds that leave each charger out). These are not results, and the best of
many tried is always flattered: rule 97, logistic 101, boosting-history 98, sonnet 85, sonnet-informed 100, haiku-informed 96,
sonnet-informed-ml 105, gate-sonnet-informed 102, vote 101. Without the facts, Sonnet took "one session in five" literally and missed 34 of 60 failing weeks, although
3 in 10 sessions ended by a fault had already delivered energy. Opus and Gemini were tried on 12 cases without the facts.

One more limit: a `no_fault` week has no abnormal ending of any kind, so healthy cases are cleaner than an average healthy week.
