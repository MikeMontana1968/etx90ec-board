# etx90ec-board

Controller board for a classic **Meade ETX-90EC**: an ESP32 takes the place of
the #497 Autostar handbox so the scope can run **unattended multi-night imaging
sessions** with a **Canon 70D** ("set up a photo session over the next 12
days"), powered off-grid from a **12 V battery**.

**Status: v0 draft, unverified.** Schematic only (KiCad 10). ERC is clean, but
nothing has been built or bench-tested and no PCB layout exists yet.

- Schematic PDF: [docs/etx90ec-controller-schematic.pdf](docs/etx90ec-controller-schematic.pdf)
- ESP32 pin map: [docs/pinmap.md](docs/pinmap.md)
- Modem: [docs/modem.md](docs/modem.md)
- Ordering / BOM: [docs/ordering.md](docs/ordering.md), [bom/](bom/)
- ERC notes: [docs/erc-notes.md](docs/erc-notes.md)

## Build style

- **All through-hole, hand assembled.** Axial 1/4 W resistors, radial and disc
  capacitors, TO-92/TO-220/DIP parts. Anything that would need SMD soldering
  is a commercial breakout board on 2.54 mm sockets.
- Common passives, LEDs, headers, small transistors and diodes come from
  Amazon assortment kits (`bom/amazon-kits.md`); the rest from DigiKey
  (`bom/bom-digikey.csv`). `tools/make_bom.py` groups by part number and
  checks quantities, because an ungrouped KiCad BOM uploads as "qty 1" on
  every line.
- The MCU is the same **ideaspark ESP32 + 0.96 in SSD1306 OLED devkit**
  (30-pin, CH340, classic ESP32-D0WD-V3, 4 MB flash, no PSRAM) as
  `star-tracker-gears`. It plugs into two 1x15 sockets, 27.94 mm apart (same
  footprint and spacing as that project), OLED side up. With 4 MB flash and
  that project's partition table, LittleFS has ~384 KB for schedules: ample
  for JSON target lists.

## Blocks

| Sheet | Contents |
|---|---|
| power | 12 V in (5.08 mm terminal + 5.5x2.1 barrel, centre +) -> 5 A ATO blade fuse -> IRF4905 reverse-polarity (1N4740A clamp) -> 1.5KE18A TVS + 470 uF -> Adafruit INA260 power monitor (I2C 0x40, wired current path) -> low-voltage disconnect (LM393 + TL431 driving an IRF4905, ~11.3 V) -> `VBAT_SW`. Traco TSR 2-2450 -> +5 V (devkit VIN via 1N5817, HBX pull-ups, GPS, modem). Traco TSR 1-2433 -> +3.3 V. Scope 12 V output: IRF4905 high-side switch, MF-RHT200 PTC, 5.5x2.1 jack. |
| mcu | Sockets for the ideaspark ESP32 OLED devkit. |
| hbx | Two RJ-45 8P8C jacks wired straight through (scope <-> stock #497 handbox), 2x5 sniff header, six 2N7000 5 V <-> 3.3 V shifters (Az, Alt and AUX clock + data) wired to their HBX pins (docs/hbx-pinout.md), 47k pull-ups with 10k DNP alternates, 100 ohm series. |
| gps_rtc | Adafruit Ultimate GPS (UART + PPS + FIX + EN) and Adafruit DS3231 Precision RTC (I2C 0x68, SQW wake). |
| modem | Generic 1x10 jumper-wire header (modem board TBD): 5 V, 3.3 V, GND, 3.3 V UART with RTS/CTS, PWR_ON and RESET via open-drain 2N7000s, one spare input, 470 uF bulk. |
| shutter | 2.5 mm TRS jack (tip shutter, ring focus, sleeve camera ground), two PC817 opto-isolators, indicator LEDs. Camera ground isolated from board ground. |
| io | MCP23017 I2C expander (0x20) for slow signals, I2C pull-ups, 4-pin I2C expansion header (Qwiic order), spare header. |

I2C bus on GPIO21/22: MCP23017 0x20, OLED 0x3C, INA260 0x40, DS3231 0x68 (no clashes).

## Wiring to the scope

Two premade cables, bought rather than built (listed under "Cables" in
`bom/amazon-kits.md`, kept out of the distributor files):

| Cable | From -> to | Buy |
|---|---|---|
| HBX link | J301 "TO SCOPE (HBX)" -> ETX HBX port | 4 ft (1.2 m) Cat5e or Cat6 Ethernet patch cable, standard **straight-through** (T568B both ends), **not crossover**. It carries +12 V from the scope on pin 1. |
| Scope power | J105 "SCOPE 12V OUT" -> ETX power jack | 4 ft DC cable, 5.5 mm male to 5.5 mm male barrel, 18 AWG or heavier. Default 5.5x2.1 centre positive; inner pin and polarity to verify on the scope (below). |

The stock #497 handbox, if used, plugs into J302 "TO #497 HANDBOX" with its
own cable.

## Open items

- **HBX pinout:** from three public sources that agree (docs/hbx-pinout.md);
  checks on a real scope are listed below.
- **Modem:** undecided. SparkFun's SARA-R5 and LTE Stick LARA-R6 boards are
  both retired, so the board carries a generic header and the choice waits
  until the rest is proven (docs/modem.md). +5 V budget: TSR 2-2450 (2 A) minus
  ~0.3 A for devkit + GPS leaves ~1.7 A for the modem.
- Breakout socket pin orders, the 2.5 mm jack footprint, the fuse-holder
  footprint and the LVD thresholds are TODOs (see docs/erc-notes.md).
- 2N7000 at 3.3 V gate drive is marginal (Vgs(th) up to 3 V): bench-verify.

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

## Repository layout

```
kicad/   KiCad project (generated schematic sheets, project file)
tools/   gen_schematic.py (the design source), schgen.py, sexpr.py, make_bom.py
docs/    PDF, pin map, modem, ordering, ERC report + notes, net list
bom/     generated BOMs (master, DigiKey, Mouser, JLCPCB, Amazon kits, THT joint count)
```

## Regenerate

```powershell
& "C:\Program Files\KiCad\10.0\bin\python.exe" tools\gen_schematic.py
& "C:\Program Files\KiCad\10.0\bin\kicad-cli.exe" sch erc -o docs\erc.rpt kicad\etx90ec-controller.kicad_sch
& "C:\Program Files\KiCad\10.0\bin\kicad-cli.exe" sch export pdf -o docs\etx90ec-controller-schematic.pdf kicad\etx90ec-controller.kicad_sch
& "C:\Program Files\KiCad\10.0\bin\python.exe" tools\make_bom.py --boards 1
```

`tools/gen_schematic.py` is the design source: parts, values, nets and BOM
fields live there. The schematic is laid out automatically (every pin gets a
short stub and a net label), so it is correct and checkable rather than
pretty. Once the design settles it can be tidied and maintained by hand in
Eeschema instead.
