# Project summary, for a CV and an interview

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

## Results that may be quoted
| test | result | what it means |
|---|---|---|
| 66 new simulated cases (6 of them healthy), run once | agent 58, rules 55, uptime only 6 | no clear difference between agent and rules (p = 0.61) |
| 120 cases from real records, Korea and China, clear weeks only | rule 99, agent 93, best other method 106 | no clear difference (p = 0.26 for rule against agent; nothing clearly beat the rule after correction) |
| 143 cases, real Swiss power readings with faults we added | AI reading a one-page summary 111, rules 110 | no clear difference |
| one rule and one small decision tree, fixed on one country and used on the other (practice data) | rule 69% and 84%, tree 74% and 85% balanced score, where guessing gives 50% | both carry over; boosting did not by the bar set beforehand |

Sources in order: `docs/RESULTS_TEST.md`, `docs/RESULTS_REAL.md`, `docs/PAGE_PLAN.md`, `docs/CARRY_OVER_PLAN.md`.

**The main finding:** a simple rule is as good as an AI agent or a trained model at finding failing chargers in these records, as far as these tests can tell. "No clear difference" does not prove that they are equal.

## How the output of the AI coding agents was checked
- Work was split into written briefs. Each piece was reviewed against its brief before the next one started. AI sessions did much of this reviewing, so do not present it as a line-by-line review by a person.
- For the main tests the method, the measure and the statistical test were written down before the result, and the code was frozen with git tags.
- An automated test suite. On 30 December 118 tests passed and none failed; 16 were skipped in that run because they need the optional machine learning packages.
- Checks found real mistakes, which are left visible in the documents:
  - The simulated data gave one answer away. Fixed, and now tested.
  - The scoring favoured the agent. Corrected after the result was written up.
  - A trained model found 92% of failing weeks and the rule 64%, but only on easy weeks. With all weeks included the lead was gone, and the advice to use the model was withdrawn.
  - The rules scored 88 of 88 on the cases they were tuned on and 55 of 66 on new ones. Only the second figure is a result.

## Wording that is safe on a CV
Pick two or three.
- Directed AI coding agents (Claude Code) to build a Python tool that diagnoses EV charger faults from OCPP 2.0.1 messages, with a read-only MCP server and an automated test suite.
- Set up a held-out test of 66 simulated cases (60 with a hidden cause, 6 healthy): the AI agent got 58 right, fixed rules 55 and uptime figures 6, reported as no clear difference between agent and rules.
- Extended the evaluation to public charging records from Korea, China and Switzerland, comparing rules, trained models and language models on the same cases.
- Verified AI-written code with written briefs, reviews, automated tests and test plans fixed in advance; found and corrected a data leak and a scoring error.
- Built a human-approval step so that an AI can read a charger's log and propose a restart, but cannot send one by itself (virtual charger only).

## What must not be claimed
- That the agent beat the rules, or that the AI is better than simple methods.
- That it was tested on, or connected to, a real charger. The real data are recorded files.
- That 88 of 88, 66 of 70 or 63 of 70 is a test result. They are practice.
- That it finds the cause of faults in real records. There it only says whether a charger was failing.
- That 92% was found without saying that the lead disappeared on all weeks.
- That uptime "found the cause" 6 times. It only called the 6 healthy cases healthy.
- That the code or the rules were written by hand. AI coding agents wrote it; the direction and the decisions were the owner's.
- That it is used by any company, or that an engineer has checked the fault descriptions. Neither is the case.
- Any score from the third network, ChargePlace Scotland. Two years of its sessions and fault tickets were loaded and checked (3.87 million sessions, 48,753 tickets), but no method has been run on them.

## Questions to be ready for
1. **What is OCPP?** The common language between a charger and the system that manages it. Version 2.0.1 is used here.
2. **What is an MCP server?** A small program that offers an AI a fixed set of tools. Here it means the agent can look things up but cannot change the records.
3. **Why use an AI if a rule is as good?** For finding failing chargers in these records, use the rule: it is free, instant and easy to explain. An AI may help where someone needs a written reason or where no rule exists, but these tests do not show a clear gain there either.
4. **How do you know the AI's code is right?** See the checks above, and name one mistake that they caught.
5. **What would you do next?** Have an engineer check the fault descriptions, and settle what a method should find on a third network. There, a fault ticket often does not mean that the charger was out of use (`docs/SCOTLAND_PLAN.md`).
