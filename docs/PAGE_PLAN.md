# Plan: the same figures, another judge

Written on 29 December 2026, before any page was read by an AI. It starts with practice on the 70 cases of `docs/STATION_PLAN.md`, step 3. **The real check came later the same day and found no clear difference: 111 of 143 against 110** (last section).

## Why
The agent searched the raw records and judged worse than we needed: 19 of 24 right, the station rules 22. It missed "car left at half power" three times out of five.
Given one page of worked-out figures, an AI saw that fault in two of three cases (`docs/EXPLAIN_PLAN.md`). The cases, the question and the model were different, so that was only a hint.

**The question now:** if ordinary code works out the figures and an AI only judges them, is it right more often than the fixed limits of the rules?

A published study points the same way: language models without special training are "remarkably bad at zero-shot time series reasoning"
([Merrill et al. 2024](https://arxiv.org/html/2404.11757), a preprint; we read the summary and one sentence of the introduction). It did not study chargers. It does not say that a page of figures solves the problem.

## What the AI gets
One page per case (`cfi/real/station_page.py`), one question, no tools: `claude-opus-5-6`, the reader of the last test. The same six labels and descriptions as the agent had. The page holds:
- on how many days there are records, and the same for the other weeks
- the five stretches that lost the most energy, as on the technician's page
- **every figure the rules decide with:** the gap between power given and due in eleven parts of the week, what is left of it if each of the three power faults is assumed, how much the best of them gains, and restarted sessions for each plug
- next to each figure, what is usual: the other weeks of 2022, and examples of weeks with that known fault. The rules' limits are made from the same numbers.

It does **not** show the rules' answer, their limits, or that any alarm was raised. The week being judged is in none of the figures it is compared with. The task says how sharing works: when one car leaves, the other can have all of it.

## Measure
Right answers over all 70 cases against the 61 of the rules. Each page is asked once. An error is asked again, twice at most. An answer that cannot be read counts as wrong.

**We go on only with at least 66 right**, the same lead of 5 that the agent needed. All 70 are asked whatever the result looks like on the way, because a page is cheap and a full count says more. The only stop is the limit of USD 3, approved by the owner. If it stops early, we do not go on.

| if the AI is really right in | chance of 66 or more |
|---|---|
| 87%, like the rules | 4% |
| 91% | 23% |
| 94% | 59% |
| 97% | 94% |

**Also reported:** each kind of fault, healthy weeks, how often it only repeats the rules, the 24 cases the agent had, and cost.

## If it passes
It earns a real check and nothing more: steps 4 and 5 of `docs/STATION_PLAN.md`, with this page and question frozen, four new kinds of fault written by a separate session, and the weeks of 2023. That needs its own yes.
If it fails, the rules keep the decision, and we do not try other wordings on these 70 cases until one passes.

## What this cannot show
- **Nothing here is a test result.** The author of the page knows the three practice kinds and where the agent failed, and 24 of these cases were seen before. That favours the AI. The rules were tuned on these weeks and kinds as well, which favours the rules.
- Whether a gain comes from the page or from the model. The agent was a different one (`claude-sonnet-5-6`).
- Anything about real faults or other stations. All faults here are ours, at one station.

The pages were built before this was committed. Fingerprint of `runs/page-practice/pages.json` (SHA-256): `9bbdecedddd286f9f232f4d3eaa4ccfa1b8d336b89a4e5e754d77d06b806a950`.

## Result: 66 of 70, exactly on the line
Run once on 29 December 2026 (`python -m cfi.real.station_page score`), after the plan was committed (`aa12014`). All 70 pages were answered at the first attempt, for USD 1.82 (USD 0.026 each).

| kind | cases | AI with the page | rules |
|---|---|---|---|
| known faults | 28 | 28 | 27 |
| plug with a fixed limit | 10 | 10 | 8 |
| car left at half power | 9 | 6 | 6 |
| blips to zero | 9 | 9 | 9 |
| healthy weeks | 14 | 13 | 11 |
| **all** | **70** | **66** | **61** |

The AI alone was right on 5 cases, the rules alone on none. **By the plan this earns the real check, and no more than that.**
- **It is not a clear difference:** exact McNemar p = 0.0625. The five cases come from four weeks. One answer less and we would have stopped. No page was asked twice, so we do not know how much the count moves from run to run.
- **It mostly agrees with the rules:** the same answer in 65 of 70 cases. In all four of its misses it gave the same wrong answer as the rules.
- **Car left at half power stays hard.** It missed 3 of 9, like the rules, so the page did not solve the kind that gave us the idea. We had hoped for that.
- On the 24 cases the agent had, the page got 24, the rules 22 and the agent 19. The agent was another model, and these cases were known when the page was made.

**Checked after the result: could the rules do as well with other limits?** We made their limits smaller and larger in 448 combinations and took the best with the answers in hand. It gets 62 (`python -m cfi.real.station_page limits`).
So the gain does not come from limits that are merely too tight or too loose. A better set of rules or a small trained model on the same figures was not tried.

**Next, only with its own yes:** steps 4 and 5 of `docs/STATION_PLAN.md`: 144 cases and 20 repeats, about USD 4.30 at this price. If the AI is really right in 94% of cases, the chance of a clear gain there is about 45%.

## The real check: fixed before the new faults exist
Approved by the owner on 29 December 2026, for at most USD 6 of paid questions. Tag `page-check-freeze`. From here on the page, the question, the rules and the scoring (`cfi/real/page_check.py`) do not change.

- **Cases:** each of the 16 weeks of 2023 as measured, with each of the four known faults, and with each of four new kinds. That is 144 if every fault changes enough. A week where it does not makes no case and is counted. New random draws.
- **Judges:** the AI with the page (`claude-opus-5-6`, one question, no tools) and the frozen station rules. This replaces the agent of the station plan, which was stopped. The limits of the rules and the "other weeks" on the page both come from all 14 weeks of 2022.
- **Main measure:** right answers over all cases. A missing answer is wrong. Nothing is scored before every page has been asked.
- **A clear gain needs all four**, unchanged from the station plan: exact McNemar p below 0.05; an interval that redraws whole weeks and lies above zero; at most one false alarm more than the rules; more right than the rules in at least three of the four new kinds.
  Anything else is reported as "no clear difference".
- **Also reported:** every kind, known and new faults apart, false alarms, how often the AI only repeats the rules, and 20 cases drawn at random and asked twice.
- **Who writes the new kinds:** a separate AI session. It gets the columns, the four known faults and the 2022 records, needs a published source for each kind, and is told not to open this project. It does not see the page, the question, the rules or our practice kinds.
- **Who checks them:** a third session, also without the methods. Each kind must be sourced, visible in the records, and different from the known faults and from a limit set on purpose.
  Added here, before any kind exists: it must also differ from our three practice kinds, because the rules and the page were made with those in mind. A kind that fails is written anew.
- No kind is changed or dropped after a method has answered a case with it.

**Known beforehand, and in favour of the AI:** the look back showed that the frozen rules call 4 of the 16 healthy weeks of 2023 `other_fault`. The page was made after that, though not with those weeks. So a lead that comes only from healthy weeks would say little about new faults, which is why the fourth condition is there.
**Also in its favour or not, we cannot tell:** the new kinds are written by the same family of AI that judges them.

The chances stay those of the station plan: about 45% for a clear gain if the AI is really right in 94% of cases and the rules in 87%.

**Built before anything was asked:** 143 cases, because the lost module changed too little in the week of 10 April 2023. The four new kinds are in `docs/NEW_FAULTS.md`.
Fingerprint of `runs/page-check/cases.json` with every page and every answer of the rules (SHA-256): `d992a4729bb272be8a0c247609ce80dbef3f8392dfcdad2de0c1b2c140a5d8cc`.

## Result of the real check: no clear difference
Run once on 29 December 2026 (`python -m cfi.real.page_check score`). All 163 questions were answered at the first attempt, for USD 3.77.

| kind | cases | AI with the page | rules |
|---|---|---|---|
| known faults | 63 | 62 | 55 |
| healthy weeks | 16 | 15 | 12 |
| new: faulty current sensor | 16 | 16 | 15 |
| new: slow power ramp | 16 | 16 | 16 |
| new: plug out of service | 16 | **1** | 7 |
| new: card swipe stops the other plug | 16 | **1** | 5 |
| **all** | **143** | **111** | **110** |

| condition for a clear gain | met? |
|---|---|
| exact McNemar p below 0.05 | no: 11 cases against 10, p = 1.0 |
| interval above zero, whole weeks redrawn | no: from 4 points behind to 6 ahead |
| at most one false alarm more | yes: 1 against 4 |
| ahead in at least three of the four new kinds | no: in one, by one case |

**The lead from practice did not hold.** On the four new kinds together the AI got 34 of 64 and the rules 43.

**Why both failed on the same two kinds.** In those faults no power is missing while a car charges. What is missing is the charging itself: sessions that never come, or end early. The page and the rules
only compare power given with power due. So the figures looked healthy, and the AI said so, 29 times out of 32. The records do show these faults, as the checker measured. **Our page left the evidence out.** An AI that judges a page
cannot see more than the program put on it.

**The rules did not really see them either.** Of their 12 right answers there, 8 are in the four weeks that they call `other_fault` even without any fault. (Looked up after the score.)

**Where the page does hold the evidence, the AI judged well:** 77 of 79 known faults and healthy weeks against 67, with 1 false alarm instead of 4. That split was made after the score was seen, so it is a lead to follow and not a result.
It gave the same answer both times on all 20 repeated cases.

**What this does not show:** anything about real faults, other stations, or an AI that can look at the records itself. The agent was not asked about these cases, so we do not know whether it would have noticed the missing sessions.

The weeks of 2023 and these four kinds are now used. Adding figures on sessions to the page is an obvious step, but trying that on these cases would be practice and never a second check.
