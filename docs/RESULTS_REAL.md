# Results on recorded sessions from real chargers

Plan, written before the test periods were read: `docs/REAL_DATA_PLAN.md`. Each method answered every case once, on 28 and 29 December 2026.
The question: with the operator's stop reasons hidden, can a method tell a charger that was failing that week from a healthy one?

## Answer
1. **Rule against agent: no clear difference.** On 120 cases the fixed rule got 99 and the agent 93 (exact McNemar p = 0.26).
2. **No other method clearly beat the rule on those cases either.** The best got 106 (Opus, asked once with facts about earlier weeks).
   Before correcting for 15 comparisons p was 0.065, after it 0.79.
3. **What a language model is told mattered more than which one it is.** Three lines of facts about earlier weeks took Sonnet from 86 to 103 and Haiku
   from 87 to 100. Between Haiku, Sonnet, Opus and Gemini Helium with the same facts, the range was 100 to 106.
4. **The trained model beat the rule on clear Jiaxing weeks only. On every week it did not** (corrected 29 December, see below). On the 929
   clear weeks it found 641 of 695 failing weeks and the rule 443. But three of four Jiaxing weeks are unclear and were left out of that table.
   With them back in, and as many alarms as the rule raises, 41% of the model's alarms were right and 42% of the rule's.
5. **Some failures cannot be seen in this data.** 8 of the 60 failing cases were missed by all nine methods compared. At most 1 session in
   20 of those weeks ended early, so start, end and energy look normal.

Points 3 to 5, and the correction, rest on comparisons chosen after the scores were seen (`python -m cfi.real.after`). They explain the result. They are not tests of it.

## Which method to use
| need | choice | why |
|---|---|---|
| flag failing chargers | the rule | free, instant, explainable, and nothing clearly beat it, on the 120 cases or on every week |
| labelled history from the same chargers | not the trained model as built | it was taught on clear weeks only and flags 61% of the unclear ones; taught on every week it was no better in practice than a plain ranking (`docs/EVERY_WEEK_PLAN.md`) |
| a written reason for a person | one question to a language model, with facts about earlier weeks | about as good as the trained model on these cases, about USD 0.01 each with Sonnet |
| questions that need looking around in the records | agent with tools | no gain on these simple records, at about USD 0.08 a case; no clear gain on richer ones either once the rules fit the station, see EPFL below |

## Tables
<!-- tables: begin -->
### The main test: rule against agent

| set | method | correct | 95% interval | faults found | healthy cleared | unsure | missing |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Jeju | rule | 53/60 = 88.3% | 78 to 94 | 23/30 | 30/30 | 0 | 0 |
| Jeju | agent | 49/60 = 81.7% | 70 to 89 | 19/30 | 30/30 | 0 | 0 |
| Jiaxing | rule | 46/60 = 76.7% | 65 to 86 | 17/30 | 29/30 | 0 | 0 |
| Jiaxing | agent | 44/60 = 73.3% | 61 to 83 | 15/30 | 29/30 | 0 | 0 |
| EPFL | rule | 20/31 = 64.5% | 47 to 79 | 4/15 | 16/16 | 0 | 0 |
| EPFL | agent | 31/31 = 100.0% | 89 to 100 | 15/15 | 16/16 | 0 | 0 |

Jeju and Jiaxing together: the agent alone was right on 7 cases, the rule alone on 13. Exact McNemar p = 0.263.

### Every method on the same 120 cases

