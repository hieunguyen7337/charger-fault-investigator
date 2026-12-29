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
| nothing from later weeks | read the operator's file as if it ended on the list's Sunday: the list must not change |
| stop reasons stay hidden | change the outcome of every session after the learning weeks: the list must not change |
| every figure is right | a second piece of code recounts each figure and each named session from the operator's file |
| scores and order are right | dead share: part of the recount. Session model: one model over the whole period must give the same chargers, order and scores |
| right number of chargers | one in ten of those scored that week, rounded, at least one |
| no private data | give every account a new, unmistakable name: the list must not change, and must show none of them |
| repeatable | the same input gives the same list twice |

**Result, 29 December 2026: every check passes** (`python -m cfi.real.repair_check --source jiaxing` or `jeju`, and again with `--model`). 121 lists with
1,189 listed chargers were counted again. The checks on later weeks, stop reasons, private data and repeatability ran on 4 weeks for each kind of list.
The first recount disagreed in Jeju. The list was right: the recount had let in chargers for buses and units with several plugs, which this project leaves out.
Two limits: the second model run shares its input code with the first, and Jeju sessions that ended with a communication error were removed beforehand, by their
reason. Jeju has no accounts, so the private data check means little there.

## Part B: does the agent add anything? Paid runs, only after the owner's yes

**On hold.** After the review below this check could only show a very large gain, so we do not advise paying for it on these records.
The design is kept here in case richer records turn up.

**Question.** The agent gets the same shortlist, scores and evidence as the list. Does it put the failing chargers higher than the model's own order does?

This is fairer than the first test. There the agent saw less than the trained model did, and only start, end and energy of six chargers.

**Records.** Jiaxing 2020 only: 72 chargers, 47 calendar weeks. Jeju is left out because there is nothing to gain: in the later weeks 17.2% of the alarms are right there at 10%,
and a perfect choice from a shortlist twice as long would reach 19.6%.
- **Weeks 1 to 7: not used.** Few chargers were busy enough: 3 to 15 on the shortlist. **Weeks 8 to 12: practice.** The prompt and tools may be changed here as often as needed.
- **Weeks 13 to 47: the check**, 35 weeks with 22 to 27 chargers on the shortlist. Run once, after the prompt, tools and code are committed and tagged `repair-list-freeze`.
- Each charger's score, and the chance shown for each of its sessions, come from models that never learned from that charger, the mean of three random splits.
  This is still to be built: the list itself uses one model taught on the first 26 weeks. The models did learn from other chargers in later weeks. That helps both
  sides, as the agent sees the same scores, so neither figure is what an operator would get.

**Shortlist.** In each week, the 40% of chargers the model ranks highest: 871 charger-weeks, about 25 a week. One run handles one week and must
return all of them in order. The real list takes one in ten. We use a longer shortlist because a short one cannot show a gain (see "What it can show").

**Failing** means what it meant before: at least 20% of the sessions, and at least 3, ended by a charger fault. Every other week is not failing.

| method | what it gets |
|---|---|
| **model's order** (the one to beat) | the session model's score |
| **agent** | score, evidence and session list for each charger, through read-only tools. `claude-sonnet-5-6` |
| one question | the same evidence as text, asked once, no tools. Same model |
| dead share | the plain ranking, for comparison |

**Main measure: right order.** Take a failing and a not-failing charger from the same week's shortlist. How often does the method place the failing one higher?
Guessing gives 50%, the model's order 74.4%, dead share 65.8%. The figure is the agent's share minus the model's, over all 5,160 such pairs.
The 95% interval redraws whole chargers and whole weeks together, 2,000 times.
- **Clear gain:** the whole interval is above zero. The agent's order may then be offered as an option, and still needs a test on new data.
- **Clear loss:** the whole interval is below zero. **Anything else is "no clear difference".** In both cases the model keeps the order and the agent only writes the reasons.

