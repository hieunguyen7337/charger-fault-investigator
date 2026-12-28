# Fault taxonomy

`source_codes.csv` maps each stop reason or fault code in the real records to one class: the ten causes in `cfi/labels.py`, or
`normal_stop`, `other` or `unknown`.

- `exact`: the record says it. `partial`: the record fits the class but leaves a detail open. `none`: the record does not say.
- `unknown` is a proper answer. A symptom is never turned into a cause: "connector too hot" can be a hot connector or a bad sensor.
- `standard_code` is the nearest of the 26 codes recommended by the ChargeX Consortium. The match is ours.
- English is our translation. The Korean text is the operator's.
- No engineer has checked this table yet.
