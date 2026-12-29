# Plan for the weekly repair list, and for what the agent adds to it

Written on 29 December 2026, before the list was built and before any agent was asked. It has two parts: checks that the list is correct,
and a check of whether the agent makes it better. `docs/EVERY_WEEK_PLAN.md` stays the plan for testing the ranking on new data.

## What the list is
Each Monday an operator gets the chargers most worth a visit from the week before, one in ten of those scored, with the reasons from the records.
- **Who is on it.** By default the chargers with the highest dead share: the share of sessions under 1 kWh or 3 minutes. An operator with at least
  26 earlier weeks of its own stop reasons can choose the session model instead. It looked better in Jiaxing and no better in Jeju, and neither is proven.
  The page always says which of the two was used.
- **Why it is on it.** Plain figures for each charger, next to the other chargers that week and to its own four weeks before.
- **What it never says.** Which part is broken. Start, end and energy cannot show that.

**When it is useful.** The model learns from stop reasons and then works without them. An operator that still gets a reliable reason for every
session should count those, and needs no model. The list is for the chargers or weeks where the reasons are missing.

## What this is not
All records here are practice records from Jiaxing and Jeju, 2020 and 2021. They were used to build the ranking. **Nothing below is a test on
new data, and it will not be reported as one.** The 20 Jiaxing chargers held back for the other project are left out everywhere, also as neighbours.
The records already scored in our first real-data test are not used.

## Part A: is the list correct? No paid runs
Every line must pass. One failure means the list is not finished.

| check | how |
|---|---|
| nothing from later weeks | delete every session that starts after the list's Sunday: the list must not change |
| stop reasons stay hidden | change the reasons of every week after the learning weeks: the list must not change |
| every figure is right | a second piece of code recomputes each figure from the operator's file |
| right number of chargers | one in ten of those scored that week, rounded, at least one |
| no private data | no account number in any output, only counts of customers |
| repeatable | the same input gives the same list twice |

**Result, 29 December 2026: every check passes** (`python -m cfi.real.repair_check --source jiaxing` or `jeju`, and again with `--model`). 121 lists with
1,189 chargers were counted again. The first three checks ran on 4 weeks each. The recount first disagreed in Jeju. The list was right: the recount had let in
chargers for buses and units with several plugs, which this project leaves out. Two things it does not cover: the model's score itself is not
worked out a second way, and Jeju sessions that ended with a communication error were removed beforehand, by their reason.

## Part B: does the agent add anything? Paid runs, only after the owner's yes

**Question.** The agent gets the same shortlist, scores and evidence as the list. Does it put the failing chargers higher than the model's own order does?

This is fairer than the first test. There the agent saw less than the trained model did, and only start, end and energy of six chargers.

**Records.** Jiaxing 2020 only: 72 chargers, 47 calendar weeks. Jeju is left out because there is nothing to gain: in the later weeks 17.2% of the alarms are right there at 10%,
and a perfect choice from a shortlist twice as long would reach 19.6%.
- **First 7 weeks: practice.** The prompt and tools may be changed here as often as needed.
- **Other 40 weeks: the check.** Run once, after the prompt, tools and code are committed and tagged `repair-list-freeze`.
- Each charger's score comes from models that never learned from that charger, the mean of three random splits. They did learn from other chargers in
  later weeks, which an operator could not do. That helps the model's side, not the agent's.

**Shortlist.** In each week, the 40% of chargers the model ranks highest: 972 charger-weeks, about 24 a week. One run handles one week and must
return all of them in order. The real list takes one in ten. We use a longer shortlist because a short one cannot show a gain (see "What it can show").

**Failing** means what it meant before: at least 20% of the sessions, and at least 3, ended by a charger fault. Every other week is not failing.

| method | what it gets |
|---|---|
| **model's order** (the one to beat) | the session model's score |
| **agent** | score, evidence and session list for each charger, through read-only tools. `claude-sonnet-5-6` |
| one question | the same evidence as text, asked once, no tools. Same model |
| dead share | the plain ranking, for comparison |

**Main measure: right order.** Take a failing and a not-failing charger from the same week's shortlist. How often does the method place the failing one higher?
Guessing gives 50%, the model's order 73.6%, dead share 65.7%. The figure is the agent's share minus the model's, over all 5,620 such pairs.
The 95% interval redraws whole chargers and whole weeks together, 2,000 times.
- **Clear gain:** the whole interval is above zero. The agent's order may then be offered as an option, and still needs a test on new data.
- **Clear loss:** the whole interval is below zero. **Anything else is "no clear difference".** In both cases the model keeps the order and the agent only writes the reasons.

**Also reported, not used to decide**
- Alarms that were right when each method flags its top half of the shortlist. The model: 60.2%. A perfect order: 85.2%.
- One question against the model's order, and against the agent.
- **First sessions to look at.** Each method names five sessions per flagged charger. How many did the operator book as a charger fault? This is the only direct check on the reasons.
- **Wrong figures.** The agent gives each figure as a name and a number, and a program compares it with the evidence. A wrong one is removed and counted.
  If more than 1 in 50 are wrong, a fixed template writes the reasons instead. That limit is our choice, not a sourced one.
- Five weeks, drawn with a fixed seed, are run twice more, to see how much the order moves.
- Cost and time per week.

**Rules for the runs**
- An error is retried at most twice and counted. A poor answer is never run again.
- Chargers the agent leaves out go to the end, in the model's order. A run without an answer keeps the model's order, as the tool would, and is counted.
- The agent never sees a stop reason, a label, an account number, a real charger number or a date.

## What it can show
Worked out with made-up agents before any real one was asked. Each adds some true knowledge of its own to the model's score.

| made-up agent: right order | alarms right | chance that we would see a clear gain |
|---|---|---|
| +2 points | 63% | about none |
| +5 points | 65% | 1 in 10 |
| +8 points | 68% | 8 in 10 |
| +11 points | 70% | almost certain |

- **Only a large gain can be seen**, from about 74% to 82%. "No clear difference" will not mean the agent adds nothing.
- With a shortlist of 20% it would take about 12 points. That is why the shortlist is 40%.
- **We expect "no clear difference".** The agent sees little that the model has not already used, and in the first test it did not beat a plain rule.

## What it would cost
The first test cost USD 0.08 a case at list price, with 6 chargers in each. A week here has about 24, so our guess is USD 0.30 to 0.80 a week for the agent.
1. **Practice:** 7 weeks, stopped at USD 10. It gives the real cost per week.
2. **The check:** 40 weeks, 10 repeats and the one-question runs. Our guess is USD 20 to 45. It needs its own yes, with the measured cost.

## Limits that will remain
- The label is what the operator's system wrote down. No engineer has checked it.
- Whether the reasons help a repair crew can only be judged by people who do that work. No figure here measures it.
- The model's inputs were picked while looking at all of 2020, so its order is flattered here. That makes it harder for the agent, not easier.
- Up to 30 failing and 30 healthy Jiaxing weeks from 2020 were used to practise the first agent, and facts from that year are in the earlier prompts. This prompt must not use figures from the 40 weeks.
- One operator, one country, one year.