**Also reported, not used to decide**
- Alarms that were right when each method flags 20% of all chargers scored that week, rounded, from the top of its order. The model: 60.4%. A perfect order: 84.9%.
- One question against the model's order, and against the agent.
- **First sessions to look at.** Each method names five sessions per flagged charger. How many did the operator book as a charger fault? Dead share names the emptiest, and the figure is per session named, as it may have fewer than five. This is the only direct check on the reasons.
- **Wrong figures.** The agent gives each figure as a name and a number, and a program compares it with the evidence. A wrong one is removed and counted.
  If more than 1 in 50 are wrong, a fixed template writes the reasons instead. That limit is our choice, not a sourced one.
- Five weeks, drawn with a fixed seed, are run twice more, to see how much the order moves. The first run is the one that counts.
- Cost and time per week.

**Rules for the runs**
- An error is retried at most twice and counted. A poor answer is never run again.
- Chargers the agent leaves out go to the end, in the model's order. A run without an answer keeps the model's order, as the tool would, and is counted.
- The agent never sees a stop reason, a label, an account number, a real charger number or a date. Times are shown as weekday and hour.
- Equal scores are ordered by kind of charger, then charger number, before names are hidden.

## What it can show
Worked out with made-up agents before any real one was asked. Each adds some true knowledge of its own to the model's score. The chance depends on whether
its mistakes come and go or stay with the same charger every week. The truth is probably in between.

| made-up agent: right order | alarms right | chance of a clear gain, mistakes come and go | half and half | mistakes stay with the charger |
|---|---|---|---|---|
| +2 points | 62% | none | none | 3% |
| +4 points | 64% | 3% | 13% | 18% |
| +8 points | 67% | 53% | 37% | 33% |
| +11 points | 70% | 100% | 85% | 63% |
| +14 points | 72% | 100% | 95% | 82% |

Each figure comes from 60 made-up agents, so it can be off by about 13 points.
- **Only a very large gain can be seen**, from about 74% to between 85% and 88%. "No clear difference" would not mean the agent adds nothing.
- **We expect "no clear difference".** The agent sees little that the model has not already used, and in the first test it did not beat a plain rule.

## What it would cost
The first test cost USD 0.08 a case at list price, with 6 chargers in each. A week here has about 25 with 1,200 sessions, so our guess is USD 0.30 to 0.80 a week for the agent.
1. **Practice:** 5 weeks, stopped at USD 10. It gives the real cost per week, to be scaled by the number of sessions.
2. **The check:** 35 weeks, 10 repeats and the one-question runs. Our guess is USD 20 to 45. It needs its own yes, with the measured cost.

## Limits that will remain
- The label is what the operator's system wrote down. No engineer has checked it.
- Whether the reasons help a repair crew can only be judged by people who do that work. No figure here measures it.
- The model's inputs were picked while looking at all of 2020, so its order is flattered here. That makes it harder for the agent, not easier.
- Up to 30 failing and 30 healthy Jiaxing weeks from 2020 were used to practise the first agent, and facts from that year are in the earlier prompts. This prompt must not use figures from the 35 weeks.
- One operator, one country, one year.

## What the review changed
A second AI session tried to break the first version (commit `17dbf3c`) the same day. It could not make the list use later weeks, hidden reasons or held-back chargers. It did find:
- **Three checks were too weak.** The one for account numbers skipped short ones, which cover 69% of the sessions. The one for later weeks could not
  fail, because the list cuts them off itself. The recount missed swapped chargers and wrong sessions. All three were rebuilt, and tests now give the recount and
  the check for later weeks wrong lists that they must catch.
- **Four sentences could mislead.** The largest: "after such a session the same customer started again" also counted sessions that had begun while the short one
  was still running, 269 of 2,957. They no longer count, and the text says "account", as one account may be several cars. "The weeks before" now needs 15 earlier
  sessions, and "usually takes" needs 5.
- **Part B promised too much.** The first 7 weeks are far smaller than the others, so practice there would have misled us on cost. The table above assumed that an agent's mistakes never stay with
  one charger, which put an 8 point gain at 8 in 10.
