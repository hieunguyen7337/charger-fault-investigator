# Plan: a third network with labels that do not come from the sessions

Written on 30 December 2026, before any record was downloaded or opened. Until then only the publisher's pages, file names and file sizes had been read.
**The practice part was downloaded later that day, after the owner's yes.** What was added then is in "First look and repair rules". Nothing above that section changed because of it.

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

## First look and repair rules, written after counting and before gates 5, 6 and 8 or any method
70 files, 291 MB, read by one adapter (`python -m cfi.real.scotland`) into two tables: 3,869,659 sessions and 48,753 tickets. The adapter dropped five session rows
of the September 2024 file that are dated later, without showing them. October 2022 has no ticket file, and September 2024 no charge point report.

**What the counts showed**
- Gate 1 holds: of 10,078 tickets with a fault as their cause, 65 (0.6%) name a charge point without sessions.
- Gate 3 holds: 7.6% to 10.1% of each month's sessions are under 1 kWh.
- **Gate 4 fails as written.** December 2022, March 2023 and February 2024 each lack three days or more, the end of October 2022 is missing too, and in two weeks (6 March and 5 June 2023) about twice the usual number of sessions is listed.
- **Gate 7 fails as written.** Lost-contact tickets are missing from June to November 2023 and in February and March 2024. In February 2024 the plain "CPS Fault" jumps from 21 to 189, so lost contact was probably booked there.
- Three of four tickets are "Remote charge": staff started a session for a driver. That is help and not a fault.

**Repair rules**
1. Rows that are the same in charger, connector, start, energy and length count once.
2. A day is odd if it has under a quarter, or over 1.6 times, the middle of the days around it (ten before, ten after). **A week with an odd day is left out for every charger**, as a case and as an earlier week.
   A charger's four earlier weeks are its last four usable ones, at most eight weeks back.
3. Causes, in the publisher's words, are put in three groups:
   - **machine fault:** connector broken, power supply, no current, screen, card reader;
   - **borderline:** plain "CPS Fault", lost contact, stuck cable, emergency stop pushed, reboot, no cause given. The publisher does not class a "communication transmission error" as a fault, because the charge point may still give power
     ([FOI 202500480850](https://www.gov.scot/publications/foi-202500480850/)). A person pushes the emergency stop, and a cable can be stuck because of the car;
   - **not a fault:** remote charge, card request, complaint, and the rest.
4. A charger is rapid if at least one in five of its sessions is on a rapid, ultra-rapid, CCS or CHAdeMO connector, over all months that give the type.
5. Weeks run from Monday to Sunday. The first case week starts on 7 November 2022, when tickets and earlier weeks are both there.

**How gate 6 is measured.** For each rapid charger's week with a machine fault ticket: sessions that week divided by its usual week, minus the same figure for the five chargers with the most similar usual week. Those five are rapid,
are in the same week, and have no machine fault or borderline ticket in that week or the four before. The same is done for the share of nearly empty sessions (under 1 kWh or 3 minutes) and the longest quiet spell.
95% intervals redraw whole chargers. **Tickets leave a trace if the interval for sessions lies wholly below zero.** Weeks with only a remote charge ticket are shown next to it, because any call means that somebody was at the charger.
