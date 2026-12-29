# Plan: does a method carry over from one network to another?

Written on 30 December 2026, before anything below was worked out. **Practice only.** Both years were used while the project was built, so no outcome here is a test result.

## Question
A hybrid for any station needs a first step that finds suspicious weeks without being fitted by hand at each place.
If the method is fixed at one network and run unchanged at another, is it better to carry its limits over, or to let each network's own earlier weeks set them?

## Data
- Jeju 2021 (Korea) and Jiaxing 2020 (China), fast chargers, the practice years only. Start, end and energy; the stop reason is only used as the label.
- **Every charger-week counts**, also the unclear ones: failing is at least 20% and at least 3 sessions ended by a charger fault, everything else is not failing.
- The chargers kept closed for the other project are left out everywhere, also as neighbours.
- The first weeks of each year are left out for every method, until a network has four earlier weeks.

## Methods: three ways to decide, each with two kinds of figures
| | figures as they are | figures against the network's own past |
|---|---|---|
| **fixed rule:** share of nearly empty sessions, and how far above the neighbours | limits carried over | limits set by the new network |
| **one small decision tree,** depth 3 | same | same |
| **gradient boosting,** settings as in `cfi/real/ml.py` | same | same |

- *Against the network's own past* means: how many usual spreads a figure lies above the middle of all charger-weeks of the same kind in up to eight earlier weeks. No label and no later week is used.
- Limits, tree and boosting are fixed on one network with its labels, then used unchanged on the other. Both directions.
- For comparison each method is also fitted at home: on the same network, on other chargers (five folds).

## Measure
Balanced score: the mean of failing weeks found and other weeks left alone. Always answering the same gives 50%.
95% intervals redraw whole chargers and whole calendar weeks together, 2,000 times.

**Main question:** the rule with the network's own limits against the rule with carried limits.
- *Own limits help* only if the whole interval of the gain is above zero in both directions. *They hurt* if it is below zero in both. Anything else is no clear difference.

**A method carries over** if in both directions it scores at least 5 points above 50% with its whole interval, and at most 5 points below the same method fitted at home.

**A trained method is worth it** only if, with the same kind of figures, it beats the rule with the whole interval above zero in both directions.

Run once as written. Later changes are listed here as tuning.

## Outcome, run once on 30 December 2026 (commit `2208907`, `python -m cfi.real.carry`)
Balanced score on every charger-week of the other network; in brackets the same method fitted at home.

| method | Jeju to Jiaxing (2,500 weeks, 537 failing) | Jiaxing to Jeju (5,306 weeks, 90 failing) | carries over |
|---|---|---|---|
| rule, limits carried | 69.3% (73.3) | 84.1% (83.3) | **yes** |
| rule, own past | 66.7% (73.7) | 76.7% (84.8) | no |
| small tree, limits carried | 73.9% (74.7) | 84.9% (86.2) | **yes** |
| small tree, own past | 63.5% (73.1) | 74.7% (79.2) | no |
| boosting, limits carried | 70.0% (75.2) | 86.9% (79.8) | no, 5.2 points below home in Jiaxing |
| boosting, own past | 60.9% (76.4) | 71.4% (73.2) | no |

- **Own limits do not help.** For the rule there is no clear difference (-2.6 points, -6.0 to +0.6, and -7.4, -13.4 to +0.9). For tree and boosting they are clearly worse in both directions.
  A likely reason, not tested: where many chargers fail, a network's past makes failing look usual.
- **No trained method is worth it over the rule** by the plan's bar. The small tree comes closest: +4.6 points (-1.1 to +10.2) and +0.8 (-3.3 to +6.5).
- **The balanced score hides the price.** The tree gains by raising more alarms: in Jiaxing 993 instead of 586, with 42% right instead of 49%. In Jeju 14% of its alarms are right and 20% of the rule's.
- **The tree mostly repeats the rule.** Its first question at both networks is the share of nearly empty sessions, with a limit of 7% and 13%. The rule uses 10%.
- **Not all of this is independent.** What counts as nearly empty (1 kWh, 3 minutes) was chosen on Jeju 2021 before this plan, so the direction from Jiaxing to Jeju flatters every method.
- By the grades of `docs/EVAL_SET.md`: from Jeju to Jiaxing the rule finds 72% of the firm failing weeks and 39% of the borderline ones, the tree 94% and 63%.
- Two networks are too few to call any method general. This is about finding failing chargers from start, end and energy, and says nothing about limits on power at one station, where fitted rules did better (`docs/STATION_PLAN.md`).
