# Four new kinds of fault for the real check

Written on 29 December 2026, after the tag `page-check-freeze`. One AI session wrote them, another checked them. Neither saw the page, the question, the rules or this project, and
a list of all their tool calls was looked through to confirm it. Both had the 2022 records only. The code is `cfi/real/unforeseen.py`. We changed only its imports, the list at the end and the note at the top.

All four behaviours were checked against their source. **Sizes and timings are assumptions**, and two sources are only related: `slow_power_ramp` comes from a load controller and `card_swipe_stops_other_plug` partly from a product for AC charging.

## current_sensor_gain

In the records: on one plug, delivered power is 13 to 20 % lower against asked power than before, at every power level, while the other plug is unchanged.

- URL: https://www.ti.com/lit/an/sbaa541/sbaa541.pdf
- Title: Design Considerations for Current Sensing in DC EV Charging Applications (Texas Instruments application note SBAA541, December 2022)
- Page: 30
- Quote: "But the gain error impacts the value to which the output current settles. This simulation shows that the remaining constant error at the output current is about 0.66% (about 0.15 A) below the ideal 20 A if the current sensor has gain error of 1%"
- Supported: a gain error in the current sensor of a DC charging power stage makes it settle below the requested current, by an amount that scales with the current.
- Our assumption: the size. The note simulates an 11 kW stage with errors of 1 to 2 %. A faulty sensor or calibration that is 13 to 20 % out is ours. Also ours: one sensor serves a whole plug, the fault starts at once, and the records hold the power truly delivered (from a meter independent of the faulty sensor). If the records came from the faulty sensor itself, they would not show the shortfall.

## plug_out_of_service

In the records: one plug stops in the middle of a session or between sessions and records nothing for 36 to 120 hours, while the other plug carries on.

- URL: https://arxiv.org/pdf/2203.16372
- Title: Reliability of Open Public Electric Vehicle Direct Current Fast Chargers (Rempel, Cullen, Bryan, Cezar, 2022)
- Page: 1 and 8 of the PDF
- Quotes: "A random evaluation of 10% of the EVSEs, approximately 8 days after the first evaluation, demonstrated no overall change in functionality." (p. 1) and "For the 14 EVSEs that remained in a non-functional state, the cause of failure was the same at both sampling times for 13 of them." (p. 8). Each CCS connector was tested on its own: "Each EVSE at the station was tested by plugging the CCS connector into the EV and attempting to initiate and sustain a charge for 2 minutes." (p. 4)
- Supported: single CCS connectors at public fast chargers are often out of service, and many are still out for the same cause about 8 days later. The paper's causes include broken connectors and failures to start a charge.
- Our assumption: the onset during a running session, the length of 36 to 120 hours, and that the lost cars do not move to the other plug (the rules do not let us add minutes). The other plug's records are left as they were, so a car that had been sharing with a removed car still shows the reduced power.

## slow_power_ramp

In the records: from the onset every new session, on both plugs, starts low and climbs over many minutes to the car's request, where before it got there within two or three.

- URL: https://docs.clemap.com/help-center/release-notes
- Title: CLEMAP Help Center, Release Notes ("firmware of CLEMAP Load Management (C-LM) and CLEMAP Energy Monitor (C-EM) products"), fw5.0.11 release, 2026-08-30, Bugfixes
- Page: web page, no page numbers
- Quote: "Fix slow charging ramp up introduced in fw5.0.9"
- Supported: a firmware fault in a device that controls a site's chargers made charging ramp up slowly. Its maker lists Alpitronic DC fast chargers among the chargers it controls.
- Our assumption: that such a controller runs this station; the shape and speed (start at 7 to 42 kW, gain of 3 to 13 kW a minute, different each session); that it affects every new session to the end of the week. The note gives no figures.

## card_swipe_stops_other_plug

In the records: from the onset, when a car starts on one plug the charge on the other plug often ends in that minute or the one before, and does not come back.

- URL 1: https://www.chargedot.com/images/D_Series_Wolf_CE_Release_Note_-_V1.0.6.pdf
- Title: Wolf CE, DC product firmware update (Chargedot, firmware V1.0.6, August 27, 2026), "Bug Fixes & Stability Improvements", item 4
- Page: 2 of the PDF
- Quote: "Fixed abnormal charging stop caused by unauthorized card swiping and optimized response logic for invalid card operations."
- URL 2: https://www.compleo-charging.com/fileadmin/Documentcenter/Firmware/CITO_firmware_5.22_Release_notes.pdf
- Title: Release notes "CITO firmware", August 2023 (version 5.22), Highlights
- Page: 2 of the PDF
- Quote: "Fixed an issue where charging sessions were stopped after presenting a third card"
- Supported: two charger makers fixed faults in which presenting another card at the charger stopped a running charge.
- Our assumption: neither note says which plug stopped. That the arriving driver's swipe stops the car on the other plug is our reading. How often (60 to 90 % of such arrivals), that the stopped car does not restart (the rules do not let us add minutes), and that charges under five minutes old are spared are ours.
- Added after the check, because the two notes above speak of a third card and an unauthorised card, and neither of those starts a charge:
  [V2C release notes](https://v2charge.com/updates/), version 1.9.1: "Fixed error where RFID stops charge while the other connector is enabled." It appears to be a product for AC charging and does not say which charge stopped.

## What the checker rejected
Nine kinds were judged and four are used. Nobody looked at how a method would do on any of them.

| kind | why not |
|---|---|
| remaining car held at half power by a stuck contactor | the same as one of our practice kinds; the source shows a reported fault code, not silent running |
| all charging stops at a grid dip | would need thousands of deep dips a year; mostly looks like the known `sessions_cut_short` |
| poor cable contact, short dips | a weaker version of our practice kind "blips to zero" |
| one car at a time | the source does not show the second car waiting; one maker offers it as a deliberate setting |
| some sessions stuck at 20 kW | close to our practice kind "plug with a fixed limit"; the checker called this one a judgement call |

After the second round the writer was asked for four ranked candidates, of which the first two to pass would be used. It handed in three and said that a fourth would stretch a source.
`slow_power_ramp` passed. `card_swipe_stops_other_plug` failed on its sources only, and passed on the condition that the third one above is cited. We confirmed that quote on the page.

The checker's first objection to `current_sensor_gain` was that power had more decimals than in real records. The page rounds every figure, so nobody sees them, and the checker withdrew it.