| method | kind | correct | 95% interval | Jeju | Jiaxing | faults found | healthy cleared | against the rule | p | p, corrected |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| opus-informed | asked once | 106/120 = 88.3% | 81 to 93 | 53/60 | 53/60 | 49/60 | 57/60 | +9 -2 | 0.065 | 0.785 |
| logistic | trained | 105/120 = 87.5% | 80 to 92 | 52/60 | 53/60 | 47/60 | 58/60 | +11 -5 | 0.210 | 1.000 |
| boosting-history | trained | 105/120 = 87.5% | 80 to 92 | 52/60 | 53/60 | 47/60 | 58/60 | +10 -4 | 0.180 | 1.000 |
| sonnet-informed-ml | mixed | 104/120 = 86.7% | 79 to 92 | 53/60 | 51/60 | 48/60 | 56/60 | +9 -4 | 0.267 | 1.000 |
| vote | mixed | 104/120 = 86.7% | 79 to 92 | 52/60 | 52/60 | 46/60 | 58/60 | +8 -3 | 0.227 | 1.000 |
| sonnet-informed | asked once | 103/120 = 85.8% | 78 to 91 | 53/60 | 50/60 | 46/60 | 57/60 | +9 -5 | 0.424 | 1.000 |
| boosting | trained | 103/120 = 85.8% | 78 to 91 | 51/60 | 52/60 | 47/60 | 56/60 | +11 -7 | 0.481 | 1.000 |
| gate-sonnet-informed | mixed | 103/120 = 85.8% | 78 to 91 | 52/60 | 51/60 | 47/60 | 56/60 | +9 -5 | 0.424 | 1.000 |
| gate-agent | mixed | 103/120 = 85.8% | 78 to 91 | 51/60 | 52/60 | 45/60 | 58/60 | +10 -6 | 0.454 | 1.000 |
| gemini-helium-informed | asked once | 102/120 = 85.0% | 78 to 90 | 51/60 | 51/60 | 52/60 | 50/60 | +12 -9 | 0.664 | 1.000 |
| haiku-informed | asked once | 100/120 = 83.3% | 76 to 89 | 48/60 | 52/60 | 48/60 | 52/60 | +9 -8 | 1.000 | 1.000 |
| rule | fixed rule | 99/120 = 82.5% | 75 to 88 | 53/60 | 46/60 | 40/60 | 59/60 |  |  |  |
| agent | agent with tools | 93/120 = 77.5% | 69 to 84 | 49/60 | 44/60 | 34/60 | 59/60 | +7 -13 | 0.263 |  |
| boosting-jeju-only | trained | 93/120 = 77.5% | 69 to 84 | 51/60 | 42/60 | 33/60 | 60/60 | +4 -10 | 0.180 | 1.000 |
| haiku | asked once | 87/120 = 72.5% | 64 to 80 | 45/60 | 42/60 | 34/60 | 53/60 | +5 -17 | 0.017 | 0.220 |
| sonnet | asked once | 86/120 = 71.7% | 63 to 79 | 45/60 | 41/60 | 27/60 | 59/60 | +4 -17 | 0.007 | 0.101 |
| gemini-neon-informed | asked once | 64/120 = 53.3% | 44 to 62 | 49/60 | 15/60 | 30/60 | 34/60 | +3 -38 | under 0.001 | under 0.001 |

### Every labelled charger-week (unclear weeks left out)

| set | method | failing weeks found | false alarms | alarms that were right | ROC AUC |
| --- | --- | --- | --- | --- | --- |
| Jeju | rule | 64/78 = 82% | 141/3062 = 4.6% | 31% |  |
| Jeju | logistic | 62/78 = 79% | 160/3062 = 5.2% | 28% | 0.924 |
| Jeju | boosting | 61/78 = 78% | 127/3062 = 4.1% | 32% | 0.920 |
| Jeju | boosting-history | 62/78 = 79% | 113/3062 = 3.7% | 35% | 0.921 |
| Jeju | boosting-jeju-only | 61/78 = 78% | 57/3062 = 1.9% | 52% | 0.925 |
| Jiaxing | rule | 443/695 = 64% | 4/234 = 1.7% | 99% |  |
| Jiaxing | logistic | 614/695 = 88% | 11/234 = 4.7% | 98% | 0.969 |
| Jiaxing | boosting | 638/695 = 92% | 18/234 = 7.7% | 97% | 0.969 |
| Jiaxing | boosting-history | 641/695 = 92% | 12/234 = 5.1% | 98% | 0.976 |
| Jiaxing | boosting-jeju-only | 412/695 = 59% | 4/234 = 1.7% | 99% | 0.930 |

