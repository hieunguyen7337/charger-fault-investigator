# Project summary

State on 30 December 2026. Every number here comes from the result documents named next to it. If a number changes there, change it here.

## In one sentence
A Python project that lets an AI agent investigate electric car chargers through a read-only MCP server, and measures honestly how often it is right, against simple rules and trained models, on simulated faults and on public records from real chargers.

## The problem
A charger can report "Available" while drivers get half power or their sessions fail early. Uptime figures then look fine. On the 66 simulated test cases, uptime alone was right only on the 6 healthy ones and found none of the 60 hidden causes (`docs/RESULTS_TEST.md`).

## What was built
| part | what it does |
|---|---|
| simulator | six charging stations, a week of sessions, one of ten hidden faults or none, sent as OCPP 2.0.1 messages over a websocket |
| central system | stores every message in SQLite |
| MCP server | nine tools for one case: eight read the records, one saves the diagnosis to a separate file. The records are opened read-only |
| agent | Claude with only those tools; it must cite the messages behind its answer |
| scoring | compares every method with an answer key that the agent never sees |
| real records | loaders, labels, quality checks and scoring for public data from Korea, China and Switzerland |
| repair list | a weekly list of the one charger in ten most worth a visit, with the figures behind each choice |
| live charger tool | lets an AI read one connected charger and propose an action; a person must approve it. Tried on a virtual charger only |

About 7,800 lines of Python and 1,800 lines of tests. Main tools: Python, OCPP 2.0.1, MCP, SQLite, scikit-learn, pytest, Claude Code.

## Results
| test | result | what it means |
|---|---|---|
| 66 new simulated cases (6 of them healthy), run once | agent 58, rules 55, uptime only 6 | no clear difference between agent and rules (p = 0.61) |
| 120 cases from real records, Korea and China, clear weeks only | rule 99, agent 93, best other method 106 | no clear difference (p = 0.26 for rule against agent; nothing clearly beat the rule after correction) |
| 143 cases, real Swiss power readings with faults we added | AI reading a one-page summary 111, rules 110 | no clear difference |
| one rule and one small decision tree, fixed on one country and used on the other (practice data) | rule 69% and 84%, tree 74% and 85% balanced score, where guessing gives 50% | both carry over; boosting did not by the bar set beforehand |

Sources in order: `docs/RESULTS_TEST.md`, `docs/RESULTS_REAL.md`, `docs/PAGE_PLAN.md`, `docs/CARRY_OVER_PLAN.md`.

**The main finding:** a simple rule is as good as an AI agent or a trained model at finding failing chargers in these records, as far as these tests can tell. "No clear difference" does not prove that they are equal.

## How the output of the AI coding agents was checked
- Work was split into written briefs. Each piece was reviewed against its brief before the next one started. AI sessions did much of this reviewing.
- For the main tests the method, the measure and the statistical test were written down before the result, and the code was frozen with git tags.
- An automated test suite. On 30 December 118 tests passed and none failed; 16 were skipped in that run because they need the optional machine learning packages.
- Checks found real mistakes, which are left visible in the documents:
  - The simulated data gave one answer away. Fixed, and now tested.
  - The scoring favoured the agent. Corrected after the result was written up.
  - A trained model found 92% of failing weeks and the rule 64%, but only on easy weeks. With all weeks included the lead was gone, and the advice to use the model was withdrawn.
  - The rules scored 88 of 88 on the cases they were tuned on and 55 of 66 on new ones. Only the second figure is a result.

## Limits
- The agent did not beat the rules, and no method clearly beat the simple rule on real records.
- Nothing was tested on, or connected to, a real charger. The real data are recorded files.
- On real records the methods only say whether a charger was failing. They do not find the cause.
- Practice scores in the other documents, such as 88 of 88 or 63 of 70, are not test results.
- AI coding agents wrote the code. The direction and the decisions were the owner's.
- No engineer has checked the fault descriptions yet.
- Two years of a third network, ChargePlace Scotland, were loaded and checked (3.87 million sessions, 48,753 tickets), but no method has been run on them. There, a fault ticket often does not mean that the charger was out of use (`docs/SCOTLAND_PLAN.md`).
