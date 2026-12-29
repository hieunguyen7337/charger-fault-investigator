# Plan for the agent explaining an alarm

Written on 29 December 2026, and changed after a review the same day (last section). **Stopped at step 2 the same day: the template alone was enough** (result at the end).

## Why
The agent did not beat good rules at judging (`docs/STATION_PLAN.md`). So the rules keep the decision. When they raise an alarm, the agent looks through the records and writes a short note for the
technician: what is odd, when, on which plug, and what speaks against the alarm.

A fixed template can already do part of that without any AI, and never miscounts. **So the question is what the agent's note adds to the template's page, and whether it does harm.**

## What sources say
- **An error code is not enough to find a cause.** "another critical part is obtaining enough information about the current state and performance of the various charging components to identify root
  causes" ([ChargeX, January 2025](https://inl.gov/content/uploads/2024/03/ChargeX-report_MRDI_Jan2025.pdf), p. 6).
- **Alarms can be false.** One monitor in chargers "often misidentifies isolation failures" ([ChargeX fault study, 2025](https://inl.gov/content/uploads/2023/07/EV-EVSE-Fault-Analysis-Report-Final-8-27-25.pdf), p. 31).
- **A good explanation can sell a wrong answer.** "explanations increased the chance that humans will accept the AI's recommendation, regardless of its correctness"
  ([Bansal et al. 2021](https://arxiv.org/abs/2006.14779)). In a fault inspection task, AI highlights in the wrong place had a cost ([Müller et al. 2024](https://arxiv.org/abs/2310.01220)).
- **Count single errors instead of rating a text as a whole** ([Thomson and Reiter 2020](https://arxiv.org/pdf/2011.03992)). They count what is untrue. We count what the records do not show, which is stricter.
- **An AI is only a moderate judge of texts**: "only moderate inter-annotator agreement" with people ([Kasner et al. 2026](https://arxiv.org/pdf/2504.08697v4)). So a program checks the figures here.

Of Bansal and Müller we read only the summary. Neither studied technicians or charger alarms. We found no survey of what technicians want in such a note, and no test like this one. The search was not exhaustive.

## What we know already
A second AI session recounted the 24 answers of the last practice run from the records. It split and judged the statements alone, so the totals are approximate. We rechecked two of its findings.

| statements | right | wrong | could not be checked |
|---|---|---|---|
| 316 | 268 | 14 | 34 |

- **1 in 20 checkable statements was wrong, spread over 8 of the 24 notes.** That is too many for a technician.
- 8 of the 14 were times one minute early. Our own tool labels a slice of time by its start, in seconds, and the agent dropped the seconds. The other 6 were its own, such as "over 100 kW for a long session" when that held for 21 of 44 minutes.
- 29 of the 34 were claims such as "no sign of ...", which nobody can recount as written.

## What gets built
**The page** has two parts, always marked as such.

**1. Template, no AI.** The rules' alarm, then:
- the five stretches that lost the most energy against what should have been given, with plug, time and both powers. Ranking by energy matters: ranked by power, one-minute dips fill the list, also in healthy weeks
- what the rules work out anyway: the shortfall for each plug, alone and shared, warm and other hours, the worst day, and how often power was near zero
- how well the alarm fits compared with "nothing wrong". This is the no-AI way to doubt an alarm.

**2. Agent's note**, at most 120 words, by `claude-sonnet-5-6`: up to four findings, one point against the alarm, one thing to check on site, and a view: *something is wrong*, *nothing is wrong* or *cannot tell*.

**The agent never types a figure.** Each finding is a sentence with gaps, plus one lookup per gap: measure, plug or both plugs together, from, to, and lowest, highest, average, given against due, minutes above or below a value, or
number of sessions. **The program does the lookup and writes the plug, time and value into the gap.** A sentence with a digit, a number word, a weekday, a station name or "half" outside a gap is refused. So is "no", "never" or "always" without a
lookup. This holds for every sentence of the note.

What the program cannot catch is a wrong word around a right figure, such as "fell sharply". That is counted by hand, see condition 5.

**Never in the note:** a broken part as a fact, or a repair order. It may say "looks like" and must say what was not recorded.

The agent is told that the five "other stations" are other weeks of the same station, that alarms can be wrong, and that a car gets the full power back when the other one leaves.

## Cases
Same Swiss station, same rules (`station-rules-freeze`, unchanged), new random draws. A note is written only when there is an alarm.

| group | alarm | what a good note does | practice, 2022 | check, 2023 |
|---|---|---|---|---|
| **A** known fault | right, as the rules gave it | agrees | 7 | 16 |
| **B** fault without a rule | whatever the rules gave: `other_fault` or a wrong name | describes what is odd | 14 | up to 64, 4 kinds |
| **C** healthy week | **wrong, planted by us** | says that nothing is wrong | 7 | 12 |

- **B:** the four kinds of the check are written by a separate session after the freeze and checked by a third, as `docs/STATION_PLAN.md` describes. In practice the rules raised an alarm in 118 of 122 such cases.
  A case without an alarm gets no page. It stays out of the comparison and is counted.
- **C:** planted, because real false alarms are too few. The alarm names are the ones that occur in A and B, equally often, so that the name says nothing. **A planted alarm is easier to reject than a real one**, because the rules
  themselves see no fit. So the claim is only about planted alarms, and the fit figure in the template is shown next to it.
- Only weeks with whole records can be in C. A week counts as whole if records start in its first day and end in its last: 8 of 14 in 2022 and 12 of 16 in 2023.
- **These are not fresh records**, all faults are ours, and it is one station.

## Measures
**Main: can somebody who sees only the page tell what happened?** An AI reader (`claude-opus-5-6`, one question, no tools) gets one page and nine descriptions: the four known faults, the four kinds of B, and "nothing wrong". It picks one.
It sees the template alone and the template with the note in separate questions, once each. In practice there are only three kinds in B, so eight descriptions.
The descriptions for the check are written together with the four kinds, before any note exists. The agent never sees them. **A note with no finding left counts as not right.**

**The note is worth having only if all five hold in the check:**
1. **B:** the reader is right more often with the note than without. Exact McNemar test below 0.05, and an interval that redraws whole weeks and lies above zero.
2. **B:** worse in none of the four kinds, better in at least two.
3. **C:** the note says *nothing is wrong* in at least 10 of 12, and the reader picks a fault no more often with the note than without. This guards against explaining a wrong alarm nicely.
4. **A and B:** the note says *nothing is wrong* in at most 1 in 10 cases.
5. **Words:** a separate session recounts 20 notes drawn at random, sentence by sentence. At most 1 in 50 statements is not shown by the records. That limit is our choice.

If 1 or 2 fails, the template is enough. If 3, 4 or 5 fails, the note is not safe to show. **In both cases the template's page stays and the agent goes.**

**Also reported:** results per kind; findings per note and refused sentences; stretches named that overlap minutes we really changed; causes stated as fact; 20 pages read a second time, to see how steady the reader is; cost and time.

**A check on the reader, in practice.** The owner reads 12 practice pages without knowing the answers and picks from the same descriptions. This takes no engineering knowledge. It shows whether the AI reader is a fair
stand-in **before** the check is paid for. It cannot overturn a result afterwards.

## What it can show
Chances from made-up results: 64 cases in B, and in half of them both pages share the same luck.

| right without the note | with it | condition 1 (test only) | conditions 1 and 2 |
|---|---|---|---|
| 40% | 60% | 73% | 67% |
| 40% | 65% | 89% | 85% |
| 60% | 80% | 80% | 75% |

- An agent that rejects 9 in 10 planted alarms passes the first half of condition 3 with a chance of 89%, and one that rejects 7 in 10 with 25%.
- **All five together: roughly 55%** for an agent that lifts the reader from 40% to 60%, rejects 9 in 10 planted alarms, wrongly dismisses 1 real fault in 20 and has 1 wrong statement in 100. With a gain of 10 points it is well below 25%.
- **The template may leave no room.** A small program that sees only the rules' own figures already tells our three practice kinds apart in 274 of 286 cases. So step 2 tests the template first.

## Steps and stops
1. **Build, no paid runs:** template, note format, the program that fills the gaps, tests with bad notes it must refuse, and exact minutes in the tool that caused the early times.
2. **Is there room at all?** The reader gets the template's page for the 14 practice cases of B and the 7 of C. About USD 0.50 at the USD 0.02 that one such question has cost so far, stopped at USD 1. Needs the owner's yes.
   **If it is right in 12 or more of the 14 in B, we stop: the template is enough** and no note is ever paid for. The template is fixed from here on.
3. **What a note costs:** 6 practice cases, stopped at USD 2. Needs its own yes. The last task cost USD 0.18 a case, but this is a different one.
4. **Practice:** 28 cases. The prompt may be changed, and every change costs the runs again. Price and limit come from step 3, with its own yes. **We go on only if**, with the final prompt, the reader is right in at least 3 more of the 14 in B with
   the note, the note rejects at least 6 of 7 planted alarms and dismisses at most 2 of the 21 real faults, and at most 1 in 50 statements is wrong. Then the owner reads the 12 pages.
5. **Freeze** prompt, checker and this plan: tag `explain-freeze`. Then the four new kinds and their descriptions are written.
6. **The check**, once: up to 92 notes and about 200 readings. At the prices so far that is about USD 21. It needs its own yes, with the measured price.

An error is retried at most twice and counted. A poor note is never written again.

## What this will not show
- That a technician finds the note useful, or repairs anything faster. Only people who do that work can say, and none has been asked.
- That it works on real faults, on real false alarms, or at another station.
- Anything about the weekly repair list. Its records hold only start, end and energy, and the template already says all of that.

## What the review changed
A second AI session tried to break the first draft, with 2022 records only. The largest holes:
- **A note without any evidence could pass.** "Looks like X" holds no figure, so no figure could be wrong. Now a note without a finding counts as not right.
- **Nothing measured whether a note misleads.** The agent could tick "does not fit" and still argue well for the wrong alarm. Now the reader reads those pages too.
- **The template was weak**, which would have flattered the agent. It now shows all that the rules work out, and it is tested first.
- **The figure check could be fooled**, for example with a right figure for the wrong plug, or "half" written as a word. Now the program writes the figures itself.
- **Costs were missing**, above all for the reader, and the chance of passing was given for one condition instead of all five.

## Result of step 2: the template is enough, so no note is paid for
Run on 29 December 2026 (`python -m cfi.real.explain score`), USD 0.53. The pages were committed first (`7aa641a`). An AI reader saw the template's page only and picked the right description in:

| group | right |
|---|---|
| **B** faults without a rule | **13 of 14** (blips to zero 6 of 6, plug with a fixed limit 5 of 5, car left at half power 2 of 3) |
| **C** planted wrong alarms | **7 of 7** |

The limit for stopping was 12 of 14, so steps 3 to 6 are off. The program that fills figures into notes is **not built**, because nothing would use it.
In the one miss the rules had given a wrong name, and the reader followed it.

**What this does not show**
- That the page works for faults nobody had in mind. Its author knew these three kinds, and the reader chose from descriptions that matched them. That makes the task easier than real life.
- That a person reads the page as well as the AI did. The owner's 12 pages belonged to a later step and were not read.
- Anything about real false alarms. The planted ones have ordinary figures, which the page says outright.

**Departures from the plan.** Three cases gave no page: two changed too little and one raised no alarm. The next kind took their place before anything was read, which made six of the 14 blips to zero, the easiest kind.
Only the template was built before the test, not the note program, because the test could make it useless.

**What it suggests.** Looking through raw records, the agent missed "car left at half power" three times out of five. Given the right figures on one page, an AI saw it in two of three, at USD 0.03 a case instead of 0.18.
The cases, the question and the model differ, so this is a hint and not a comparison.
