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

## First version: not good enough
Run on 29 December 2026, commit `2474f0a`, draws 0 to 2.

| condition | outcome |
|---|---|
| 1. healthy weeks | holds: 4 false alarms of 14 instead of 3. The new one is the week of 7 November 2022, with a quiet spell of 50 hours |
| 2. the two missed kinds, at least 70% each | **fails:** plug out of service 31 of 42 (74%, before 7), card swipe 27 of 42 (64%, before 7) |
| 3. nothing else gets worse | holds: no case lost |

**Why the card swipe was missed:** we counted stopped charges for each plug. Often fewer than ten charges were running, and in the one odd healthy week 6 of 11 stopped by chance, which pushed the limit up to 60%.

## Second version: one change, written down before it was run
The stopped charges of both plugs are counted together, because the fault sits in what the two plugs share. In healthy weeks that share is at most 6 of 18. Nothing else changes.
**This is tuning.** The plan allowed changes after condition 1 failed and said nothing about condition 2, so this goes beyond it. To be a little fairer, the second version is judged on new random draws (3 to 5) by the same three conditions. If it fails again,
we stop there and do not try a third.

## Result of the second version: all three conditions hold
Run on 29 December 2026 (`python -m cfi.real.session_figures --first 3`), without AI and without cost.

| 2022 weeks, draws 3 to 5 | cases | rules before | rules with session figures |
|---|---|---|---|
| plug out of service | 42 | 9 | 33 (79%) |
| card swipe stops the other plug | 42 | 7 | 37 (88%) |
| the nine other kinds | 369 | 340 | 340 |
| healthy weeks | 14 | 11 | 10 |

- **The price is one more false alarm:** the week of 7 November 2022. One plug was quiet for 50 hours while 17 cars in a row used the other. Nobody knows whether it was out of order. We count it as healthy because we added nothing.
- **Seven of the nine missed plug outages were called healthy.** They look like an ordinary quiet spell. A person could not tell either from these records.
- The healthy weeks are the same 14 in both versions, so condition 1 was not tested afresh.
- **All of this is practice.** We knew both faults, made figures for them and changed one after a look at the misses. It shows that the repair works on the faults it was made for.

## Asking the AI: fixed before any page was asked
Written on 30 December 2026, after the owner's yes to at most USD 3. Code: `cfi/real/fuller_pages.py`.

- **Cases:** 70 from the 14 weeks of 2022, with a new random draw (6). From each week: as measured, both missed kinds, one known kind and one of the other two new kinds, taking turns.
- **Asked once per page**, with the question of the real check word for word. Only a technical error is asked again.
- **Compared with** the rules with session figures on the same cases. The rules without them are shown as well.

The AI reads the new figures well enough if all three hold:
1. **Healthy weeks:** at most 2 false alarms of 14. With the old page it raised 1 on the same weeks.
2. **The two missed kinds:** at least 70% of each, so 10 of 14.
3. **The other 28 faults:** at most 2 fewer right than the new rules.

Whatever comes out, the question and the page are not changed and asked again on these weeks. It stays practice: a lead over the rules here is no result.

Fingerprint (SHA-256) of the 70 cases, pages and rule answers: `4493798b5dbce4f6effca2d2a47a446d050b61c22c803a2dcaeaf89df853d852`.

## Result with the AI: all three conditions hold, no clear lead over the rules
Run once on 30 December 2026, commit `be0541a`, 70 answers without an error, USD 1.98 at list price.

| 2022 weeks, draw 6 | cases | AI, fuller page | rules with session figures | rules without |
|---|---|---|---|---|
| healthy weeks | 14 | 12 | 10 | 11 |
| plug out of service | 14 | 12 | 12 | 5 |
| card swipe stops the other plug | 14 | 11 | 11 | 2 |
| four known kinds | 14 | 14 | 13 | 13 |
| the other two new kinds | 14 | 14 | 14 | 14 |
| **all** | **70** | **63** | **60** | **45** |

- **Conditions:** 2 false alarms (limit 2); 86% and 79% of the two missed kinds (limit 70%); 28 of 28 other faults against 27.
- **AI against the new rules:** 6 cases only the AI had right, 3 only the rules, p = 0.51. That is no clear difference, and this was practice.
- **The hits have the right reason.** In all 23 the AI names the long quiet spell or the charges that end when a car arrives.
- **The two false alarms:** the week of 11 July, which it also flagged with the old page, and the week of 7 November with the 50 hour quiet spell. The first condition was therefore met with nothing to spare.
- **The five misses** were all called healthy. In two (card swipe, 13 June; plug out of service, 16 May) the AI saw that a figure was beyond the other weeks and judged it too small to matter. In the first, 40% of 15 charges had stopped, against at most 33%. The rules caught both.
- **Not measured:** the AI on the old page for these same 28 cases. In the real check it had 2 of 32 of these two kinds, on other weeks.

What it shows: given the missing figures, the AI uses them. The gap in the real check was in the page. It does not show that the AI finds unexpected faults better than rules. That needs records nobody here has used.
