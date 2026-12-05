# ESP32 pin map (v0 draft)

**Board:** ideaspark ESP32 + 0.96 in SSD1306 OLED devkit, 30-pin (DOIT DevKit V1
layout), CH340, ESP32-D0WD-V3, **4 MB flash, no PSRAM**. Same module as the
star tracker (`star-tracker-gears`, FIRMWARE.md section 4). It plugs into two
1x15 sockets, rows 27.94 mm (1.1 in) apart, OLED side up.

Rules followed: GPIO 6-11 are flash (not on the header anyway); TX0/RX0 stay
free for USB flashing; strapping pins 0, 2, 12, 15 are left unconnected
(5 is used, see below); 34/35/36/39 are input-only and get inputs only; the
OLED and every I2C part share GPIO 21/22.

| GPIO | Socket pin | Net | Dir | To | Notes |
|---|---|---|---|---|---|
| 36 (VP) | L2 | `INA_ALERT_N` | in | INA260 Alert | input-only, 10k pull-up |
| 39 (VN) | L3 | `IOX_INT_N` | in | MCP23017 INTA | input-only, 10k pull-up |
| 34 | L4 | `GPS_PPS` | in | GPS PPS | input-only |
| 35 | L5 | `RTC_SQW_N` | in | DS3231 SQW | input-only, 10k pull-up, RTC-capable (ext0 deep-sleep wake) |
| 32 | L6 | `IMU_SCL` | io | IMU socket J704 (off-board IMU) | second I2C controller, 2.2k pull-up, 100 kHz |
| 33 | L7 | `IMU_SDA` | io | IMU socket J704 | second I2C controller, 2.2k pull-up |
| 25 | L8 | `HBX_AZ_CLK` | io | 2N7000 shifter CH1 -> HBX pin 6 | |
| 26 | L9 | `HBX_AZ_DATA` | io | shifter CH2 -> HBX pin 7 | |
| 27 | L10 | `HBX_ALT_CLK` | io | shifter CH3 -> HBX pin 4 | |
| 14 | L11 | `HBX_ALT_DATA` | io | shifter CH4 -> HBX pin 5 | PWM glitch at boot is harmless behind the shifter |
| 12 | L12 | - | - | - | strapping (flash voltage), unused |
| 13 | L13 | `HBX_AUX_CLK` | io | shifter CH5 -> HBX pin 2 | |
| 23 | R1 | `MDM_RTS` | out | modem RTS (J501-6) | UART flow control |
| 22 | R2 | `I2C_SCL` | io | OLED 0x3C, MCP23017 0x20, INA260 0x40, DS3231 0x68 | 4.7k pull-ups on the board |
| 1 / 3 | R3 / R4 | - | - | USB serial (CH340) | kept free |
| 21 | R5 | `I2C_SDA` | io | as SCL | |
| 19 | R6 | `MDM_TXD` | in | modem TXD, data out (J501-4) | UART1 RX |
| 18 | R7 | `MDM_RXD` | out | modem RXD, data in (J501-5) | UART1 TX |
| 5 | R8 | `MDM_CTS` | in | modem CTS (J501-7) | strapping pin (SDIO timing only), idles high from the modem: low risk |
| 17 | R9 | `GPS_RXD` | out | GPS RX | UART2 TX |
| 16 | R10 | `GPS_TXD` | in | GPS TX | UART2 RX |
| 4 | R11 | `HBX_AUX_DATA` | io | shifter CH6 -> HBX pin 3 | |
| 2 | R12 | - | - | - | strapping (download mode), unused |
| 15 | R13 | - | - | - | strapping, unused |

Power pins: L14/R14 GND; L15 VIN <- board +5 V through a 1N5817; R15 3V3
**not connected** (the devkit's own regulator powers the ESP32; the board's
TSR 1-2433 powers everything else at 3.3 V).

## Slow signals on the MCP23017 (I2C 0x20)

The 30-pin devkit has no spare fast GPIOs left, so everything slow lives on
the expander:

| Pin | Net | Dir | Use |
|---|---|---|---|
| GPA0 | `SCOPE_EN` | out | scope 12 V switch (IRF4905 via 2N3904) |
| GPA1 | `MODEM_ON` | out | modem PWR_ON via 2N7000 (high = pull PWR_ON low) |
| GPA2 | `MODEM_RESET` | out | modem RESET via 2N7000 |
| GPA3 | `GPS_EN` | out | GPS enable (10k pull-up: on by default) |
| GPA4 | `GPS_FIX` | in | GPS fix output |
| GPA5 | `MDM_SPARE_IN` | in | modem spare input, J501-10 (1k series) |
| GPB0 | `SHUTTER_TRIG` | out | PC817 #1, camera tip (100k pull-down: off while the pin floats at power-up) |
| GPB1 | `FOCUS_TRIG` | out | PC817 #2, camera ring (100k pull-down) |
| GPA6, GPB2-GPB6 | `IOX_*` | - | spare header J701 |
| GPB7 | `IOX_GPB7` | out | spare header J701 (output-only on current silicon) |
| GPA7 | `STAT_LED_A` | out | status LED (GPA7/GPB7 are output-only on current silicon) |

Moved off the ESP32 compared with the first draft: modem power/reset, GPS
enable/fix, scope enable, status LED, and the camera shutter/focus lines (to
free GPIO32/33 for the IMU bus; exposures are seconds long, so I2C latency
of a millisecond does not matter). Dropped: scope current sense (the INA260
measures the whole board, scope included).

## I2C buses

| Bus | Pins | Pull-ups | Devices |
|---|---|---|---|
| I2C0 (on-board) | GPIO21 SDA, GPIO22 SCL | 4.7k | MCP23017 0x20, OLED 0x3C, INA260 0x40, DS3231 0x68 |
| I2C1 (IMU cable) | GPIO33 SDA, GPIO32 SCL | 2.2k (plus the breakout's own) | LSM6DSOX 0x6A, LIS3MDL 0x1C |

No address is shared, so the IMU could also sit on I2C0. It has its own
controller so that a fault on the ~1 m cable cannot hang the on-board bus.
Neither GPIO32 nor GPIO33 is a strapping pin. See docs/alignment.md.

## Flash

4 MB on the devkit. With the star tracker's partition table (2 x 1.75 MB app,
384 KB LittleFS) the scheduler has ~384 KB for JSON schedules and logs:
ample for a 12-night target list.
