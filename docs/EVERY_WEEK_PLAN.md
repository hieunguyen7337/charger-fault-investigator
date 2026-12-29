# Plan for the next weekly test: every charger-week counts

Written on 29 December 2026, before any data for it was chosen or opened. It follows a mistake in the first real-data test, where
most weeks were left out as unclear (`docs/RESULTS_REAL.md`, "Correction"). A second AI session reviewed the first draft the same day;
what it changed is listed at the end.

## Question
An operator can check one charger in ten each week. The stop reasons are hidden. Does a trained model pick more
of the failing chargers than a plain ranking does?

## Status
**There is no data for this test yet.** The fast charger records we hold from Jiaxing and Jeju have been used. Nothing below may be
run as a test until a new source passes the entry conditions.

| records | why they cannot be used |
|---|---|
| Jiaxing 2020 and 2021, Jeju DC January 2021 to June 2022 | used for practice or already scored |
| the chargers another project holds back | closed for that project's own question, and some of their weeks were scored in our first test |
| Jeju AC, 2022 | not read by us, but another kind of charger. On 2021 AC records the rule did worse than chance, so it needs a plan of its own |
| Shenzhen (Mendeley c7gg94tmvz) | by its public description: no stop reason or charger number among the columns, one label that mixes battery faults with cut-offs for heat, and incomplete or abnormal records removed |

A search of public pages on 29 December 2026 found no source whose own description meets every condition below. It was not exhaustive. No records were opened. The closest:

