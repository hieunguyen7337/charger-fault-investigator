# Plan: a third network with labels that do not come from the sessions

Written on 30 December 2026. **No record has been downloaded or opened.** Only the publisher's pages, file names and file sizes were read.

## Why this source
In Jeju and Jiaxing the label is the stop reason of the same sessions the methods look at. ChargePlace Scotland publishes sessions and, separately, the tickets its team opened for each charge point.
A ticket is still not an engineer's finding, but it is a second, separate record. It is also a third network, in another part of the world.

| what | where | size | terms |
|---|---|---|---|
| sessions, tickets and charge point reports, one file a month, October 2022 to October 2026 | [publisher's page](https://chargeplacescotland.org/monthly-charge-point-performance/) | sessions 494 MB, the rest 26 MB | no licence stated for the files; the site says "all rights reserved" |
| the same kind of sessions, October 2022 to October 2025 | [SDR UK record](https://data.sdruk.ukri.org/browser/dataset/44619145545637994/4) | not stated | CC BY 4.0 and OGL 3.0; marked as a draft |
| fault tickets, 1 January 2022 to 17 May 2024 | [Scottish Government, FOI 202400413111](https://www.gov.scot/publications/foi-202400413111/) | 0.8 MB | Open Government Licence 3.0 |
| a third copy with charger power ratings, 2022 to 2025 | [Zenodo 18727697](https://doi.org/10.5281/zenodo.18727697) | 355 MB | its authors state CC BY 4.0 |

**Only the publisher's single-month files are used for sessions** (changed 30 December 2026, before any download). The Zenodo copy covers practice months and closed months in one
package, and the SDR UK record describes one set of 37 months. Downloading either would probably bring closed months along. If a combined file is ever needed, a script drops everything from 1 October 2024 before anything is printed, counted or saved.
The government's ticket file ends in May 2024, so it is safe. Whether the copies' licences bind the operator's own files is not something we can settle. No record goes into the repository, and only counts and scores are published.

## What the publisher says about tickets
- A ticket can be a tariff question, a card request, advice, a user's mistake or a machine fault ([definition](https://chargeplacescotland.org/tickets-raised-by-chargeplace-scotland/)). Only machine faults can be a label.
- Several tickets can belong to one fault, and a fault ticket does not always mean that the charger cannot be used. Lost contact with the back office often repairs itself while charging goes on
  ([FOI 202400413111](https://www.gov.scot/publications/foi-202400413111/)). Such tickets must not count as a failing charger.
- Column A of the ticket files is the charge point, column F allows a filter for fault tickets ([FOI 202500480850](https://www.gov.scot/publications/foi-202500480850/)).

## Two parts, by time
- **Practice: October 2022 to September 2024.** Only these months are downloaded now.
- **Closed: October 2024 to October 2026.** Not downloaded until the methods, the label and the measure are fixed in an addendum, committed and tagged. Then used once.
- The operator's own totals per month are public on its pages, and papers use this data. Figures about closed months are not read.
- **Opened once, for both projects.** Another project will use the same data for a forecast. Both plans, methods and measures are committed and tagged before either opens the closed part. Each then runs once, and neither tells the other a result before both have run.

## Quality gates, on the practice part, before any method is run
If one of the first five fails and cannot be repaired by a rule that is written down here first, the source is dropped or reduced, and that is reported.
1. **Names match.** At least 95% of machine fault tickets name a charge point that appears in the sessions or in the charge point reports.
2. **Machine faults can be told apart** from questions and from lost contact, by the publisher's own words in the file.
3. **Failed sessions are still in.** Many file names say "CLEAN" without an explanation. A month without any session under 1 kWh is left out.
4. **Times are usable.** Start and duration for at least 99% of sessions, no month with more than two missing days, repeated rows counted and removed.
5. **Enough of them.** At least 100 rapid (DC) charge points and 200 charger-weeks with a machine fault ticket. Fewer than that makes it a description.
6. **Tickets mean something.** Compared with the four weeks before, do charge points sell less in the week of a fault ticket? The change is set against similar chargers without a ticket in the same week, or holidays and season could look like an effect. If tickets leave no trace in the sessions, no method can find them, and that would be the finding.
7. **Recording stays the same.** Tickets are counted per month and type. If the way they are recorded changes within the practice part, it may change again later, and that is stated with every result.
8. **Hand check.** 50 random practice tickets are read next to their sessions and the mapping is corrected once.

## Cases
- Rapid and ultra-rapid chargers are the main set. AC chargers are kept apart, because 1 kWh and 3 minutes were chosen for fast chargers.
- A charger counts in a week if it had at least 15 sessions a week **on average in the four weeks before**. Counting the week itself would drop exactly the chargers that broke down.
- **A ticket belongs to the week it was opened.** That is the main label. As a second view, also to every week it stays open, if the file has a closing time.
- A charger that is dead for more than four weeks falls out of the set. The ticket weeks lost that way are counted and reported.
- Every such week counts. Weeks with only a lost-contact ticket, or with a ticket that cannot be read, are graded borderline, as in `docs/EVAL_SET.md`.

## Methods
Carried over unchanged first: the rule and the small tree, as fixed on Jeju and on Jiaxing (`cfi/real/carry.py`). Then, tuned on the practice part only, the same with quiet spells added, because a dead charger has no sessions to judge.
One new method is chosen in practice for the closed part, against the plain ranking by nearly empty sessions and against the longest quiet spell.
No AI is asked without the owner's yes.

## What this cannot show
- Drivers report faults, so a broken charger nobody visits gets no ticket, and a busy one gets more. A method may partly find busy chargers. Results are therefore also given by number of sessions.
- Repairs are arranged by over 400 owners. The records may not say what was wrong in the end.
