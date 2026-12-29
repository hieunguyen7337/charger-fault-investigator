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
