# Plan: the same figures, another judge

Written on 29 December 2026, before any page was read by an AI. Practice only, on the 70 cases of `docs/STATION_PLAN.md`, step 3.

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
