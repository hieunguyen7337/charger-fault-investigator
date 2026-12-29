# Plan: figures on sessions, not only on power

Written on 29 December 2026, before the figures were worked out for any week. **Practice only, on the 14 weeks of 2022.** No outcome here can show that anything beats anything else on faults nobody expected.

## Why
In the real check (`docs/PAGE_PLAN.md`) 30 of the AI's 32 errors were two kinds of fault in which no power is missing while a car charges: a plug out of service, and a charge that stops when a car arrives at the other plug.
The page and the rules held only power given against power due. The records do show these faults, so the figures are what has to change.

## What is added (`cfi/real/session_figures.py`)
The frozen rules, page and question stay as they are. Everything comes from the same minute records.

| figure, for each plug | raises an alarm when |
|---|---|
| longest quiet spell, in hours, from the first to the last record of the week | high |
| most cars in a row that started on the other plug while none started on this one | high |
| of the charges running when a car arrived at the other plug, how many ended within two minutes of that | high |
| share of sessions under five minutes | high |
| middle length of the sessions, in minutes | low |
| middle battery level at the end of the sessions | low |

The number of sessions is shown on the page but raises no alarm, because it depends on how many drivers come by.
The first three are made for the two faults that were missed. The last three are there to cover more of what the records hold.

- **Page:** the old page, then these figures, each with the lowest, middle and highest value of the other weeks. No verdict.
- **Rules:** the frozen rules answer first. Only if they say `no_fault` are the new figures looked at. One that lies more than a tenth beyond every other healthy week gives `other_fault`.

## Try-out without AI
Each week is judged by limits that never saw it, as before. New random draws, three for each fault and week: the four known kinds, the three old practice kinds and the four kinds of the real check.

**The figures are good enough to ask the AI about only if all three hold:**
1. **Healthy weeks:** at most one more false alarm among the 14 than the frozen rules raise.
2. **The two missed kinds:** the new rules catch at least 70% of each.
3. **Nothing else gets worse:** in each of the other nine kinds, at most 1 case in 20 fewer right than before.

If 1 fails, a figure may be dropped or changed. Every such change is written down here, because it is tuning.

## Asking the AI
About USD 2, only with the owner's yes: 70 pages of 2022, namely 14 healthy, 28 of the two missed kinds, 14 known and 14 of the other new kinds. To be compared with the new rules on the same cases.

## What this cannot show
We know these kinds now, and the first three figures were made for them. Catching them shows that the repair works and nothing more. A claim about unexpected faults needs records from another station, or at least kinds written later by others.