### Jiaxing with the stricter label (17 cases dropped)

| method | correct | 95% interval | faults found | healthy cleared | p against the rule, not corrected |
| --- | --- | --- | --- | --- | --- |
| haiku-informed | 39/43 = 90.7% | 78 to 96 | 11/13 | 28/30 | 0.688 |
| opus-informed | 39/43 = 90.7% | 78 to 96 | 12/13 | 27/30 | 0.688 |
| logistic | 39/43 = 90.7% | 78 to 96 | 11/13 | 28/30 | 0.727 |
| boosting-history | 39/43 = 90.7% | 78 to 96 | 11/13 | 28/30 | 0.727 |
| gate-agent | 39/43 = 90.7% | 78 to 96 | 11/13 | 28/30 | 0.727 |
| vote | 39/43 = 90.7% | 78 to 96 | 11/13 | 28/30 | 0.688 |
| sonnet-informed | 38/43 = 88.4% | 76 to 95 | 11/13 | 27/30 | 1.000 |
| rule | 37/43 = 86.0% | 73 to 93 | 8/13 | 29/30 |  |
| agent | 37/43 = 86.0% | 73 to 93 | 8/13 | 29/30 | 1.000 |
| sonnet | 37/43 = 86.0% | 73 to 93 | 8/13 | 29/30 | 1.000 |
| sonnet-informed-ml | 37/43 = 86.0% | 73 to 93 | 11/13 | 26/30 | 1.000 |
| boosting | 37/43 = 86.0% | 73 to 93 | 11/13 | 26/30 | 1.000 |
| gate-sonnet-informed | 37/43 = 86.0% | 73 to 93 | 11/13 | 26/30 | 1.000 |
| gemini-helium-informed | 36/43 = 83.7% | 70 to 92 | 12/13 | 24/30 | 1.000 |
| haiku | 35/43 = 81.4% | 67 to 90 | 7/13 | 28/30 | 0.727 |
| boosting-jeju-only | 35/43 = 81.4% | 67 to 90 | 5/13 | 30/30 | 0.688 |
| gemini-neon-informed | 11/43 = 25.6% | 15 to 40 | 2/13 | 9/30 | under 0.001 |

### Does the agent repeat itself?

| set | all three runs gave the same label | missing answers |
| --- | --- | --- |
| Jeju | 9/10 | 0 |
| Jiaxing | 9/10 | 0 |

### Cost and speed

| method | cases | USD at list price | seconds per case | asked again after an error | still an error |
| --- | --- | --- | --- | --- | --- |
| agent | 120 | 9.20 | 21.6 | 0 | 0 |
| haiku | 120 | 0.13 | 7.8 | 0 | 0 |
| sonnet | 120 | 1.47 | 5.5 | 0 | 0 |
| haiku-informed | 120 | 0.17 | 10.3 | 0 | 0 |
| sonnet-informed | 120 | 1.40 | 4.6 | 0 | 0 |
| opus-informed | 120 | 2.76 | 4.4 | 0 | 0 |
| gemini-helium-informed | 120 | not reported | 45.2 | 0 | 0 |
| gemini-neon-informed | 120 | not reported | 63.5 | 101 | 49 |
| sonnet-informed-ml | 120 | 1.36 | 4.2 | 0 | 0 |
<!-- tables: end -->

How to read them: "unsure" is `insufficient_evidence`. It counts as not correct, but not as a false alarm. The corrected p allows for the
number of comparisons (Holm). Method names are explained in the plan.

