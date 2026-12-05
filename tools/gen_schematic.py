"""Generate the etx90ec-controller KiCad schematic (v0 draft, all through-hole).

    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" tools/gen_schematic.py

Every part, value, net and BOM field lives in this file. The .kicad_sch files
are outputs: edit here and regenerate, or (once the draft settles) abandon the
generator and continue in Eeschema.

Design rule: every part is through-hole for hand assembly. Sub-systems that
would need SMD (GPS, RTC, power monitor, modem) are commercial breakout
boards plugged into 2.54 mm sockets.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from schgen import Sheet, render_sheet, custom_lib_text, uid, PROJECT  # noqa

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "kicad")

# ---------------------------------------------------------------- footprints
R_AX = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"
C_DISC = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm"
CP5 = "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm"
CP8 = "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm"
CP10 = "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm"
LED3 = "LED_THT:LED_D3.0mm"
TO92 = "Package_TO_SOT_THT:TO-92_Inline"
TO220 = "Package_TO_SOT_THT:TO-220-3_Vertical"
DO41 = "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal"
DO201 = "Diode_THT:D_DO-201AE_P15.24mm_Horizontal"


def HDR(n):
    return "Connector_PinHeader_2.54mm:PinHeader_1x%02d_P2.54mm_Vertical" % n


def SOCK(n):
    return "Connector_PinSocket_2.54mm:PinSocket_1x%02d_P2.54mm_Vertical" % n


SHEETS = []


def sheet(name, title):
    s = Sheet(name, title, len(SHEETS) + 1)
    SHEETS.append(s)
    return s


def R(sh, val, a, b, dnp=False, note=None):
    return sh.add("Device:R", "R?", val, {"1": a, "2": b}, footprint=R_AX, dnp=dnp, note=note)


def C(sh, val, a, b):
    return sh.add("Device:C", "C?", val, {"1": a, "2": b}, footprint=C_DISC)


def CP(sh, val, a, b, fp=CP5):
    return sh.add("Device:C_Polarized", "C?", val, {"1": a, "2": b}, footprint=fp)


def LED(sh, val, a, k):
    return sh.add("Device:LED", "D?", val, {"A": a, "K": k}, footprint=LED3)


def FLAG(sh, net):
    n = sh.counters.get("#FLG", 0) + 1
    sh.counters["#FLG"] = n
    return sh.add("power:PWR_FLAG", "#FLG%d%02d" % (sh.index, n), "PWR_FLAG", {"1": net})


def N7000(sh, g, s, d, note=None):
    return sh.add("Transistor_FET:2N7000", "Q?", "2N7000", {"G": g, "S": s, "D": d},
                  footprint=TO92, note=note)


def NPN(sh, b, e, c):
    return sh.add("Transistor_BJT:2N3904", "Q?", "2N3904", {"B": b, "E": e, "C": c},
                  footprint=TO92)


def PFET(sh, g, s, d, note=None):
    return sh.add("Transistor_FET:IRF4905", "Q?", "IRF4905", {"G": g, "S": s, "D": d},
                  footprint=TO220, note=note)


def breakout(sh, value, pins, note, sock=True):
    """A plug-in breakout board: a 1xN socket, pin i -> (label, net)."""
    n = len(pins)
    nets = {str(i + 1): net for i, (_, net) in enumerate(pins)}
    order = ", ".join("%d=%s" % (i + 1, lab) for i, (lab, _) in enumerate(pins))
    return sh.add("Connector_Generic:Conn_01x%02d" % n, "J?", value, nets,
                  footprint=SOCK(n) if sock else HDR(n),
                  note=note + " Socket order: " + order)


# ======================================================================= power
p = sheet("power", "Power: 12 V input, protection, INA260 metering, LVD, rails, scope output")
p.add("Connector:Screw_Terminal_01x02", "J?", "12V BATT", {"1": "VIN_RAW", "2": "GND"},
      footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal")
p.add("Connector:Barrel_Jack", "J?", "12V IN 5.5x2.1 (centre +)", {"1": "VIN_RAW", "2": "GND"},
      footprint="Connector_BarrelJack:BarrelJack_CUI_PJ-063AH_Horizontal")
p.add("Device:Fuse", "F?", "5A ATO blade", {"1": "VIN_RAW", "2": "VIN_FUSED"},
      footprint="Fuse:FuseHolder_Blade_ATO_Littelfuse_FLR_178.6165",
      note="THT ATO blade holder, Littelfuse FLR 178.6165 (KiCad stock footprint, drawn from the Littelfuse datasheet)")
PFET(p, "RP_GATE", "VBAT_PROT", "VIN_FUSED",
     note="Reverse-polarity P-FET: drain to input, source to load, gate to GND")
R(p, "100k", "RP_GATE", "GND")
p.add("Device:D_Zener", "D?", "1N4740A 10V", {"K": "VBAT_PROT", "A": "RP_GATE"}, footprint=DO41)
p.add("Diode:1.5KExxA", "D?", "1.5KE18A", {"1": "VBAT_PROT", "2": "GND"}, footprint=DO201,
      note="unidirectional TVS, cathode (pin 1) to VBAT_PROT")
CP(p, "470uF 35V", "VBAT_PROT", "GND", fp=CP10)
C(p, "100nF", "VBAT_PROT", "GND")
# power monitor: Adafruit INA260 (integrated 2 mOhm shunt, 0x40)
p.add("Connector:Screw_Terminal_01x02", "J?", "TO INA260 Vin+/Vin- TERMINAL",
      {"1": "VBAT_PROT", "2": "VBAT_MEAS"},
      footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
      note="Battery current runs by wire from here to the INA260's own screw terminal (0.1 in header pins are ~3 A max)")
breakout(p, "ADAFRUIT INA260 (0x40)",
         [("VCC", "+3V3"), ("GND", "GND"), ("SCL", "I2C_SCL"), ("SDA", "I2C_SDA"),
          ("Alert", "INA_ALERT_N"), ("VBus", "VBAT_MEAS"), ("Vin+", None), ("Vin-", None)],
         "Adafruit 4226. Vin+/Vin- header pins unused (current goes through its terminal block). "
         "TODO verify header order and the VBus jumper on the breakout.")
# low-voltage disconnect: LM393 + TL431, drives IRF4905
p.add("Reference_Voltage:TL431LP", "U?", "TL431 (2.495 V)", {"REF": "VREF_2V5", "K": "VREF_2V5", "A": "GND"},
      footprint=TO92)
R(p, "10k", "VBAT_MEAS", "VREF_2V5")
R(p, "120k", "VBAT_MEAS", "LVD_SENSE", note="2.495 V*(1+120k/33k) = 11.57 V nominal")
R(p, "33k", "LVD_SENSE", "GND")
R(p, "4.7M", "LVD_OK", "LVD_SENSE", note="hysteresis. TODO tune: ~11.3 V off, >=12.6 V re-arm")
C(p, "100nF", "LVD_SENSE", "GND")
p.add("Comparator:LM393", "U?", "LM393N", {"+": "LVD_SENSE", "-": "VREF_2V5", "1": "LVD_OK"},
      unit=1, footprint="Package_DIP:DIP-8_W7.62mm")
p.add("Comparator:LM393", "U1%02d" % p.counters["U"], "LM393N", {"+": "GND", "-": "VREF_2V5", "7": None},
      unit=2, footprint="Package_DIP:DIP-8_W7.62mm", note="unused half, inputs parked")
p.add("Comparator:LM393", "U1%02d" % p.counters["U"], "LM393N", {"V+": "VBAT_MEAS", "V-": "GND"},
      unit=3, footprint="Package_DIP:DIP-8_W7.62mm")
C(p, "100nF", "VBAT_MEAS", "GND")
R(p, "100k", "VBAT_MEAS", "LVD_OK")
N7000(p, "LVD_OK", "GND", "LVD_DRV")
R(p, "10k", "LVD_DRV", "LVD_GATE")
R(p, "100k", "VBAT_MEAS", "LVD_GATE")
PFET(p, "LVD_GATE", "VBAT_MEAS", "VBAT_SW", note="LVD switch: on while LVD_OK is high")
CP(p, "100uF 35V", "VBAT_SW", "GND", fp=CP8)
# rails: Traco TSR drop-in switchers
p.add("Converter_DCDC:TSR2-2450", "U?", "TSR 2-2450 (5V 2A)",
      {"Vin": "VBAT_SW", "Vout": "+5V", "GND": "GND"},
      footprint="Converter_DCDC:Converter_DCDC_TRACO_TSR2-xxxx_THT")
CP(p, "22uF 35V", "VBAT_SW", "GND")
CP(p, "22uF 35V", "+5V", "GND")
p.add("Converter_DCDC:TSR_1-2433", "U?", "TSR 1-2433 (3.3V 1A)",
      {"Vin": "VBAT_SW", "Vout": "+3V3", "GND": "GND"},
      footprint="Converter_DCDC:Converter_DCDC_TRACO_TSR-1_THT")
CP(p, "22uF 35V", "VBAT_SW", "GND")
CP(p, "22uF 35V", "+3V3", "GND")
p.add("Diode:1N5817", "D?", "1N5817", {"A": "+5V", "K": "DEVKIT_VIN"}, footprint=DO41,
      note="Devkit VIN feed. Blocks a laptop on the devkit USB from back-feeding the board 5 V rail")
# scope power output: IRF4905 high-side, 2N3904 driver, PTC
PFET(p, "SCOPE_GATE", "VBAT_SW", "SCOPE_SW", note="scope 12 V high-side switch")
R(p, "100k", "SCOPE_GATE", "VBAT_SW")
R(p, "10k", "SCOPE_GATE", "SCOPE_DRV")
NPN(p, "SCOPE_B", "GND", "SCOPE_DRV")
R(p, "10k", "SCOPE_EN", "SCOPE_B")
R(p, "100k", "SCOPE_B", "GND", note="scope stays off while the expander pin floats at boot")
p.add("Device:Polyfuse", "F?", "MF-RHT200 (2 A hold)", {"1": "SCOPE_SW", "2": "SCOPE_PWR"},
      footprint="Fuse:Fuse_Bourns_MF-RHT200")
p.add("Connector:Barrel_Jack", "J?", "SCOPE 12V OUT 5.5x2.1", {"1": "SCOPE_PWR", "2": "GND"},
      footprint="Connector_BarrelJack:BarrelJack_CUI_PJ-063AH_Horizontal")
C(p, "100nF", "SCOPE_PWR", "GND")
for n in ("GND", "VBAT_MEAS", "VBAT_SW"):
    FLAG(p, n)
p.note("Chain: VIN_RAW -> 5 A ATO fuse -> IRF4905 reverse-polarity -> 1.5KE18A + 470 uF -> INA260 (wired) -> LVD IRF4905 (LM393 + TL431) -> VBAT_SW")
p.note("Rails: TSR 2-2450 +5V (devkit VIN via 1N5817, HBX pull-ups, GPS, modem header); TSR 1-2433 +3V3 (RTC, INA260, expander, shifter gates). The devkit makes its own 3.3 V.")
p.note("Scope output: IRF4905 + 2N3904, MF-RHT200 PTC. Current/fault: read from the INA260 (no separate sense).")
p.note("TODO: ETX-90EC base takes a 5.5 mm plug at 12 V; inner pin (2.1 vs 2.5 mm) and polarity unconfirmed. J105 defaults to 5.5x2.1 centre +; match it (and the cable) once confirmed.")

# ========================================================================= mcu
m = sheet("mcu", "MCU: ideaspark ESP32 + 0.96 in OLED devkit (30-pin) on sockets")
LEFT = [("EN", None), ("IO36", "INA_ALERT_N"), ("IO39", "IOX_INT_N"), ("IO34", "GPS_PPS"),
        ("IO35", "RTC_SQW_N"), ("IO32", "IMU_SCL"), ("IO33", "IMU_SDA"),
        ("IO25", "HBX_AZ_CLK"), ("IO26", "HBX_AZ_DATA"), ("IO27", "HBX_ALT_CLK"),
        ("IO14", "HBX_ALT_DATA"), ("IO12", None), ("IO13", "HBX_AUX_CLK"),
        ("GND", "GND"), ("VIN", "DEVKIT_VIN")]
RIGHT = [("IO23", "MDM_RTS"), ("IO22", "I2C_SCL"), ("TX0", None), ("RX0", None),
         ("IO21", "I2C_SDA"), ("IO19", "MDM_TXD"), ("IO18", "MDM_RXD"),
         ("IO5", "MDM_CTS"), ("IO17", "GPS_RXD"), ("IO16", "GPS_TXD"),
         ("IO4", "HBX_AUX_DATA"), ("IO2", None), ("IO15", None), ("GND", "GND"),
         ("3V3", None)]
m.add("Connector_Generic:Conn_01x15", "J?", "DEVKIT LEFT (EN..VIN)",
      {str(i + 1): n for i, (_, n) in enumerate(LEFT)}, footprint=SOCK(15),
      note="ideaspark ESP32 OLED devkit, left column top->bottom: " + ", ".join(a for a, _ in LEFT))
m.add("Connector_Generic:Conn_01x15", "J?", "DEVKIT RIGHT (IO23..3V3)",
      {str(i + 1): n for i, (_, n) in enumerate(RIGHT)}, footprint=SOCK(15),
      note="ideaspark ESP32 OLED devkit, right column top->bottom: " + ", ".join(a for a, _ in RIGHT))
m.note("Carrier for the ideaspark ESP32 + 0.96 in SSD1306 OLED devkit (30-pin, DOIT DevKit V1 layout, CH340, ESP32-D0WD-V3, 4 MB flash, no PSRAM).")
m.note("Socket pin order: LEFT " + " ".join(a for a, _ in LEFT) + "   |   RIGHT " + " ".join(a for a, _ in RIGHT))
m.note("Sockets: 2x PinSocket_1x15_P2.54mm_Vertical, rows 27.94 mm (1.1 in) apart, as J20/J21 in star-tracker-gears star_tracker_ctrl.kicad_pcb (measured there).")
m.note("OLED is SSD1306 at I2C 0x3C on GPIO21/22 (shared bus). Mount the devkit OLED-side UP; keep tall parts away from the display.")
m.note("Devkit 3V3 pin is deliberately NOT connected to the board +3V3 rail. Devkit VIN is fed from board +5V through a 1N5817.")
m.note("Unused on purpose: EN, TX0/RX0 (USB serial), IO12/IO2/IO15 (strapping), 3V3.")

# ========================================================================= hbx
h = sheet("hbx", "HBX: scope + handbox RJ-45 pass-through, sniff header, 2N7000 shifters")
# HBX pinout (docs/hbx-pinout.md): 1 +12V, 2 AUX clk, 3 AUX data, 4 ALT clk,
# 5 ALT data, 6 AZ clk, 7 AZ data, 8 GND. Three public sources agree.
JACKNET = {1: "HBX_P1_12V", 2: "HBX_P2_AUX_CLK", 3: "HBX_P3_AUX_DATA", 4: "HBX_P4_ALT_CLK",
           5: "HBX_P5_ALT_DATA", 6: "HBX_P6_AZ_CLK", 7: "HBX_P7_AZ_DATA", 8: "GND"}
JACK = {str(i): n for i, n in JACKNET.items()}
RJ = "Connector_RJ:RJ45_Amphenol_54602-x08_Horizontal"
h.add("Connector:RJ45", "J?", "TO SCOPE (HBX)", dict(JACK), footprint=RJ,
      note="8P8C THT, no magnetics. Wired pin-for-pin to the handbox jack. Pin 1 = +12V from the scope.")
h.add("Connector:RJ45", "J?", "TO #497 HANDBOX", dict(JACK), footprint=RJ)
sniff = dict(JACK)
sniff.update({"9": "GND", "10": "GND"})
h.add("Connector_Generic:Conn_02x05_Odd_Even", "J?", "HBX SNIFF 2x5", sniff,
      footprint="Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical")
# (ESP32 net, HBX jack pin)
CH = [("HBX_AZ_CLK", 6), ("HBX_AZ_DATA", 7), ("HBX_ALT_CLK", 4), ("HBX_ALT_DATA", 5),
      ("HBX_AUX_CLK", 2), ("HBX_AUX_DATA", 3)]
for i, (lv, pin) in enumerate(CH):
    n = i + 1
    hv = "HBX_CH%d_5V" % n
    N7000(h, "+3V3", lv, hv)
    R(h, "100R", hv, JACKNET[pin], note="series, jack pin %d" % pin)
    R(h, "47k", lv, "+3V3")
    R(h, "47k", hv, "+5V")
h.note("HBX pinout (tab down, looking into the jack, pins 8..1 left to right): 1 +12V, 2 AUX clk, 3 AUX data, 4 ALT clk, 5 ALT data, 6 AZ clk, 7 AZ data, 8 GND. See docs/hbx-pinout.md.")
h.note("Channels: CH1 AZ clk -> pin 6, CH2 AZ data -> 7, CH3 ALT clk -> 4, CH4 ALT data -> 5, CH5 AUX clk -> 2, CH6 AUX data -> 3. 47k pull-ups both sides (EQMOD-ETX: 10k is too strong); to try stronger pull-ups, fit a lower value in the same holes.")
h.note("Pin 1 (+12V from the scope) is passed through only, never connected to a board rail. Pin 8 is board GND.")
h.note("Drive the bus only with the #497 handbox unplugged; with it plugged in, the board can only listen.")
h.note("2N7000 Vgs(th) is up to 3 V, so a 3.3 V gate is marginal: verify edges on the bench; BS170 is a drop-in alternative.")
h.note("No ESD parts (all-THT build). Meter the SNIFF header before first connection: pin 1 should read about +12 V.")

# ===================================================================== gps_rtc
g = sheet("gps_rtc", "GPS (Adafruit Ultimate GPS) and RTC (Adafruit DS3231) breakouts")
breakout(g, "ADAFRUIT ULTIMATE GPS",
         [("VIN", "+5V"), ("GND", "GND"), ("TX", "GPS_TXD"), ("RX", "GPS_RXD"),
          ("PPS", "GPS_PPS"), ("FIX", "GPS_FIX"), ("EN", "GPS_EN"), ("VBAT", None),
          ("3.3V", None)],
         "Adafruit 746 (PA1616S, u.FL, CR1220 holder). VIN 3-5.5 V; I/O 3.3 V. "
         "TODO: socket order here is by function, NOT the breakout's physical order; match the silkscreen at layout.")
breakout(g, "ADAFRUIT DS3231 RTC (0x68)",
         [("VIN", "+3V3"), ("GND", "GND"), ("SCL", "I2C_SCL"), ("SDA", "I2C_SDA"),
          ("SQW", "RTC_SQW_N"), ("32K", None)],
         "Adafruit 3013 (CR1220 on board). TODO: match socket order to the silkscreen at layout.")
R(g, "10k", "RTC_SQW_N", "+3V3")
C(g, "100nF", "+3V3", "GND")
g.note("RTC_SQW_N -> GPIO35 (RTC-capable, ext0 wake from deep sleep). GPS_EN and GPS_FIX go to the MCP23017.")
g.note("I2C: DS3231 0x68, INA260 0x40, MCP23017 0x20, devkit OLED 0x3C. No clashes.")

# ======================================================================= modem
md = sheet("modem", "Modem: generic jumper-wire header (modem board TBD)")
breakout(md, "MODEM HEADER (board TBD)",
         [("5V", "+5V"), ("3V3", "+3V3"), ("GND", "GND"), ("TXD (modem out)", "MDM_TXD"),
          ("RXD (modem in)", "MDM_RXD"), ("RTS (to modem)", "MDM_RTS"), ("CTS (from modem)", "MDM_CTS"),
          ("PWR_ON (open-drain)", "MDM_PWR_ON_N"), ("RESET (open-drain)", "MDM_RESET_N"),
          ("SPARE IN", "MDM_SPARE_RAW")],
         "1x10 jumper-wire header for a modem board not yet chosen. UART is 3.3 V logic. See docs/modem.md.",
         sock=False)
N7000(md, "MODEM_ON", "GND", "MDM_PWR_ON_N", note="PWR_ON open-drain: expander high = line pulled low")
R(md, "100k", "MODEM_ON", "GND")
N7000(md, "MODEM_RESET", "GND", "MDM_RESET_N", note="RESET open-drain")
R(md, "100k", "MODEM_RESET", "GND")
R(md, "1k", "MDM_SPARE_RAW", "MDM_SPARE_IN", note="series protection into the expander")
CP(md, "470uF 10V", "+5V", "GND", fp=CP10)
C(md, "100nF", "+5V", "GND")
md.note("Modem board undecided: SparkFun's SARA-R5 (GPS-18031) and LTE Stick LARA-R6 (CEL-23618) are both retired. Header is generic: 5V, 3V3, GND, UART with RTS/CTS (3.3 V), two open-drain controls, one spare input.")
md.note("PWR_ON and RESET are open-drain 2N7000s from MCP23017 GPA1/GPA2; the spare input goes to GPA5 through 1k. UART goes straight to ESP32 GPIO18/19/23/5.")
md.note("470 uF bulk at the header for transmit bursts (fit a larger low-ESR part if the chosen modem needs it).")

# ===================================================================== shutter
sh = sheet("shutter", "Camera remote: 3.5 mm TRS jack (cable to Canon E3 2.5 mm), opto-isolated")
sh.add("Connector_Audio:AudioJack3", "J?", "CAMERA 3.5mm TRS",
       {"T": "CAM_SHUTTER", "R": "CAM_FOCUS", "S": "CAM_GND"},
       footprint="Connector_Audio:Jack_3.5mm_CUI_SJ1-3523N_Horizontal",
       note="tip = shutter, ring = focus, sleeve = camera ground (isolated). Same Sky SJ1-3523N (stock KiCad footprint); premade 3.5 mm to Canon E3 2.5 mm cable to the 70D")
for trig, led, ind, cam, what in (("SHUTTER_TRIG", "SHUT_LED_A", "SHUT_IND_A", "CAM_SHUTTER", "shutter"),
                                   ("FOCUS_TRIG", "FOCUS_LED_A", "FOCUS_IND_A", "CAM_FOCUS", "focus")):
    R(sh, "330R", trig, led)
    sh.add("Isolator:PC817", "U?", "PC817", {"1": led, "2": "GND", "4": cam, "3": "CAM_GND"},
           footprint="Package_DIP:DIP-4_W7.62mm")
    R(sh, "1k", trig, ind)
    LED(sh, "LED 3mm " + what, ind, "GND")
    R(sh, "100k", trig, "GND", note="hold off while the expander pin floats at power-up")
sh.note("CAM_GND is isolated: it connects only to the opto transistors' emitters and the jack sleeve. Keep >2 mm creepage at layout.")

# ========================================================================== io
io = sheet("io", "I/O: MCP23017 expander, I2C pull-ups, I2C header")
GPIO = {"GPA0": "SCOPE_EN", "GPA1": "MODEM_ON", "GPA2": "MODEM_RESET", "GPA3": "GPS_EN",
        "GPA4": "GPS_FIX", "GPA5": "MDM_SPARE_IN", "GPA6": "IOX_GPA6", "GPA7": "STAT_LED_A"}
GPIO.update({"GPB%d" % i: "IOX_GPB%d" % i for i in range(2, 8)})
GPIO.update({"GPB0": "SHUTTER_TRIG", "GPB1": "FOCUS_TRIG"})
nets = {"V_{DD}": "+3V3", "V_{SS}": "GND", "SCK": "I2C_SCL", "SDA": "I2C_SDA",
        "A0": "GND", "A1": "GND", "A2": "GND", "~{RESET}": "IOX_RESET_N",
        "INTA": "IOX_INT_N", "INTB": None}
nets.update(GPIO)
io.add("Interface_Expansion:MCP23017x-x-SP", "U?", "MCP23017-E/SP (0x20)", nets,
       footprint="Package_DIP:DIP-28_W7.62mm")
C(io, "100nF", "+3V3", "GND")
R(io, "10k", "IOX_RESET_N", "+3V3")
R(io, "4.7k", "I2C_SDA", "+3V3")
R(io, "4.7k", "I2C_SCL", "+3V3")
R(io, "10k", "IOX_INT_N", "+3V3")
R(io, "10k", "INA_ALERT_N", "+3V3")
R(io, "10k", "GPS_EN", "+3V3", note="GPS on by default")
R(io, "1k", "STAT_LED_A", "STAT_LED_R")
LED(io, "LED 3mm status", "STAT_LED_R", "GND")
io.add("Connector_Generic:Conn_01x08", "J?", "IOX SPARE",
       {"1": "+3V3", "2": "IOX_GPA6", "3": "IOX_GPB2", "4": "IOX_GPB3", "5": "IOX_GPB4",
        "6": "IOX_GPB5", "7": "IOX_GPB6", "8": "IOX_GPB7"},
       footprint=HDR(8))
io.add("Connector_Generic:Conn_01x02", "J?", "IOX SPARE PWR", {"1": "+3V3", "2": "GND"},
       footprint=HDR(2))
io.add("Connector_Generic:Conn_01x04", "J?", "I2C EXPANSION",
       {"1": "GND", "2": "+3V3", "3": "I2C_SDA", "4": "I2C_SCL"}, footprint=HDR(4),
       note="Qwiic order (GND, 3V3, SDA, SCL) on a 2.54 mm header")
io.add("Connector_Generic:Conn_01x04", "J?", "IMU (off-board, Qwiic order)",
       {"1": "GND", "2": "+3V3", "3": "IMU_SDA", "4": "IMU_SCL"},
       footprint="Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Horizontal",
       note="Edge socket for the scope-mounted Adafruit 4517 (LSM6DSOX 0x6A + LIS3MDL 0x1C) via a ~1 m STEMMA QT to male-pin cable")
R(io, "2.2k", "IMU_SDA", "+3V3", note="second I2C bus, stronger pull-ups for the ~1 m cable")
R(io, "2.2k", "IMU_SCL", "+3V3")
io.note("MCP23017 map: GPA0 SCOPE_EN (out), GPA1 MODEM_ON (out), GPA2 MODEM_RESET (out), GPA3 GPS_EN (out), GPA4 GPS_FIX (in), GPA5 MDM_SPARE_IN (in), GPA7 status LED (out), GPB0 SHUTTER_TRIG (out), GPB1 FOCUS_TRIG (out); GPA6 + GPB2-7 on the spare header.")
io.note("IMU on the ESP32's second I2C controller (GPIO33 SDA / GPIO32 SCL, 2.2k pull-ups, 100 kHz) so a fault on the long cable cannot hang the on-board bus. Shutter/focus moved to the expander to free these pins.")
io.note("Newer MCP23017 silicon makes GPA7 and GPB7 output-only: only outputs are assigned there.")
io.note("I2C bus (GPIO21 SDA / GPIO22 SCL, 4.7k pull-ups here): MCP23017 0x20, OLED 0x3C (devkit), INA260 0x40, DS3231 0x68. No clashes.")


# ========================================================================= BOM
# Each placed part gets: Manufacturer, MPN, MPN status, Source, and blank
# distributor PNs (Mouser / DigiKey / LCSC match on Manufacturer + MPN).
#   MPN status: "web-verified" = seen on a distributor/maker listing 2026-12-05,
#               "catalog" = standard catalogue number, "unverified" = check first,
#               "generic" = kit part, any maker.
KIT_R = "Amazon kit: 1/4 W 1% metal-film resistor assortment (E12)"
KIT_C = "Amazon kit: ceramic disc / MLCC capacitor assortment"
KIT_CP = "Amazon kit: radial electrolytic capacitor assortment"
KIT_LED = "Amazon kit: 3 mm LED assortment"
KIT_HDR = "Amazon kit: 2.54 mm male header + female socket strips"
KIT_D = "Amazon kit: diode assortment (1N4148/1N5817/1N47xx)"
KIT_Q = "Amazon kit: TO-92 transistor assortment (2N3904/2N7000)"
KIT_OPTO = "Amazon: PC817 DIP-4 pack"
DIST = "DigiKey"

PARTS = {   # value -> (Manufacturer, MPN, status, Source)
    "2N7000": ("onsemi", "2N7000", "catalog", KIT_Q),
    "2N3904": ("onsemi", "2N3904BU", "catalog", KIT_Q),
    "IRF4905": ("Infineon", "IRF4905PBF", "catalog", DIST),
    "1N4740A 10V": ("onsemi", "1N4740A", "catalog", KIT_D),
    "1N5817": ("onsemi", "1N5817", "catalog", KIT_D),
    "1.5KE18A": ("Littelfuse", "1.5KE18A", "catalog", DIST),
    "PC817": ("Sharp", "PC817X1NSZ9F", "unverified", KIT_OPTO),
    "LM393N": ("Texas Instruments", "LM393P", "catalog", DIST),
    "TL431 (2.495 V)": ("Texas Instruments", "TL431CLPG", "unverified", DIST),
    "MCP23017-E/SP (0x20)": ("Microchip", "MCP23017-E/SP", "catalog", DIST),
    "TSR 2-2450 (5V 2A)": ("Traco Power", "TSR 2-2450", "catalog", DIST),
    "TSR 1-2433 (3.3V 1A)": ("Traco Power", "TSR 1-2433", "catalog", DIST),
    "MF-RHT200 (2 A hold)": ("Bourns", "MF-RHT200", "catalog", DIST),
    "5A ATO blade": ("Littelfuse", "178.6165.0002", "unverified", DIST),
    "12V BATT": ("Phoenix Contact", "1715721", "catalog", DIST),
    "TO INA260 Vin+/Vin- TERMINAL": ("Phoenix Contact", "1715721", "catalog", DIST),
    "12V IN 5.5x2.1 (centre +)": ("Same Sky (CUI)", "PJ-063AH", "catalog", DIST),
    "SCOPE 12V OUT 5.5x2.1": ("Same Sky (CUI)", "PJ-063AH", "catalog", DIST),
    "TO SCOPE (HBX)": ("Amphenol", "54602-908LF", "unverified", DIST),
    "TO #497 HANDBOX": ("Amphenol", "54602-908LF", "unverified", DIST),
    "CAMERA 3.5mm TRS": ("Same Sky (CUI)", "SJ1-3523N", "unverified", DIST),
    "ADAFRUIT INA260 (0x40)": ("Adafruit", "4226", "catalog", "Adafruit / DigiKey (breakout board)"),
    "ADAFRUIT ULTIMATE GPS": ("Adafruit", "746", "catalog", "Adafruit / DigiKey (breakout board)"),
    "ADAFRUIT DS3231 RTC (0x68)": ("Adafruit", "3013", "catalog", "Adafruit / DigiKey (breakout board)"),
}
HEADER_VALUES = ("DEVKIT LEFT", "DEVKIT RIGHT", "HBX SNIFF", "IOX SPARE", "IMU",
                 "I2C EXPANSION", "MODEM HEADER")


def bom_fields(part):
    v = part.value
    if part.lib_id == "Device:R":
        return ("generic", "1/4 W 1% metal film " + v, "generic", KIT_R)
    if part.lib_id == "Device:C":
        return ("generic", "ceramic " + v + " 50 V, 5.08 mm", "generic", KIT_C)
    if part.lib_id == "Device:C_Polarized":
        return ("generic", "radial electrolytic " + v, "generic", KIT_CP)
    if part.lib_id == "Device:LED":
        return ("generic", "3 mm LED", "generic", KIT_LED)
    if v.startswith("ADAFRUIT"):
        return PARTS[v]
    if any(v.startswith(x) for x in HEADER_VALUES):
        fp = part.footprint.split(":")[1]
        return ("generic", fp, "generic", KIT_HDR)
    return PARTS.get(v)


def assign_bom():
    missing = []
    for s in SHEETS:
        for part in s.parts:
            if part.ref.startswith("#"):
                continue
            r = bom_fields(part)
            if r is None:
                missing.append("%s %s" % (part.ref, part.value))
                r = ("", "", "unverified", DIST)
            part.fields = {"Manufacturer": r[0], "MPN": r[1], "MPN status": r[2],
                           "Source": r[3], "Mouser PN": "", "DigiKey PN": "", "LCSC PN": ""}
    for mm in missing:
        print("WARN no MPN:", mm)


# ====================================================================== output
def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
    assign_bom()
    net_sheets, net_pins = {}, {}
    for s in SHEETS:
        for part in s.parts:
            for net, pin in part.resolved.values():
                if isinstance(net, str) and not net.startswith("__"):
                    net_sheets.setdefault(net, set()).add(s.name)
                    net_pins.setdefault(net, []).append("%s.%s" % (part.ref, pin["number"]))
    global_nets = {n for n, ss in net_sheets.items() if len(ss) > 1}
    for n, pins in sorted(net_pins.items()):
        if len(pins) < 2:
            print("WARN single-pin net %s: %s" % (n, pins))
    for s in SHEETS:
        for part in s.parts:
            for pin in part.unset:
                print("WARN unassigned pin (no-connect placed): %s.%s %s" % (
                    part.ref, pin["number"], pin["name"]))
    root_uuid = uid("root")
    root = Sheet("etx90ec-controller", "ETX-90EC controller - root", 0)
    for i, s in enumerate(SHEETS):
        with open(os.path.join(OUT, s.name + ".kicad_sch"), "w", encoding="utf-8", newline="\n") as f:
            f.write(render_sheet(s, global_nets, root_uuid, i + 2))
    root.note("ETX-90EC unattended imaging controller, v0 DRAFT, UNVERIFIED. All through-hole, hand assembly.")
    root.note("Generated by tools/gen_schematic.py. Sheets connect through global labels (same name = same net).")
    with open(os.path.join(OUT, PROJECT + ".kicad_sch"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_sheet(root, global_nets, root_uuid, 1, is_root=True, sheets=SHEETS))
    lib = custom_lib_text()
    with open(os.path.join(OUT, "etx90ec.kicad_sym"), "w", encoding="utf-8", newline="\n") as f:
        f.write(lib)
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write('(sym_lib_table\n\t(version 7)\n\t(lib (name "etx90ec")(type "KiCad")'
                '(uri "${KIPRJMOD}/etx90ec.kicad_sym")(options "")(descr "Project symbols"))\n)\n')
    pro = os.path.join(OUT, PROJECT + ".kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"meta": {"filename": PROJECT + ".kicad_pro", "version": 3},
                       "sheets": [[uid("root"), "Root"]] + [[s.uuid, s.name] for s in SHEETS]},
                      f, indent=2)
    with open(os.path.join(ROOT, "docs", "nets.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Net list (generated)\n\nGenerated by `tools/gen_schematic.py`. Global nets cross sheets.\n\n")
        f.write("| Net | Scope | Pins |\n|---|---|---|\n")
        for n in sorted(net_pins):
            f.write("| `%s` | %s | %s |\n" % (n, "global" if n in global_nets else "local",
                                            ", ".join(net_pins[n])))
    print("sheets:", len(SHEETS), "placements:", sum(len(s.parts) for s in SHEETS),
          "nets:", len(net_pins), "global:", len(global_nets))


if __name__ == "__main__":
    main()
