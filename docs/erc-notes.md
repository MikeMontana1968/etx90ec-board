# ERC notes

`kicad-cli sch erc --severity-all` on KiCad 10.0.6: **0 errors, 0 warnings**
(report: `docs/erc.rpt`).

ERC clean means the drawing is self-consistent (every pin connected or marked
no-connect, power nets driven, no label clashes). It does **not** mean the
circuit is right. Known open points that ERC cannot see:

- HBX RJ-45 pin mapping unknown: shifter channels reach the jack only through
  the two MAP headers (wire links).
- Breakout socket pin orders (INA260, Ultimate GPS, DS3231) and the SARA-R5
  header are listed by function, not yet matched to the breakouts' silkscreens.
- J601 (2.5 mm TRS, Same Sky SJ1-2503A) has no footprint yet.
- F101 footprint is KiCad's Littelfuse/Pudenz ATO holder; check against the
  Keystone 3557-2 actually ordered.
- LVD trip (11.3 V off / >=12.6 V re-arm) values are first guesses
  (120k/33k divider, 4.7M hysteresis): tune on the bench.
- 2N7000 gates are driven from 3.3 V (HBX shifters, modem open-drains);
  Vgs(th) can be up to 3 V. Verify, or swap in BS170.
- KiCad's `1.5KExxA` symbol: pin 1 is taken as the cathode (to VBAT_PROT).
  Confirm against the symbol graphic before layout.
- Ignored-check list in the report is KiCad's default (single global label,
  four-way junctions, SPICE, footprint filters).
