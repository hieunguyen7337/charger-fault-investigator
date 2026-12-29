# Plan for testing the agent on minute-by-minute power records

Written on 29 December 2026. Only 2022 practice weeks were used to write it. No agent has been asked yet.

## Why
In the first test the agent got 31 of 31 cases right on a real Swiss fast charger, and the fixed rules got 20. That was the agent's best result.
It had two weak points: only one kind of fault was added, and the rules came from our simulator and had never been set up for this charger.

## Question
Rules can be written for faults that somebody expects. **When a fault appears that nobody wrote a rule for, does the agent say so more often than good rules do,
without more false alarms?**

## Records
One 172.5 kW station in Switzerland with two CCS plugs, a reading every minute (EPFL-DESL, MIT licence, github.com/DESL-EPFL).
- **Practice:** the 14 weeks of 2022 with at least 30 sessions. **Check:** the 16 such weeks of 2023.
- **These are not fresh records.** The 2023 weeks were the basis of the first test. What is new is the faults, the rules and the seeds. It is one station, so nothing here
  shows how the agent does at another one.
- A search on 29 December 2026 found no other public set with minute readings from many chargers. It was not exhaustive. The closest is one with two test cars at public fast
  chargers (KU Leuven, doi 10.48804/8KPDTW), recorded in the car and with 25 fast charging files.
- **All faults are added by us.** The station has no fault records. So this never shows that a method finds real faults.

## Known faults
What each one does comes from a source. **How strong it is and when it starts is our choice**, unless the table says otherwise, because we found no published figures for a charger of this size.

| label | what we do to the records | source for the behaviour |
|---|---|---|
| `power_module_lost` | the station never gives more than 5/6 of its rating | A charger with a failed module runs on with less power: 50 kW fell to "40 kW or less" ([Park et al. 2022](https://psecommunity.org/wp-content/plugins/wpor/includes/file/2302/LAPSE-2023.11688-1v1.pdf)). Six modules of 30 kW are usual in 180 kW chargers ([Vensys](https://www.vensys-elektrotechnik.de/wp-content/uploads/2025/03/VEN-DB_VENCHARGE180_25-13-03-EN.pdf)), but this station's count is not published |
| `cable_overheating` | one plug: after 4 to 10 minutes above 50 to 75 kW it drops to 50 to 75% of that, until the car leaves | "Temperature of charging cable or connector assembly is too high, resulting in reduced power operation" ([ChargeX error codes](https://inl.gov/content/uploads/2023/07/ChargeX_MREC_Rev5_09.12.23.pdf)) |
| `cabinet_overheating` | the limit sinks from noon, is lowest at 15:30 (40 to 65% of the rating) and is back at 19:00 | "High temperature inside the EVSE is derating power delivery" (same). One maker states about 5% less per degree above 45 °C (Vensys, above). The records hold no temperature, so the hours stand in for it |
| `sessions_cut_short` | on one plug 30 to 60% of sessions stop by themselves, and the same car starts again 2 to 4 minutes later | "Charging station shut off during charging session" is a complaint in a Californian survey ([NREL 2024](https://www.osti.gov/servlets/purl/2432350/)). The quick restart is our assumption |

When a car gets less energy, its state of charge rises less too. The power it asks for is left as recorded, although a real car would ask for more for longer.
Meter errors are left out: we found legal limits but no source for how a meter drifts.
A limit set on purpose by the site looks the same as a lost module here, so no method can tell those two apart.

## Unforeseen faults
Four more kinds count as `other_fault`. **They are written only after the rules, the prompt and this plan are frozen**, by a separate AI session. It is told the columns, that each
kind needs a published source, and the four known faults, so as not to repeat them. It does not see the rules, the prompt or our practice examples. Nobody changes a method afterwards.
Practice uses three examples of our own: a plug with a fixed limit, a first car that stays at half power after the second has left, and power that drops out for single minutes.

## Methods
All get the same task: one of the four labels, `other_fault` or `no_fault`.
- **Station rules** (the ones to beat, `cfi/real/station.py`). They compare the power given with the power that should have been given, try every known fault with several strengths and
  starting times, and take the best. If the best one still leaves too much unexplained, or some part of the week looks unlike any healthy week, they say `other_fault`.
  They know the exact shape of each known fault. That makes them harder to beat than an operator's rules would be.
- **Agent**: `claude-sonnet-5-6` with the same read-only tools as before. The task describes the four faults in one sentence each.

Neither gets the station's own set point, because an operator would not normally see it.

## What the rules do in practice
`python -m cfi.real.station`: 14 weeks, three draws per fault, each week judged with limits that never saw it.

| cases | right |
|---|---|
| known faults | 155 of 164 = 95% |
| unforeseen examples | 96 of 122 = 79%. Only 2 were called healthy; the others got the name of a known fault |
| healthy weeks | 11 of 14. **3 false alarms** |

So on faults that can be described beforehand there is almost nothing left for an agent to win. We tuned the rules while looking at these figures, so they are flattered.

## Measures
- **Main:** right answers on the 64 unforeseen cases (4 kinds, 16 weeks) and the 16 healthy weeks together, agent against rules, exact McNemar test on the same 80 cases.
  p < 0.05 is a clear difference. Anything else is "no clear difference". A missing answer counts as wrong.
- **Always shown next to it:** the result for each kind of fault, and false alarms. If one kind alone makes the difference, we say so. Cases from one week, and of one kind, are alike, so
  the test is too generous. We therefore also give an interval that redraws whole weeks, and call the gain clear only if that is above zero too.
- **Known faults:** 32 cases, two kinds per week by turns. Reported, not used to decide.
- Also: cost, time, and how often three runs of the same 10 cases agree.

| if the agent is really right in | chance of a clear result against rules that are right in 79% |
|---|---|
| 85% | 11% |
| 90% | 41% |
| 95% | 83% |

## Steps and stops
1. **Freeze** this plan and the rules: tag `station-rules-freeze`. No paid runs.
2. **Look back.** The frozen rules answer the 31 cases of the first test. That is a correction to an old claim and not a test, because those cases were scored before.
3. **Practice with the agent**, 2022 only: 14 healthy weeks and 28 unforeseen examples. At USD 0.12 a case, as last time, about USD 5. Needs the owner's yes.
   **If the agent is not ahead of the rules on these, we stop there and say so.**
4. Freeze the prompt, then have the unforeseen faults written.
5. **The check**, once: 112 cases and 20 repeats, about USD 16. Needs its own yes.

An error is retried at most twice and counted. A wrong answer is never run again.