## Correction: every week, also the unclear ones
A week counts as failing from 20% charger faults and as healthy only without any abnormal ending. The table of labelled weeks leaves out
everything in between, and the first version of this page drew too much from it: it said that a trained model is worth it where there is local history.
Another AI session pointed this out on 29 December 2026, after the results were written up. We checked it with a script of our own
(`python -m cfi.real.everyweek`). "Right" means that the week was failing by the same definition; every other week counts as a wrong alarm.

| Jiaxing | weeks | method | alarms | alarms right | failing weeks found | ROC AUC, clear weeks | ROC AUC, every week |
|---|---|---|---|---|---|---|---|
| test period, 2021 | 3,035 | rule | 777 | 42% | 62% | | |
| | | model as published, same number of alarms | 777 | 41% | 61% | 0.975 | 0.799 |
| | | model as published, its own cut-off | 1,909 | 25% | 92% | | |
| practice, 2020 | 3,363 | rule | 792 | 53% | 54% | | |
| | | model as published, same number of alarms | 792 | 51% | 53% | 0.966 | 0.799 |
| | | model as published, its own cut-off | 2,182 | 32% | 91% | | |
| | | trained on every week, same number of alarms | 792 | 58% | 60% | 0.937 | 0.846 |

- In Jeju little changes, because most weeks there are clean: at 279 alarms each, 20% are right for both the rule and the model.
- Some of these "wrong" alarms are at chargers with some faults, but under one session in five. They are not all false in the everyday sense.
- The test period had been used, so this is a check of a published figure and not a new test. It leaves out 20 Jiaxing and part of the Jeju
  chargers, which another project keeps closed for a question of its own. The last row is an idea chosen on practice data. Its lead did not last in
  practice either: when 10% of the chargers are flagged each week, ranking them by the share of very short or nearly empty sessions finds as many (31.3% against 30.4%).
- The 120 cases were drawn from clear weeks too. So neither the rule, the agent nor any language model has been scored on unclear cases there.

## EPFL: real power data with a fault we added
The agent got 31 of 31 and the simulator's rules 20 of 31 (agent alone right on 11, rules alone on 0, p = 0.001). The records are a real
station's, but the lost power module is ours. So this shows that the agent can use minute-by-minute power data where fixed thresholds
from another setting fail. It does not show that it finds real lost modules.

**Correction, 29 December 2026: most of that lead came from weak rules.** The rules had been set up in our simulator. Rules made for this station, with limits from 2022 only,
get 29 of the same 31 right: every lost module, and 14 of 16 healthy weeks. Against them the agent alone is right on 2 cases and the rules alone on 0 (exact McNemar p = 0.5), so
there is no clear difference. This is a look back at cases that had been scored before, not a new test (`python -m cfi.real.station --look-back`).
What the agent did do is reach its result without anyone writing rules for the station.
The added fault also had a flaw: in 5 of the 15 faulty cases both plugs showed exactly the same power in 6 or more minutes, which happened in no healthy case. A search of the
agent's written reasons found none that mention it, but that does not prove it had no effect. 
A follow-up with more kinds of fault stopped in practice: the agent got 19 of 24 and the rules 22 (`docs/STATION_PLAN.md`).

## Follow-up figures
| question | figure |
|---|---|
| trained model minus rule, every labelled week, mean of faults found and healthy cleared | Jeju -0.8 points (95%: -3.5 to +0.6), Jiaxing +12.5 points (+9.5 to +16.0) |
| same model with and without the three facts, 120 cases | Sonnet: 19 cases better, 2 worse. Haiku: 19 better, 6 worse |
| share of early-ended sessions in the 8 cases everyone missed | 0 to 5.3% |
| trained on Jeju alone, used in Jiaxing | found 412 of 695, fewer than the rule's 443: training did not carry over |

The intervals redraw whole chargers (1,000 times), because weeks of the same charger are alike.

