# ERC notes

`kicad-cli sch erc --severity-all` on KiCad 10.0.6: **0 errors, 0 warnings**
(report: `docs/erc.rpt`).

ERC clean means the drawing is self-consistent (every pin connected or marked
no-connect, power nets driven, no label clashes). It does **not** mean the
circuit is right. Known open points that ERC cannot see:

- HBX pin mapping is from public sources (docs/hbx-pinout.md); see
  "Verify on the scope" below.
- IMU socket J704 is wired in Qwiic order (GND, 3V3, SDA, SCL); match the
  cable's wire colours to it before plugging in.
- Breakout socket pin orders (INA260, Ultimate GPS, DS3231) and the generic
  modem header are listed by function, not yet matched to the breakouts' silkscreens.
- J601 is a 3.5 mm TRS (Same Sky SJ1-3523N, KiCad stock footprint) with a
  premade 3.5 mm to Canon E3 2.5 mm cable: the 2.5 mm SJ1-2503A datasheet
  could not be fetched to draw its footprint.
- F101 is a Littelfuse FLR 178.6165 ATO holder (KiCad stock footprint, drawn
  from the Littelfuse datasheet); the MPN 178.6165.0002 is still to confirm
  at the distributor.
- LVD trip (11.3 V off / >=12.6 V re-arm) values are first guesses
  (120k/33k divider, 4.7M hysteresis): tune on the bench.
- 2N7000 gates are driven from 3.3 V (HBX shifters, modem open-drains);
  Vgs(th) can be up to 3 V. Verify, or swap in BS170.
- KiCad's `1.5KExxA` symbol: pin 1 is taken as the cathode (to VBAT_PROT).
  Confirm against the symbol graphic before layout.
- Ignored-check list in the report is KiCad's default (single global label,
  four-way junctions, SPICE, footprint filters).

## Verify on the scope when it arrives

There is no ETX-90EC on hand yet, so these are unchecked; the board keeps its
defaults until then:

- **Power jack:** inner pin size (2.1 vs 2.5 mm) and polarity. J105 and the
  scope power cable default to 5.5x2.1 centre positive; change both to match.
- **HBX power and pin order:** with the scope powered, pin 1 to pin 8 on the
  J303 sniff header should read about +12 V; check the pin order against the
  published pinout (docs/hbx-pinout.md) before driving the bus.
- **HBX bus levels and timing:** capture a stock #497 talking to the scope with
  a logic analyzer on J303 (clock/data idle levels, edge rates, bit timing).
- **Scope current draw:** measure while tracking and while slewing (power
  budget currently guesses 0.3 A tracking / 1 A slewing).
- **Charging voltage:** confirm the scope's 12 V input tolerates ~14.8 V while
  the battery is charging (J105 passes the battery voltage through).