| source | what stands in the way |
|---|---|
| EV WATTS, United States ([record](https://api.datacite.org/dois/10.15483/1970735)) | large, and [the project's paper](https://www.clearesult.com/sites/default/files/2024-05/EV-WATTS_White-Paper_Charging-Station-Reliability.pdf) describes an `ended_by` code. We could not confirm that the public release has it. The paper says about 80% of its public sessions lack the code. The download needs a free account, and we found no stated licence |
| ChargePlace Scotland (added 30 December 2026) | found later: sessions plus separate fault tickets, so it does not fit this plan's label. It has a plan of its own, `docs/SCOTLAND_PLAN.md` |
| New York City chargers ([record](https://data.cityofnewyork.us/api/views/kj7g-u4gp.json)) | its `Invalidity Reason` says things like "no energy dispensed". That is a symptom and not a cause, and it is what our methods measure, so they would be scored against themselves |

## Entry conditions, checked on the publisher's description only
1. Real sessions at fast (DC) chargers, with a charger number, start, end and energy.
2. A stop reason or fault flag per session that separates charger faults from normal endings.
3. At least 20 chargers and 26 weeks, not used by either project before. To be called a test it needs at least 100 chargers and 44 weeks.
   Anything smaller is called a description from the start, whatever it shows.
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
- A missing reason can itself be a failure. So the result is also shown with those last weeks counted as failing, and as not failing.
- Sessions that are dropped for a placeholder or a communication error are counted per week, and the result is shown with and without those weeks.

## Methods, fixed now
| method | what it is |
|---|---|
| **dead share** (the one to beat) | rank chargers by the share of their sessions under 1 kWh or 3 minutes. No training |
| **every-week model** (the first candidate, see the addendum) | gradient boosting, settings and 25 inputs as in `cfi/real/ml.py`, taught on every week and not only the clear ones |
| rule | the fixed rule of the first test, unchanged. It raises its own number of alarms, so it is compared at that number only |
| two other rankings, clear-week model | as in `cfi/real/ranked.py`, reported for comparison |

- **Same number of alarms.** In each calendar week every ranking flags 10% of the chargers scored that week, rounded, and at least one:
  its highest scores. Ties go by kind of charger, then charger number. No method needs a later week to decide.
  Ten percent is our assumption of what a crew can check, not a sourced figure. 5%, 20% and the rule's own number are reported too, but do not decide.
- **Which situation** (changed by the addendum below)**.** At least 26 weeks in the earlier part: the model learns from them, plus Jiaxing 2020 and Jeju 2021 ("same operator, later").
  Fewer: it learns from Jiaxing 2020 and Jeju 2021 only ("new operator"). The dates decide this, not a score. A source needs about
  44 weeks for the first, because the last 40% are the test.
- **One fitted model.** It is fitted once, before the test part is read, and its file checksum goes into the addendum. The result is about that model.
- No language model or agent takes part. That would cost money and needs the owner's yes and an addendum before the data is opened.

## Main measure
Share of failing weeks found at 10%: every-week model minus dead share. The 95% interval redraws whole chargers and whole calendar weeks
together, 2,000 times. Redrawing chargers alone gives an interval that is too narrow.
- **Clear gain:** the whole interval is above zero. Then the model is worth using at that operator, and the size of the gain is stated with it.
- **Clear loss:** the whole interval is below zero. **Anything else is "no clear difference"**, and then the advice is the plain ranking.
- One source is one test. With two or more, each is reported alone and the intervals are widened (97.5% for two).
- Under 100 failing test weeks, the result is a description and not a test.

## Also reported, not used to decide
Alarms that were right; every method against the rule; the same table with possible car faults left out; the share of wrong alarms at chargers
with some faults (10% to 20% of sessions); new and known chargers apart; and all counts of weeks left out.

## Run once
A small loader for the new source and a `--split test` switch are still to be written, tested on made-up records and committed with the addendum.
The test then runs once. If it crashes before a figure is shown, the fix is recorded and it runs again. After a figure is shown it never does.

## What practice says to expect
`uv run --group ml python -m cfi.real.ranked --refit 25`, practice periods only. These are not results. Share of failing weeks found when 10%
of the chargers are flagged each week:

| situation | source | failing weeks | dead share | every-week model | model minus dead share, 95% interval |
|---|---|---|---|---|---|
| new charger, same operator | Jiaxing | 773 | 31.3% | 30.4% | -0.9 points (-6.5 to +4.6) |
| | Jeju | 120 | 82.5% | 87.5% | +5.0 (-3.7 to +15.7) |
| new operator | Jiaxing | 773 | 31.3% | 28.7% | -2.6 (-7.8 to +2.4) |
| | Jeju | 120 | 82.5% | 85.8% | +3.3 (-5.0 to +12.4) |
| same operator, later | Jiaxing | 399 | 35.1% | 34.1% | -1.0 (-9.1 to +7.7) |
| | Jeju | 85 | 81.2% | 84.7% | +3.5 (-4.3 to +14.7) |

- **We expect "no clear difference".** The model is not clearly ahead of the plain ranking in any of the six rows, and in Jiaxing it is slightly behind.
- **The number of alarms changes who leads.** At the rule's own number, 24% of the weeks in Jiaxing, the model is 4.3 points ahead there in later
  weeks (-2.6 to +12.0). At 10% it is not. That is why the number is fixed now. It was fixed after these figures were seen, and it does not favour the model.
- **The model is fragile.** Taught again 25 times on redrawn chargers, its gain in later Jiaxing weeks ran from -3.3 to 0.0 points.
- **Only a large source can settle this.** With a source the size of Jiaxing a real gain would have to be about 7 points (new operator) or 12 points
  (later weeks) to be seen four times in five. More weeks are needed as well as more chargers.
- In Jiaxing no ranking can find more than 43% of the failing weeks at this number (49% in the later half), because more chargers fail than may be flagged.
- In "new charger" the model learns from other chargers in the same and later weeks, which an operator could not do, and scores of five models
  are ranked together. It is shown for practice only and is not a situation in the test.
- The rule's two numbers and the 1 kWh and 3 minute limits were chosen on Jeju 2021, so Jeju flatters the rule and dead share.

## Limits that will remain
- The label is what the operator's system wrote down. No engineer has checked it.
- In a source like Jeju most alarms are wrong because failing weeks are rare: about 1 in 6 was right in practice.
- A failing week without short or empty sessions cannot be seen from start, end and energy.
- The candidate was picked after the first test had been scored, with practice records. That is allowed here only because the data will be new.

## Addendum, 29 December 2026: a better candidate, for operators with their own records
No data had been chosen or opened when this was written. The **session model** (`cfi/real/sessions.py`) takes the every-week model's place as the
candidate. The every-week model is still reported. The measure, the 10% and the bar to beat do not change.

- **What it does.** It learns which single sessions the operator booked as a charger fault, and a week's score is the expected share of them.
  So it learns from about 140,000 sessions and not from about 2,600 weeks.
- **Inputs.** Start, end and energy; short or empty sessions nearby in time, at this charger and at the rest of the site; what the same customer
  account did next and usually does. Never the stop reason, the account number or a later week. Without accounts in a source, those inputs are left out.
- **Which situation, changed.** The model learns from the earlier part of the same source only, and needs at least 26 weeks there. With fewer weeks no
  trained model is tested: the advice for a new operator is the plain ranking, because of the last two rows below.

Practice, 10% of the chargers flagged each week (`python -m cfi.real.sessions --source jiaxing` or `jeju`, and `--learn` for the other source).
Jiaxing is without the 20 chargers held back for the other project:

| situation | source | dead share: alarms right | session model: alarms right | more failing weeks found, 95% interval |
|---|---|---|---|---|
| new charger, same operator | Jiaxing | 64.2% | 74.2% (single splits 71.5% to 74.2%) | +4.5 points (-1.4 to +11.3) |
| | Jeju | 14.6% | 14.1% | -2.5 (-11.5 to +4.0) |
| same operator, later weeks | Jiaxing | 66.2% | 78.1% | +6.0 (-4.8 to +17.1) |
| | Jeju | 17.6% | 17.4% | -1.2 (-13.3 to +11.1) |
| new operator (no accounts used) | Jiaxing, taught on Jeju | 64.2% | 61.2% | -1.4 (-10.2 to +7.8) |
| | Jeju, taught on Jiaxing | 14.6% | 11.8% | **-15.8 (-30.3 to -3.6)** |

- **Promising in Jiaxing, nothing in Jeju, and it does not carry over.** Taught at one operator and used at the other, it is no better than the ranking,
  and in Jeju clearly worse.
- **This is not a win.** No gain is clear. The inputs were picked while looking at these figures, and with the review's variants about 25 sets have been tried.
- **Order time was dropped.** With it, 78.5% of the alarms were right for new chargers. The review showed that the typical session starts 18 seconds before
  its order, so the figure mostly tells how far a charger's clock is off. That may be a habit of one operator's hardware.
- Weather and payment time were tried too and added nothing.
- **Failures that may be the car's do not explain the lead.** With "BMS failure" not counted as a charger fault, the review found the version with order time still ahead.
- Checked for later information: with everything after three chosen Sundays deleted, all inputs up to then stayed identical. A session that starts
  on a Sunday and ends on Monday does keep its end and energy.

## What the review changed
The first draft (commit `46bc2bd`) let the rule set the number of alarms, asked for a gain of 5 points before calling the model worth using, and redrew
chargers only. The review showed that the first decides who leads, that the second fails half the time even when the true gain is 5 points, and that
the third gives too narrow an interval. We checked all three with our own script. It also added fast chargers only, the size needed to be
called a test, both ways of counting missing reasons, and the frozen model file. It found no leak.