## Limits
- The label is the operator's stop reason, not an engineer's finding. Two Jiaxing causes may be the car's side; the stricter table drops them.
- **Some failures booked to a Jiaxing charger follow the customer account.** Another project tested this once on records from August 2021 on,
  with a plan written first. Among failed sessions, an account's earlier failures at other chargers help to tell "BMS failure" (the car's
  battery system) from other causes: within-charger AUC 0.753, against 0.551 for a control that uses other accounts' failures at the same past
  chargers (gain 0.201, p < 0.001, 52 chargers; the interval by account also lies above zero). Counting only failures at other sites, the gain is
  smaller (0.110). The other seven causes tested point the same way. Causes compete for the same failures,
  so those are not seven separate proofs, but on practice records they still do so with "BMS failure" left out altogether. All 52 chargers
  had earlier records in the practice data, so this too is a test of later dates, not of new chargers. It does not prove a fault in the car:
  an account can be a fleet, or a way of using the charger. No score above changes, and the stricter table already leaves "BMS failure" out.
- One account seldom makes a week "failing". In the 773 failing practice weeks a median of 8 accounts had failures, one account had over half
  of them in 44, and 675 stay failing if an account counts once a day.
- **Only clear weeks were scored in the main tables.** In Jiaxing 2,960 of 3,889 weeks were neither clearly failing nor clean, and were left out
  (Jeju: 902 of 4,042). Real use would meet them, and there the trained model loses its lead: see the correction above.
- Jeju's communication errors were left out before weeks were labelled, because of a placeholder in the energy column. In practice 499 of 4,980
  "healthy" weeks had at least one, and in 51 they were at least 3 and a fifth of the sessions. Some of those weeks may not have been healthy.
- Healthy weeks here had no abnormal ending at all, so they are cleaner than an average good week.
- In Jeju, failing weeks are rare. About two of three alarms from the rule were wrong (31% right). The best trained model there reached 52%.
- **This is a test of later dates, not of new chargers.** 113 of the 120 cases, and 3,743 of the 4,069 labelled test weeks, are at chargers
  whose earlier labelled weeks the models learned from. They get no charger identity, but chargers have habits. On practice data, scored
  by folds that leave each charger out, the trained model kept its lead on clear Jiaxing weeks, but not on every week.
- 120 cases can show a gap of about 10 points or more. Smaller real differences would look like "no clear difference".
- The agent was not given the three facts, because it was frozen before they were written. Its comparison with the "informed" methods is not fair to it.
- DC fast chargers only. On Jeju's three-phase AC chargers (2021, practice data) the rule did worse than chance and a trained model reached
  a ROC AUC of only 0.72, against 0.95 for DC. Sessions with a charger error there mostly delivered a normal amount of energy.

A second program, written by another AI session for another project, scored the stored answers again and got the same correct counts, pairs, p values and
corrections for all 17 methods. It checks the arithmetic, not the labels.

## What went wrong during the run
- **We praised the trained model on the easy weeks only.** The figures were right and the limit was stated, but the advice went further than they allow.
  Corrected above.
- **Gemini Neon is missing 49 of 120 answers.** To save time it was restarted with more calls at once, which used up the account's allowance. The
  refused calls never reached the model. By the plan they count as missing, so its row is not a measure of the model. On the 71
  cases it did answer it got 64, the rule 61 and Gemini Helium 63. The two calls in progress at the restart were asked again.
- The main test was scored while Gemini Neon was still running. All methods and prompts were locked by then (tag `real-methods-freeze`).
- The first scoring counted "unsure" and "missing" in the stricter table over all Jiaxing cases, not only those kept. Fixed; no other figure changed.

## Sources
- Jeju sessions: data.go.kr 15109706, no restriction on use.
- Jiaxing sessions: doi 10.6084/m9.figshare.28182251.v3, CC BY 4.0. Paper: Europe PMC PMC12003694.
- EPFL station: github.com/DESL-EPFL, MIT.
- What each operator code means and how sure we are: `taxonomy/`. No engineer has checked it yet.

Answers per case are in `results/real/`. The raw records are not in this repository.
