# Modem: SparkFun LTE GNSS Breakout - SARA-R5

Chosen module: **SparkFun LTE GNSS Breakout - SARA-R5**, SparkFun SKU
**GPS-18031** (not WRL-18031). u-blox SARA-R510M8S-00B: LTE-M (Cat M1),
plus a GNSS receiver, nano-SIM, SMA antennas.

> **Status 2026-12-05: SparkFun lists GPS-18031 as retired ("no longer for
> sale") and names no replacement.** Buy from remaining distributor stock or
> pick an alternative before committing. The 00B module version also lacks
> NB-IoT and LTE bands 66/71/85 (check coverage for your carrier).

## Wiring (board header J501, 1x10, 2.54 mm, jumper wires)

| J501 | Net | Breakout pin | Notes |
|---|---|---|---|
| 1 | `+5V` | V_EXT | breakout accepts ~3.7-6.0 V; ~0.4 A peaks. 470 uF on our side |
| 2 | `GND` | GND | |
| 3 | `MDM_TXD` | TXD (UART1 out) | -> ESP32 GPIO19 |
| 4 | `MDM_RXD` | RXD (UART1 in) | <- ESP32 GPIO18 |
| 5 | `MDM_RTS` | RTS | <- ESP32 GPIO23 |
| 6 | `MDM_CTS` | CTS | -> ESP32 GPIO5 |
| 7 | `MDM_ON_N` | SARA_ON | open-drain 2N7000 from MCP23017 GPA1 |
| 8 | `MDM_RESET_N` | RESET | open-drain 2N7000 from MCP23017 GPA2 |
| 9 | `MDM_RI_RAW` | RI | 1k -> MCP23017 GPA5 |
| 10 | `GND` | GND | |

The breakout's PTH UART pins are 3.3 V logic, so they wire straight to the
ESP32. **TODO before wiring:** confirm the exact PTH pin names and any solder
jumpers that must be changed to free UART1 from the on-board USB bridge, from
SparkFun's hookup guide and schematic. (I could not open the hookup guide from
here: learn.sparkfun.com returned HTTP 403 to automated fetches.)

## Power sequence (firmware)

1. Board power up: `MODEM_ON` low (SARA_ON released), `MODEM_RESET` low.
2. Power on: set `MODEM_ON` high for ~1 s (SARA_ON pulled low), then low.
   Wait for the AT prompt on UART1 (up to several seconds).
3. Power off: send `AT+CPWROFF`; as a fallback hold `MODEM_ON` high ~5 s.
4. Hard reset (last resort): `MODEM_RESET` high briefly.

Pulse widths are from the u-blox SARA-R5 system integration manual as
summarised for this project; check them against the manual for your module
version.

## Is the documentation good enough to write the firmware?

For the code side, yes: SparkFun's u-blox SARA-R5 Arduino library wraps the
AT command set (network attach, sockets, MQTT/HTTP, power control), there are
examples, and u-blox publishes the full AT-command manual and system
integration manual. The gaps are hardware ones: the board is retired, and the
PTH pin names still need confirming from the hookup guide (above).
