# HBX (handbox) port pinout

The 8P8C (RJ-45 style) HBX port on the ETX-90EC, also used by the Autostar
#497 and the LX90. Three independent public sources give the same assignment.

**Orientation:** locking tab facing **down**, looking **into the jack**: pins
run **8 7 6 5 4 3 2 1** from left to right (so pin 1 is on the right). This is
how the LX90 diagram is drawn. Weasner's #492 page gives the same order as seen
on the handbox board: pad 1 is square, and with the keypad side down the pads
go 1 to 8 from left to right.

| Pin | Signal | Board net | ESP32 (via 2N7000 shifter + 100 ohm) |
|---|---|---|---|
| 1 | +12 V (from the scope) | `HBX_P1_12V` | none; passed through only |
| 2 | AUX clock | `HBX_P2_AUX_CLK` | GPIO13 (`HBX_AUX_CLK`) |
| 3 | AUX data | `HBX_P3_AUX_DATA` | GPIO4 (`HBX_AUX_DATA`) |
| 4 | Alt (Dec) clock | `HBX_P4_ALT_CLK` | GPIO27 (`HBX_ALT_CLK`) |
| 5 | Alt (Dec) data | `HBX_P5_ALT_DATA` | GPIO14 (`HBX_ALT_DATA`) |
| 6 | Az (RA) clock | `HBX_P6_AZ_CLK` | GPIO25 (`HBX_AZ_CLK`) |
| 7 | Az (RA) data | `HBX_P7_AZ_DATA` | GPIO26 (`HBX_AZ_DATA`) |
| 8 | Ground | `GND` | board ground |

The two jacks (scope side and handbox side) are wired pin for pin: the stock
handbox cable is 1:1, not an Ethernet crossover.

## Sources (all opened 2026-12-05)

| Source | What it says | Agrees? |
|---|---|---|
| Weasner, "ETX-90EC hand controller repair (#492)": https://www.weasner.com/etx/techtips/2010/ec_repair.html | Board pads: 1 +12VDC, 2 AUX CLK, 3 AUX DATA, 4 ALT CLK, 5 "A/A DATA", 6 AZ CLK, 7 "A/A DATA", 8 GND. ETX-90EC specifically. | yes |
| LX90 pinouts mirror, "AutoStar HBX Port" diagram: https://bissonex.github.io/meade-classic-lx90/websites/jan.eaglecreekobservatory.org/autohbx.jpg (from .../pinouts.html) | 1 12v, 2 Aux Clk, 3 Aux Data, 4 Alt Clk, 5 A/A Data, 6 Az Clk, 7 A/A Data, 8 Ground; drawn tab down, pins 8..1 left to right. Page also warns against crossover cables. | yes |
| EQMOD-ETX (ozarchie), `Software/EQG2HBX/EQG2HBXE32/src/Hardware.h`, commit 82695bf: https://github.com/ozarchie/EQMOD-ETX | "Pin8 Gnd, Pin7 HDAAz, Pin6 HCLAz, Pin5 HDAAlt, Pin4 HCLAlt, Pin3 HDAAux, Pin2 HCLAux, Pin1 Vbat". Its Fritzing schematic (`Hardware/EQG2HBXESP32_schem.png`, ETX-60AT) shows 1 +V, 4 CLK2, 6 CLK1, 7 DATA, 8 GND. | yes |

The first two label both pins 5 and 7 "A/A data" (Alt/Az data). EQMOD-ETX
resolves it: **5 = Alt data, 7 = Az data**, matching each data pin to the clock
beside it. Older EQMOD-ETX sketches (`EQG2HBXWiFi`, `EQG2HBXMega`) number the
pins differently. They target the ETX-60AT, where (per the EQMOD-ETX README)
the data lines are joined, so I followed the newest ESP32 version, which
agrees with the two Meade-specific sources.

Also read: Weasner's "497 HBX cable" letter
(https://www.weasner.com/etx/autostar/2008/497HBXcable.html) confirms the
cable is 1:1 but names no signals.

## Notes for the board

- EQMOD-ETX's README: standard 10k level-shifter pull-ups were too strong on
  the ETX-60 and broke communication; 47k-56k worked. This board fits 47k;
  to try stronger pull-ups, fit a lower value in the same holes.
- Drive the bus only with the #497 unplugged. With it plugged in, the
  board should only listen (sniff).
- Before the first connection, meter the SNIFF header: pin 1 to pin 8
  should read about +12 V with the scope powered.
