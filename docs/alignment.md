# Automated rough alignment (IMU)

Goal: set the scope down at a dark site and have it align itself, instead of
the manual three-star routine on the #497.

## What the board has

| Input | Part | Gives |
|---|---|---|
| Position + time | Adafruit Ultimate GPS (UART + PPS), DS3231 RTC | latitude, longitude, UTC to well under a second |
| Level + heading | Adafruit 4517: LSM6DSOX accel/gyro (0x6A) + LIS3MDL magnetometer (0x1C) | tilt of the optical tube, magnetic heading |

The IMU mounts **on the scope** (on the optical tube or fork arm, away from the
motors and the 12 V wiring), not on the board. It plugs into the board's IMU
socket (J704, Qwiic order GND, 3V3, SDA, SCL) with a premade STEMMA QT to
0.1 in male cable of 0.5-1 m. It sits on the ESP32's second I2C controller
(GPIO33 SDA, GPIO32 SCL, 2.2k pull-ups, 100 kHz) so a fault on the long cable
cannot hang the on-board bus. 100 kHz over ~1 m is about the practical limit;
if the link is flaky, a SparkFun QwiicBus differential extender is the
fallback.

Why this IMU: both chips are plain I2C with no clock stretching. The BNO085's
I2C mode relies on clock stretching, which the classic ESP32 handles badly.

## What firmware does with it

1. GPS fix gives latitude, longitude and UTC; the RTC carries time when the
   GPS is off.
2. Accelerometer gives the tube's tilt (level and altitude angle).
3. Magnetometer gives heading, after:
   - tilt compensation from the accelerometer,
   - hard- and soft-iron calibration (rotate the scope through azimuth and
     altitude once on site, with the motors running as they will at night),
   - magnetic declination from the World Magnetic Model at the GPS position:
     about 11 deg E near Borrego Springs. Firmware computes it rather than
     using a fixed number.
4. With position, time, level and true heading, the scope knows roughly where
   it points and can slew to Polaris (or the pole) and to targets.

## Accuracy

A few degrees: enough to find the pole region and put bright targets in a
wide field, not enough for imaging. Final pointing needs plate solving
(camera frame -> solved coordinates -> sync), planned for a later phase on a
laptop or Raspberry Pi.

## Checks when the hardware arrives

- Mount the IMU where the magnetometer reads steadily while the motors slew.
- Compare the IMU heading with a phone compass and with Polaris at night.
- Confirm I2C at 100 kHz over the chosen cable length (scan both addresses).
