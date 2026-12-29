# Plan for testing the agent on minute-by-minute power records

Written on 29 December 2026. Only 2022 practice weeks were used to write it. No agent has been asked yet.

## Why
In the first test the agent got 31 of 31 cases right on a real Swiss fast charger, and the fixed rules got 20. That was the agent's best result.
It had two weak points: only one kind of fault was added, and the rules came from our simulator and had never been set up for this charger.

## Question
Rules can be written for faults that somebody expects. **Does the agent sort a week into "a fault we know", "a fault we do not know" and
"healthy" better than good rules do, and above all when nobody wrote a rule for the fault?**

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
| `power_module_lost` | the station never gives more than 5/6 of its rating | A charger with a failed module runs on with less power: 50 kW fell to "40 kW or less" ([Park et al. 2022](https://psecommunity.org/wp-content/plugins/wpor/includes/file/2302/LAPSE-2023.11688-1v1.pdf)). One maker's 180 kW charger has six slots of 30 kW ([Vensys](https://www.vensys-elektrotechnik.de/wp-content/uploads/2025/03/VEN-DB_VENCHARGE180_25-13-03-EN.pdf)), but this station's count is not published |
| `cable_overheating` | one plug: after 4 to 10 minutes above 50 to 75 kW it drops to 50 to 75% of that, until the car leaves | "Temperature of charging cable or connector assembly is too high, resulting in reduced power operation" ([ChargeX error codes](https://inl.gov/content/uploads/2023/07/ChargeX_MREC_Rev5_09.12.23.pdf)) |
| `cabinet_overheating` | the limit sinks from noon, is lowest at 15:30 (40 to 65% of the rating) and is back at 19:00 | "High temperature inside the EVSE is derating power delivery" (same). One maker states about 5% less per degree above 45 °C (Vensys, above). The records hold no temperature, so the hours stand in for it |
| `sessions_cut_short` | on one plug 30 to 60% of sessions stop by themselves, and the same car starts again 2 to 4 minutes later | "Charging station shut off during charging session" is a complaint in a Californian survey ([NREL 2024](https://www.osti.gov/servlets/purl/2432350/)). The quick restart is our assumption |

When a car gets less energy, its state of charge rises less too. The power it asks for is left as recorded, although a real car would ask for more for longer.
Meter errors are left out: we found legal limits but no source for how a meter drifts.
A limit set on purpose by the site looks the same as a lost module here, so no method can tell those two apart.

Every fault wobbles as real power at a limit does, each plug by itself. Nothing changes before the fault starts. A fault must change at least 20 minutes by a tenth, or
cut 5 sessions. If not, its strength and start are drawn again, up to 20 times. After that the week makes no case, and that is counted.

## Unforeseen faults
Four more kinds count as `other_fault`. **They are written only after the rules, the prompt and this plan are frozen**, by a separate AI session. It is told the columns, that each
kind needs a published source, and the four known faults, so as not to repeat them. It does not see the rules, the prompt or our practice examples. Nobody changes a method afterwards.
A third session, which sees no method and no answer, then checks each kind: it must be sourced, visible in the records, and different from the known faults and from a limit set on purpose.
A kind that fails is written anew. The same floor and redraws apply as above.
Practice uses three examples of our own: a plug with a fixed limit, a first car that stays at half power after the second has left, and power that drops out for single minutes.

## Methods
All get the same task: one of the four labels, `other_fault` or `no_fault`.
- **Station rules** (the ones to beat, `cfi/real/station.py`). They compare the power given with the power that should have been given, try every known fault with several strengths and
  starting times, and take the best. If the best one still leaves too much unexplained in any part of the week, or some part of the week looks unlike any healthy week, they say `other_fault`.
  They know the exact shape of each known fault. That makes them harder to beat than an operator's rules would be.
- **Agent**: `claude-sonnet-5-6` with the same read-only tools as before. The task describes the four faults in one sentence each.

Neither gets the station's own set point, because an operator would not normally see it.

## What the rules do in practice
`python -m cfi.real.station`: 14 weeks, three draws per fault, each week judged with limits that never saw it.

| cases | right | with other random draws |
|---|---|---|
| known faults | 155 of 164 = 95% | 155 of 164 |
| unforeseen examples | 100 of 122 = 82%. 4 were called healthy, the others got the name of a known fault | 106 of 123 |
| healthy weeks | 11 of 14. **3 false alarms** | the same weeks |

How easily the rules give up on a known name is one setting. We took the value with the best mean of the first two rows. Doubting more finds up to 114 of the
unforeseen ones but loses 31 known ones. We tuned the rules while looking at these figures, so they are flattered.

## Measures
- **Main:** right answers over 144 cases: 64 with a known fault, 64 with an unforeseen one (4 kinds of each, in all 16 weeks) and the 16 healthy weeks. Agent against rules on the same cases.
- **A clear gain needs all four:** an exact McNemar test below 0.05; an interval that redraws whole weeks and lies above zero; at most one false alarm more than the rules; and
  more right answers than the rules in at least three of the four unforeseen kinds. Anything else is "no clear difference". A missing answer counts as wrong.
- The claim is then about these kinds of fault at this station and no others. Four kinds are too few to speak for all faults.
- **Always shown next to it:** the result for each kind and for healthy weeks. Also cost, time, and how often three runs of the same 10 cases agree.

The known faults count because without them a method could win by calling everything odd `other_fault`. The rules themselves would go from 82% to 97% that way.

| if the agent is really right in | chance of a clear gain against rules that are right in 87% |
|---|---|
| 91% | about 15% |
| 94% | about 45% |
| 97% | 70 to 80% |

So only an agent that is nearly always right would show a clear gain.

## Steps and stops
1. **Freeze** this plan and the rules: tag `station-rules-freeze`. No paid runs.
2. **Look back.** The frozen rules, limits from 2022 only, answer the 31 cases of the first test, with the labels that test had. That is a correction to an old claim and not a test, because those cases were scored before.
3. **Practice with the agent**, 2022 only: 14 healthy weeks, 28 known and 28 unforeseen examples. At USD 0.12 a case, as last time, about USD 8. Needs the owner's yes.
   **We go on only if the agent is at least 5 of the 70 cases ahead of the rules.** An agent that is just as good would seldom pass that, and a slightly better one could be stopped by bad luck.
4. Freeze the prompt, then have the unforeseen faults written and checked.
5. **The check**, once: 144 cases and 20 repeats, about USD 20. Needs its own yes.

An error is retried at most twice and counted. A wrong answer is never run again.

## What a review changed before the freeze
A second AI session tried to break the first draft (commit `fb5e2d2`), with 2022 records only. It found that:
- **The added faults left fingerprints.** The state of charge had lost its decimals, also before the fault began, and both plugs showed exactly the same power in the same minute.
  A method could have found every fault without understanding any. Both are gone, and tests now check for them.
  **The second one was also in the first test**, so it may have helped the agent there.
- **The main measure could be won by a trick**, because known faults did not count.
- **The rules could be better.** They now check what a named fault leaves unexplained in each part of the week.
- The tests for chance ignored that cases of one kind are alike. Hence the four conditions, and a claim about these kinds only.

## Look back, after the freeze (step 2)
Rules made for this station: 29 of the 31 old cases right with the labels of that test (15 of 15 lost modules, 14 of 16 healthy). The agent had 31 and the simulator's rules 20.
With all six labels to choose from the rules get 24: 3 lost modules and 4 healthy weeks are called `other_fault`. Nothing was changed afterwards.

## Practice with the agent (step 3): what was fixed on the way
- `cfi/real/station_agent.py` holds the 70 cases, the prompt and the scoring. They were committed (`44ab33f`) before any answer.
- **The cost estimate was wrong.** The first four cases cost USD 0.27 each and not 0.12, because the agent looks things up twice as often. All 70 would cost about USD 19, and the check about USD 45.
- The rules get 61 of the 70, so the agent needs 66. Written before any of its answers was looked at: **we stop at its fifth wrong answer**, because it can then no longer reach 66, or when the
  approved USD 8 is nearly spent.

## Result of the practice run: we do not go on
Run on 29 December 2026 (`python -m cfi.real.station_agent score`). It stopped by the rule above after 24 of the 70 cases, at USD 4.31. **The check (steps 4 and 5) is not run**, and no unforeseen faults are written.

| the 24 cases that were asked | cases | agent right | rules right |
|---|---|---|---|
| known faults | 8 | 7 | 8 |
| unforeseen examples | 12 | 9 | 12 |
| healthy weeks | 4 | 3 | 2 |
| **all** | **24** | **19** | **22** |

The agent alone was right on 1 and the rules alone on 4 (exact McNemar p = 0.375). So this does **not** show that the rules are better, only that the agent could no longer reach the lead we asked for.
- **Three of its five misses were one kind**: a car that stays at half power after the other car has left. In two of them it saw this and put it down to normal sharing.
  Our task text says that sharing between two cars is normal, which may have pushed it that way.
- **One miss is debatable.** It called the healthy week of 21 November 2022 a fault because the records stop on 24 November. They do stop, and so do those of 23 May 2022 (on 26 May). We do not know why.
  Without that miss it would have had 4 wrong in 23 and would have needed all 46 others right.
- **The comparison leans towards the rules.** They were tuned on these weeks and on these three kinds of unforeseen fault, though not on these draws. How they do on faults that nobody had in mind stays unknown.
- The 24 cases cost USD 0.18 each on average, so the first four were dear ones. All 70 would have cost about USD 13 and the check about USD 30.
- The first four cases were asked twice, because the sign-in failed the first time. Those attempts gave no answer and cost nothing.
