# Modem: undecided (generic header)

The cellular modem board is **not chosen yet**. Both SparkFun boards
considered so far are retired:

- SparkFun LTE GNSS Breakout - SARA-R5 (GPS-18031): "retired from our catalog
  and no longer for sale" (sparkfun.com/products/18031).
- SparkFun LTE Stick - LARA-R6 (CEL-23618): also listed as retired by SparkFun;
  DigiKey shows it as no longer manufactured, remaining stock only.

The plan is to prove the rest of the board first, then pick a modem. The
deployment site is rural Southern California (testing at Borrego Springs), so
check carrier band coverage there (e.g. T-Mobile band 71, AT&T/Verizon LTE-M)
when choosing.

## Board header J501 (1x10, 2.54 mm, jumper wires)

| Pin | Net | Use |
|---|---|---|
| 1 | `+5V` | modem supply (TSR 2-2450 rail, 470 uF bulk at the header) |
| 2 | `+3V3` | logic reference / small loads only (TSR 1-2433, 1 A shared) |
| 3 | `GND` | |
| 4 | `MDM_TXD` | modem TXD (data out) -> ESP32 GPIO19 (UART1 RX) |
| 5 | `MDM_RXD` | modem RXD (data in) <- ESP32 GPIO18 (UART1 TX) |
| 6 | `MDM_RTS` | <- ESP32 GPIO23 |
| 7 | `MDM_CTS` | -> ESP32 GPIO5 |
| 8 | `MDM_PWR_ON_N` | open-drain 2N7000 from MCP23017 GPA1 (expander high = line low) |
| 9 | `MDM_RESET_N` | open-drain 2N7000 from MCP23017 GPA2 |
| 10 | `MDM_SPARE_RAW` | spare input (RI, status, network LED...) -> 1k -> MCP23017 GPA5 |

UART and the spare input are **3.3 V logic**: the chosen board must have
3.3 V I/O on its header (or its own level shifting). Open-drain controls suit
the usual active-low PWR_ON / RESET pins of u-blox, Quectel and SIMCom modules.

## Choosing a modem: checklist

- In production with more than one source.
- 3.3 V UART on 0.1 in pins, with RTS/CTS.
- Runs from 5 V (or 3.3 V at its peak current; check the 1 A 3.3 V budget).
- LTE-M or Cat 1 bands for the test site; antenna connector (U.FL or SMA).
- A maintained Arduino/ESP32 library and an AT-command manual.

## Power budget on +5 V (TSR 2-2450, 2 A)

Devkit ~0.25 A, GPS ~0.03 A, HBX pull-ups negligible: about 1.7 A is left
for the modem's peaks. Cat-1 and LTE-M modules usually peak well under that
at 5 V, but check the chosen module's datasheet.
