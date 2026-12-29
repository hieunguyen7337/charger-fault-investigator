# Plan for the next weekly test: every charger-week counts

Written on 29 December 2026, before any data for it was chosen or opened. It follows a mistake in the first real-data test, where
most weeks were left out as unclear (`docs/RESULTS_REAL.md`, "Correction").

## Question
An operator can check a fixed number of chargers each week. The stop reasons are hidden. Does a trained model pick more
of the failing chargers than a plain ranking does?

## Status
**There is no data for this test yet.** The fast charger records we hold from Jiaxing and Jeju have been used. Nothing below may be
run as a test until a new source passes the entry conditions.

| records | why they cannot be used |
|---|---|
| Jiaxing 2020 and 2021, Jeju DC January 2021 to June 2022 | used for practice or already scored |
| the chargers another project holds back | closed for that project's own question, and some of their weeks were scored in our first test |
| Jeju AC, 2022 | not read by us, but another kind of charger. On 2021 AC records the rule did worse than chance, so it needs a plan of its own |
| Shenzhen (Mendeley c7gg94tmvz) | by its public description: no stop reason or charger number among the columns, a label for battery faults, abnormal data dropped |

## Entry conditions, checked on the publisher's description only
1. Real sessions with a charger number, start, end and energy.
2. A stop reason or fault flag per session that separates charger faults from normal endings.
3. At least 20 chargers and 26 weeks, not used by either project before.
4. A licence that allows this use, and a download that needs no payment and goes round no human check.

If the description says that failed or short sessions were removed, the source is out.

## Before scoring, in this order
1. **Columns and reasons.** Read the column names, the date range, the number of chargers and the list of stop reasons with their totals.
   No figure per charger. Map every reason to charger, car, normal or other, with a source for each. Commit the map.
2. **Split.** The last 40% of whole weeks (Monday to Sunday) are the test. Everything before is the earlier part.
3. **Quality, on the earlier part only.** Repeats, impossible times, placeholder values, reasons that are missing. Each repair is written down
   and then applied unchanged to the test weeks.
4. **Addendum.** Add the source, the map, the repairs, which situation below applies and the code commit to this file. Commit and tag it.
   Only then is the test part read.

## Cases
- One charger, one week, at least 15 sessions, next to five other chargers of the same kind that week, as in `cfi/real/weeks.py`.
- **Failing:** at least 20% of the sessions, and at least 3, ended by a charger fault. **Every other week counts as not failing**, also one with some faults.
- No week is left out for being unclear. The only weeks left out have too few sessions, too few peers, or no stop reason on more than
  10% of their sessions. Each group is counted and reported.
- Sessions that are dropped for a placeholder or a communication error are counted per week, and the result is shown with and without those weeks.

## Methods, fixed now
| method | what it is |
|---|---|
| **dead share** (the one to beat) | rank chargers by the share of their sessions under 1 kWh or 3 minutes. No training |
| **every-week model** (the candidate) | gradient boosting, settings and 25 inputs as in `cfi/real/ml.py`, taught on every week and not only the clear ones |
| rule | the fixed rule of the first test, unchanged. It sets the number of alarms |
| two other rankings, clear-week model | as in `cfi/real/ranked.py`, reported for comparison |

- **Same number of alarms.** In each calendar week every method flags as many chargers as the rule does that week, taking its highest scores.
  Ties go by kind of charger, then charger number. No method needs a later week to decide.
- **Which situation.** At least 26 weeks in the earlier part: the model learns from them, plus Jiaxing 2020 and Jeju 2021 ("same operator, later").
  Fewer: it learns from Jiaxing 2020 and Jeju 2021 only ("new operator"). The dates decide this, not a score.
- No language model or agent takes part. That would cost money and needs the owner's yes and an addendum before the data is opened.

## Main measure
Share of failing weeks found: every-week model minus dead share, at the same alarms. The 95% interval redraws whole chargers, 2,000 times.
- **Clear gain:** the whole interval is above zero. **Worth using:** it is clear and the gain is 5 points or more.
- **Clear loss:** the whole interval is below zero. **Anything else is "no clear difference"**, and then the advice is the plain ranking.
- One source is one test. With two or more, each is reported alone and the intervals are widened (97.5% for two).
- Under 100 failing test weeks, or under 20 chargers with one, the result is called a description and not a test.

## Also reported, not used to decide
Alarms that were right; every method against the rule; the same table with possible car faults left out; the share of wrong alarms at chargers
with some faults (10% to 20% of sessions); new and known chargers apart; and all counts of weeks left out.

## Run once
A small loader for the new source and a `--split test` switch are still to be written, tested on made-up records and committed with the addendum.
The test then runs once. If it crashes before a figure is shown, the fix is recorded and it runs again. After a figure is shown it never does.

## What practice says to expect
`uv run --group ml python -m cfi.real.ranked`, practice periods only. These are not results. Figures are the share of failing weeks found.

| situation | source | failing weeks | rule | dead share | every-week model | model minus dead share, 95% interval |
|---|---|---|---|---|---|---|
| new charger, same operator | Jiaxing | 773 | 54.3% | 57.2% | 58.6% | +1.4 points (-2.4 to +5.1) |
| | Jeju | 120 | 83.3% | 82.5% | 87.5% | +5.0 (-0.9 to +12.1) |
| new operator | Jiaxing | 773 | 54.3% | 57.2% | 57.1% | -0.1 (-4.3 to +3.8) |
| | Jeju | 120 | 83.3% | 82.5% | 85.0% | +2.5 (-2.4 to +7.8) |
| same operator, later | Jiaxing | 399 | 57.9% | 61.7% | 65.9% | +4.3 (-1.5 to +9.7) |
| | Jeju | 85 | 82.4% | 81.2% | 83.5% | +2.4 (-2.0 to +6.9) |

- **The plain ranking is a harder test than the rule.** In Jiaxing the model is clearly ahead of the rule for new chargers and later weeks, but in
  none of the six rows clearly ahead of the ranking. That is why the ranking is the one to beat.
- **Training may only pay with the operator's own earlier records.** For a new operator in Jiaxing it added nothing.
- **Size needed.** If a new source varies as Jiaxing does, a real gain of 5 points would be seen four times in five with about 230 chargers
  (half a year of test weeks). With 90 chargers, "no clear difference" is a likely answer even if there is a gain.
- The rule's two numbers and the 1 kWh and 3 minute limits were chosen on Jeju 2021, so Jeju flatters both.

## Limits that will remain
- The label is what the operator's system wrote down. No engineer has checked it.
- In a source like Jeju most alarms are wrong because failing weeks are rare: about 1 in 6 was right in practice.
- A failing week without short or empty sessions cannot be seen from start, end and energy.
- The candidate was picked after the first test had been scored, with practice records. That is allowed here only because the data will be new.
