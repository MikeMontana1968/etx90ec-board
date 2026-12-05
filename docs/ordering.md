# Ordering parts

Regenerate the BOM after any schematic change, with the number of boards:

```powershell
& "C:\Program Files\KiCad\10.0\bin\python.exe" tools\make_bom.py --boards 2
```

The script prints one line per part with Qty per board and Qty total, and
stops with an error if the totals do not match the fitted parts in the
netlist. Check that printout before uploading anything.

## Why Mouser showed every quantity as 1 last time

KiCad's BOM export (Eeschema and `kicad-cli sch export bom`) does **not group
by default**: it writes one row per reference (R1, R2, ...), each with
quantity 1. Upload that and every line really is "1". Mouser's BOM tool also
needs the Quantity column picked by hand in its column-mapping drop-down; if
that is missed it falls back to 1. Either fault gives the same symptom.

`tools/make_bom.py` fixes the first (it groups by manufacturer part number and
writes an integer `Quantity`), and the steps below cover the second.

## Where to buy

| Bucket | File | Where |
|---|---|---|
| Resistors, ceramic and electrolytic caps, 3 mm LEDs, headers and sockets, 1N4148/1N5817/1N47xx, 2N3904/2N7000, PC817 | `bom/amazon-kits.md` | Amazon assortment kits (one kit per heading; check the listed values are in it) |
| Breakout boards (INA260, Ultimate GPS, DS3231) | `bom/bom-digikey.csv` lines from Adafruit | Adafruit direct or DigiKey (DigiKey stocks Adafruit) |
| Modem breakout | `docs/modem.md` | SparkFun GPS-18031 is retired: see the note there |
| Everything else (IRF4905, LM393, TL431, MCP23017, Traco TSR, connectors, fuse parts) | `bom/bom-digikey.csv` | **DigiKey recommended** (or Mouser with `bom/bom-mouser.csv`) |

LCSC/JLCPCB only make sense if you order assembly there; `bom/bom-jlcpcb.csv`
is provided for that, but LCSC part numbers are not filled in yet.

Not in the BOM (no board footprint): the devkit itself (you have it), the
5 A ATO blade fuse for F101, antennas, nano-SIM, the CR1220 cells for the GPS
and RTC breakouts, and the breakouts' own pin headers (they ship with them).

## DigiKey (recommended)

1. digikey.com -> BOM Manager -> Upload a BOM -> choose `bom/bom-digikey.csv`.
2. On the column screen check: *Manufacturer Part Number* -> MPN,
   *Manufacturer* -> Manufacturer, **Quantity -> Quantity**, *Customer Reference*
   -> references. The Digi-Key Part Number column is empty on purpose; DigiKey
   matches on MPN + manufacturer.
3. Compare the line count and total quantity with the script's printout.

## Mouser

1. mouser.com -> BOM Tool -> Upload -> `bom/bom-mouser.csv`, "first row is a header".
2. In the column-mapping step, set every drop-down explicitly:
   *Manufacturer Part Number* -> Mfr. Part Number, *Manufacturer* -> Manufacturer,
   **Quantity -> Quantity (easy to miss; leaving it unmapped gives 1 on every line)**,
   *Customer Part Number* -> Customer Part Number.
3. Before adding to cart, compare each quantity with the script's printout.

## JLCPCB / LCSC

`bom/bom-jlcpcb.csv` has JLCPCB's assembly headers (Comment, Designator,
Footprint, LCSC Part #). LCSC numbers are blank; fill them only if you order
assembly there.
