# The larger practice set

Written on 30 December 2026. The earlier sets drew 120 cases and left the unclear weeks out. That made a trained model look better than it was (`docs/RESULTS_REAL.md`, "Correction").
This set keeps **every** charger-week and says for each how far its label can be trusted. Code: `cfi/real/bench.py`. The records stay out of git, so the set is identified by fingerprints.

**It is a practice set.** Both years were used while the project was built. It is for comparing and debugging methods, never for a claim that one is better on new data.

## What is in it
| network | cases | chargers | weeks | failing, firm | failing, borderline | other, firm | other, borderline |
|---|---|---|---|---|---|---|---|
| Jeju 2021, Korea | 5,306 | 273 | 47 | 55 | 35 | 5,057 | 159 |
| Jiaxing 2020, China | 2,500 | 72 | 43 | 247 | 290 | 1,806 | 157 |

- A case is one charger in one week with at least 15 sessions, next to five others of the same kind. Failing: at least 20% and at least 3 sessions ended by a charger fault. Everything else is not failing.
- Chargers kept closed for the other project are left out, also as neighbours. The first weeks of each year are left out, because some methods need earlier weeks.

## Grades
A label is **firm** if it stays the same when all of these are assumed at once:
1. One session was booked differently from what really happened.
2. The disputed reasons were the car's fault. In Jiaxing, "BMS failure" is the car's battery system and "Faulty charging connection" may be the car or the driver, although the paper files both under charger faults (`taxonomy/source_codes.csv`).
3. Sessions left out because their reason is missing, or is the communication error with its placeholder energy, all speak against the label.

Otherwise it is **borderline**, with the reason noted per case. Every score is given for all cases, firm ones and borderline ones.
**Never quote the firm figure alone.** Firm failing weeks have more failed sessions, so they are also easier to see.

**Not comparable with the forecast project.** By its own account, the other project that uses the Jiaxing records counts neither disputed reason as a charger fault. Its scores and ours answer different questions.

## Checks at every build
No case twice, no two cases with the same sessions, and the label is the one the methods are scored on. `tests/test_bench.py` checks the grading.

Fingerprints (SHA-256): Jeju `352bef50da1436dd9c82f580eb0f9f6bb1bd601b1b020ce16ca418107c7f8315`, Jiaxing `c178818cdb4a83271baa73423412bb152cc179e3a428c76e9664a17c9f35b3ed`.

## What it cannot fix
- The label is still what the operator's system wrote down. No engineer has looked at any of these chargers.
- Two networks, both fast chargers in East Asia. The number of networks limits how general a conclusion can be, not the number of weeks.
- Weeks of one charger are alike, so 7,806 cases are far fewer independent ones. Intervals redraw whole chargers and weeks.

## First use
`python -m cfi.real.bench score`, methods fixed on the other network. Failing weeks found, with wrong alarms in brackets:

| method | network | all | firm | borderline |
|---|---|---|---|---|
| rule | Jiaxing | 54% (15.1%) | 72% (14.3%) | 39% (24.8%) |
| small tree | Jiaxing | 77% (29.4%) | 94% (28.0%) | 63% (46.5%) |
| boosting | Jiaxing | 52% (12.4%) | 73% (11.4%) | 35% (24.2%) |
| rule | Jeju | 73% (5.2%) | 82% (4.6%) | 60% (23.3%) |
| small tree | Jeju | 78% (7.9%) | 85% (7.3%) | 66% (29.6%) |
| boosting | Jeju | 83% (9.6%) | 93% (8.8%) | 69% (34.6%) |

Every method does worse on borderline weeks. That can be the label or the smaller number of failed sessions; these records cannot tell which.

## Sources looked at for more networks, 30 December 2026
Descriptions only; no records were opened. Two AI sessions searched, and only the first two rows were checked again on the publisher's page.

| source | verdict |
|---|---|
| ChargePlace Scotland | best fit: sessions and separate fault tickets, see `docs/SCOTLAND_PLAN.md` |
| [SFU-EVP](https://doi.org/10.7910/DVN/UV7XCY), Canada, CC BY 4.0, 26 MB | sessions with separate alarm and anomaly files, but only four slow (AC) stations. At most a small side check, with a plan first |
| [ACN-Data](https://ev.caltech.edu/dataset), United States | slow chargers with the current allowed and the current drawn; no fault labels; its own site needs registration |
| EV WATTS, United States | whether the public files hold the stop code is still not confirmed |

**Nothing found replaces the Swiss station:** no other public set with a fast charger's power each minute, what the car asked for, and faults. So naming a cause stays tied to one station, with faults we add.
The search was not complete: IEEE DataPort and some portals could not be read, and Korean and Japanese portals were hardly covered.
