"""Generate, place and route the PCB (run with KiCad's bundled Python: it has pcbnew).

    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" tools\\gen_pcb.py [--no-route]

Steps:
  1. export the netlist from the schematic (kicad-cli)
  2. build the board: outline, M3 holes, footprints, nets, silkscreen labels
  3. place parts: fixed positions for connectors/sockets, a row packer for the rest
  4. export Specctra DSN, autoroute with Freerouting, import the session
  5. GND pours on both layers + stitching vias, fill, save

The layout is a starting point that passes DRC, not a hand-tuned board.
"""
import json
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sexpr  # noqa: E402

ROOT = os.path.dirname(HERE)
KDIR = os.path.join(ROOT, "kicad")
PROJ = "etx90ec-controller"
SCH = os.path.join(KDIR, PROJ + ".kicad_sch")
PCB = os.path.join(KDIR, PROJ + ".kicad_pcb")
PRO = os.path.join(KDIR, PROJ + ".kicad_pro")
KICAD_BIN = os.environ.get("KICAD_BIN", r"C:\Program Files\KiCad\10.0\bin")
CLI = os.path.join(KICAD_BIN, "kicad-cli.exe")
FPDIR = os.path.join(os.path.dirname(KICAD_BIN), "share", "kicad", "footprints")
FREEROUTING = os.environ.get("FREEROUTING_JAR",
                             r"C:\Users\mikem\claude\Tools\freerouting\freerouting-2.4.1.jar")
JAVA = os.environ.get("FREEROUTING_JAVA",
                      r"C:\Users\mikem\claude\Tools\freerouting\jdk-25.0.4.1+1-jre\bin\java.exe")

REV = "A"
DATE = "2026-12-05"
W, H = 165.0, 85.0           # board size, mm (IP65 ABS box 200 x 120 x 75 mm, ~0.5 in clearance)
OX, OY = 100.0, 50.0         # where the board sits on the KiCad page
HOLE_IN = 10.0               # 1/4-20 hole centres, mm in from each edge (washer stays on the board)
HOLE_DRILL = 6.6             # 1/4-20 clearance, NPTH
HOLE_KEEP = 10.0             # no copper, parts or silk within this radius (1/4 in SAE washer 18.8 mm OD, 7/16 nut)
GAP = 0.8                    # courtyard-to-courtyard gap used by the packer

# ---------------------------------------------------------------- net classes
# Current: the fuse is 5 A, but the real load is the scope (<= 2 A PTC hold) plus
# the board (< 1 A). 2.0 mm on 1 oz outer copper carries ~4.5 A at a 10 C rise.
NETCLASSES = [
    # name, track, clearance, via dia, via drill, nets
    ("Power", 2.0, 0.3, 1.2, 0.6, ["/power/VIN_RAW", "/power/VIN_FUSED", "/power/VBAT_PROT",
                                   "/power/VBAT_MEAS", "/power/VBAT_SW"]),
    ("Scope", 1.5, 0.3, 1.2, 0.6, ["/power/SCOPE_SW", "/power/SCOPE_PWR", "/hbx/HBX_P1_12V"]),
    ("Supply5", 1.5, 0.3, 1.2, 0.6, ["+5V", "DEVKIT_VIN"]),   # 2 A Traco out: devkit, modem bursts
    ("Rail", 0.6, 0.2, 0.8, 0.4, ["GND", "+3V3"]),
]
DEFAULT_TRACK, DEFAULT_CLEAR = 0.3, 0.2   # TO-92 inline pads are 0.22 mm apart

# ---------------------------------------------------------------- modules
# Breakouts that plug into sockets stand ~8.5 mm above the board. Only low parts
# (axial resistors, DO-41 diodes, DIPs, disc capacitors) may sit underneath.
# rect = (x0, y0, x1, y1) in board mm; sizes are the vendors' nominal outlines.
MODULES = {
    "DEVKIT": (84.4, 3.0, 115.6, 61.0),     # ideaspark ESP32 + OLED, ~31 x 58, USB toward the bottom edge
    "GPS": (128.5, 20.5, 164.0, 46.0),      # Adafruit Ultimate GPS #746, 35.5 x 25.5, antenna end to the right
    "INA260": (20.5, 0.6, 43.4, 23.5),      # Adafruit INA260 #4226, 22.9 x 22.9
    "RTC": (60.0, 1.0, 82.9, 18.8),         # Adafruit DS3231 #3013, 22.9 x 17.8
}
LOW_PREFIX = ("R",)
LOW_FP = ("DIP-", "D_DO-41", "C_Disc", "PinHeader")


def mm(v):
    return pcbnew.FromMM(v)


def V(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ============================================================== netlist
def read_netlist():
    tmp = os.path.join(tempfile.gettempdir(), PROJ + "_pcb.net")
    r = subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", tmp, SCH],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    t = sexpr.parse(open(tmp, encoding="utf-8").read())[0]
    comps = {}
    for c in sexpr.findall(sexpr.find(t, "components"), "comp"):
        ref = sexpr.find(c, "ref")[1]
        fp = sexpr.find(c, "footprint")
        sp = sexpr.find(c, "sheetpath")
        ts = sexpr.find(c, "tstamps")
        comps[ref] = {"value": sexpr.find(c, "value")[1], "fp": fp[1] if fp else "",
                      "path": sexpr.find(sp, "tstamps")[1] + ts[1],
                      "dnp": any(str(p[1]) == "dnp" for p in sexpr.findall(c, "property")),
                      "desc": (sexpr.find(c, "description") or ["", ""])[1],
                      "datasheet": (sexpr.find(c, "datasheet") or ["", ""])[1],
                      "fields": [(sexpr.find(f, "name")[1], f[2] if len(f) > 2 else "")
                                 for f in sexpr.findall(sexpr.find(c, "fields") or [], "field")]}
    nets = {}
    for n in sexpr.findall(sexpr.find(t, "nets"), "net"):
        name = sexpr.find(n, "name")[1]
        nets[name] = [(sexpr.find(x, "ref")[1], sexpr.find(x, "pin")[1]) for x in sexpr.findall(n, "node")]
    return comps, nets


# ============================================================== placement
# Fixed parts: ref -> (anchor, x, y, rot). anchor "o" = footprint origin (pin 1);
# "tl"/"bl"/"tr"/"br" = that corner of the rotated courtyard.
FIXED = {
    # cabled connectors, all on the bottom long edge, openings facing +y (out),
    # between the two bottom 1/4-20 hole keepouts (x 20..145)
    "J101": ("bl", 20.5, H - 0.3, 180),    # 12V BATT screw terminal (wire entry out)
    "J102": ("bl", 32.5, H - 0.3, 0),      # 12V IN barrel
    "J105": ("bl", 45.3, H - 0.3, 0),      # SCOPE 12V OUT barrel
    "J601": ("bl", 58.0, H - 0.3, 0),      # CAMERA 3.5 mm TRS
    "J704": ("bl", 71.3, H - 0.3, 90),     # IMU socket (right-angle)
    "J302": ("bl", 110.3, H - 0.3, 0),     # TO #497 HANDBOX (RJ-45)
    "J301": ("bl", 128.2, H - 0.3, 0),     # TO SCOPE (HBX)
    # sockets (origin = pin 1)
    "J201": ("o", 86.03, 14.0, 0),         # devkit left row, EN at the top, USB toward the connector edge
    "J202": ("o", 113.97, 14.0, 0),        # 27.94 mm to the right
    "J401": ("o", 130.5, 22.0, 0),         # GPS: row along y, module to the right, antenna end at the right
    "J104": ("o", 22.0, 22.1, 90),         # INA260: row along x, module above it
    "J402": ("o", 63.0, 17.3, 90),         # RTC: row along x, module above it
    # headers
    "J501": ("o", 2.5, 23.0, 0),           # MODEM 1x10 down the left edge, under the top-left hole
    "J701": ("o", 118.5, 18.0, 90),        # IOX spare 1x08, under the title block
    "J702": ("o", 141.5, 18.0, 90),        # IOX spare power 1x02
    "J703": ("o", 118.5, 23.5, 0),         # I2C 1x04 (Qwiic order), down beside the GPS socket
    "J303": ("tr", W - 7.0, 49.0, 0),      # HBX SNIFF 2x5 by the RJ-45s (room for pin names)
}

# Packed groups: (name, mode, [rects], refs) -- mode "rows" fills left to right, "cols" top to bottom
GROUPS = [
    ("protect", "rows", [(9.5, 20.5, 57.0, 66.5), (0.6, 48.0, 57.0, 66.5)],
     ["F101", "Q101", "D102", "C101", "J103", "D101", "Q103", "U102", "U101", "Q102",
      "C102", "C103", "C104", "C105"]),
    ("rails", "rows", [(44.0, 0.6, 60.0, 24.5), (9.5, 20.5, 57.0, 66.5), (0.6, 48.0, 57.0, 66.5)],
     ["U103", "U104", "C106", "C107", "C108", "C109", "D103"]),
    ("lvd_r", "rows", [(21.0, 1.0, 43.0, 20.0), (60.5, 1.5, 82.5, 15.5), (9.5, 20.5, 57.0, 66.5),
                       (0.6, 48.0, 57.0, 66.5)],
     ["R101", "R102", "R103", "R104", "R105", "R106", "R107", "R108", "R109", "R110", "R111", "R112"]),
    ("scope", "rows", [(9.5, 20.5, 57.0, 70.0), (0.6, 48.0, 57.0, 70.0), (57.0, 20.0, 84.0, 70.0)],
     ["Q104", "Q105", "F102", "C110"]),
    ("modem", "rows", [(57.0, 20.0, 84.0, 70.0)],
     ["Q501", "Q502", "R501", "R502", "R503", "C502", "C501"]),
    ("shutter", "rows", [(83.0, 62.0, 110.0, H - 0.3), (57.0, 20.0, 84.0, 70.0)],
     ["U601", "U602", "R601", "R604", "R602", "R605", "R603", "R606", "D601", "D602"]),
    ("io", "cols", [(88.5, 15.0, 111.5, 60.5), (57.0, 20.0, 84.0, 70.0)],
     ["U701", "R701", "R704", "R705", "R706", "R702", "R703", "R707", "R401", "R708", "R709", "C701", "D701"]),
    ("gps", "rows", [(117.0, 22.0, 128.0, 65.5)], ["C401"]),
    ("hbx", "cols", [(117.0, 22.0, 164.0, 65.5)],
     ["Q301", "R301", "R302", "R303", "Q302", "R304", "R305", "R306", "Q303", "R307", "R308", "R309",
      "Q304", "R310", "R311", "R312", "Q305", "R313", "R314", "R315", "Q306", "R316", "R317", "R318"]),
]
ROT = {"U601": 90, "U602": 90}
SILK = [  # (text, x, y, size, rot)
    ("BATT 12V", 26.1, 71.0, 1.2, 0),
    ("12V IN", 38.5, 68.5, 1.2, 0),
    ("SCOPE 12V", 51.3, 68.5, 1.2, 0),
    ("CAMERA", 64.3, 69.0, 1.2, 0),
    ("IMU", 76.9, 71.5, 1.2, 0),
    ("HANDBOX", 118.5, 65.8, 1.2, 0),
    ("HBX TO SCOPE", 136.4, 65.8, 1.2, 0),
    ("MODEM", 5.0, 48.5, 1.2, 0),
    ("GPS (antenna end ->)", 146.0, 47.2, 1.0, 0),
    ("RTC", 71.0, 19.8, 1.0, 0),
    ("INA260", 32.0, 25.0, 1.0, 0),
    ("ESP32 DEVKIT - OLED UP, USB DOWN", 100.0, 11.5, 1.0, 0),
    ("SNIFF", W - 9.5, 47.5, 1.0, 0),
    ("4x 1/4-20", 10.0, 63.6, 1.0, 0),
]


def load_fp(fpid):
    lib, name = fpid.split(":")
    m = pcbnew.FootprintLoad(os.path.join(FPDIR, lib + ".pretty"), name)
    if m is None:
        sys.exit("footprint not found: " + fpid)
    return m


def cbox(fp):
    """Courtyard bbox (board coords, mm) of a placed footprint."""
    cy = fp.GetCourtyard(pcbnew.F_CrtYd)
    if cy.OutlineCount() == 0:
        fp.BuildCourtyardCaches()
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
    bb = cy.BBox() if cy.OutlineCount() else fp.GetBoundingBox(False)
    return (pcbnew.ToMM(bb.GetLeft()) - OX, pcbnew.ToMM(bb.GetTop()) - OY,
            pcbnew.ToMM(bb.GetRight()) - OX, pcbnew.ToMM(bb.GetBottom()) - OY)


def put(fp, x, y, rot, anchor="o"):
    fp.SetOrientationDegrees(rot)
    fp.SetPosition(V(0, 0))
    if anchor != "o":
        x0, y0, x1, y1 = cbox(fp)
        cx = x0 if "l" in anchor else x1
        cy = y0 if "t" in anchor else y1
        x, y = x - cx, y - cy
    fp.SetPosition(V(x, y))


def overlap(a, b, gap=0.0):
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def holes():
    return [(HOLE_IN, HOLE_IN), (W - HOLE_IN, HOLE_IN), (HOLE_IN, H - HOLE_IN), (W - HOLE_IN, H - HOLE_IN)]


def hole_box(c):
    return (c[0] - HOLE_KEEP, c[1] - HOLE_KEEP, c[0] + HOLE_KEEP, c[1] + HOLE_KEEP)


def hits_hole(r, margin=0.0):
    """True if rect r comes within the washer keepout circle of any hole."""
    for cx, cy in holes():
        dx = max(r[0] - cx, 0, cx - r[2])
        dy = max(r[1] - cy, 0, cy - r[3])
        if math.hypot(dx, dy) < HOLE_KEEP + margin:
            return True
    return False


PARK = [W + 5.0, 0.0]


def is_low(ref, fp):
    name = str(fp.GetFPID().GetLibItemName())
    return ref.startswith(LOW_PREFIX) or any(k in name for k in LOW_FP) or ref.startswith("H")


def module_inner(m):
    return (m[0] + 0.3, m[1] + 0.3, m[2] - 0.3, m[3] - 0.3)


def pack(fps, groups, taken, errs, step=0.5):
    """First fit: scan each group's rectangles (row-major, or column-major for
    mode 'cols') and drop each part at the first spot that is free."""
    for name, mode, rects, refs in groups:
        for ref in refs:
            fp = fps[ref]
            rot = ROT.get(ref, 0)
            put(fp, 0, 0, rot)
            b = cbox(fp)
            w, h = b[2] - b[0], b[3] - b[1]
            low = is_low(ref, fp)
            spot = None
            for (gx0, gy0, gx1, gy1) in rects:
                nx = int((gx1 - gx0 - w) / step) + 1
                ny = int((gy1 - gy0 - h) / step) + 1
                if nx <= 0 or ny <= 0:
                    continue
                order = ((i, j) for j in range(ny) for i in range(nx)) if mode == "rows" else                         ((i, j) for i in range(nx) for j in range(ny))
                for i, j in order:
                    x, y = gx0 + i * step, gy0 + j * step
                    cand = (x, y, x + w, y + h)
                    if any(overlap(cand, t, GAP) for t in taken) or hits_hole(cand, 0.3):
                        continue
                    if not low and any(overlap(cand, module_inner(m)) for m in MODULES.values()):
                        continue
                    spot = (x, y)
                    break
                if spot:
                    break
            if spot is None:
                errs.append("group %s: no room for %s" % (name, ref))
                put(fp, PARK[0], PARK[1], rot, "tl")
                PARK[1] += h + 1
                continue
            put(fp, spot[0], spot[1], rot, "tl")
            taken.append(cbox(fp))


def check(fps):
    errs = []
    items = [(r, cbox(f)) for r, f in fps.items()]
    for i, (ra, a) in enumerate(items):
        if a[0] < 0.2 or a[1] < 0.2 or a[2] > W - 0.2 or a[3] > H - 0.2:
            errs.append("%s courtyard leaves the board %s" % (ra, tuple(round(v, 2) for v in a)))
        if not ra.startswith("H") and hits_hole(a):
            errs.append("%s hits a 1/4-20 hole keepout" % ra)
        for rb, b in items[i + 1:]:
            if overlap(a, b):
                errs.append("%s overlaps %s" % (ra, rb))
        low = is_low(ra, fps[ra])
        for mname, m in MODULES.items():
            sock = {"DEVKIT": ("J201", "J202"), "GPS": ("J401",), "INA260": ("J104",), "RTC": ("J402",)}[mname]
            if ra in sock or low:
                continue
            inner = module_inner(m)
            if overlap(a, inner):
                errs.append("%s (not low) sits under the %s module" % (ra, mname))
    return errs


# ============================================================== project file
def write_project():
    d = json.load(open(PRO, encoding="utf-8")) if os.path.exists(PRO) else {}
    classes = [{"name": "Default", "clearance": DEFAULT_CLEAR, "track_width": DEFAULT_TRACK,
                "via_diameter": 0.8, "via_drill": 0.4, "microvia_diameter": 0.3, "microvia_drill": 0.1,
                "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
                "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647}]
    pats = []
    for i, (name, tw, cl, vd, vdr, nets) in enumerate(NETCLASSES):
        c = dict(classes[0])
        c.update({"name": name, "track_width": tw, "clearance": cl, "via_diameter": vd,
                  "via_drill": vdr, "priority": i})
        classes.append(c)
        pats += [{"netclass": name, "pattern": n} for n in nets]
    d["net_settings"] = {"classes": classes, "meta": {"version": 4}, "net_colors": None,
                         "netclass_assignments": None, "netclass_patterns": pats}
    # JLCPCB 2-layer capabilities (with a little margin)
    d.setdefault("board", {}).setdefault("design_settings", {})["rules"] = {
        "min_clearance": 0.15, "min_track_width": 0.15, "min_connection": 0.15,
        "min_via_diameter": 0.6, "min_via_annular_width": 0.13, "min_through_hole_diameter": 0.3,
        "min_hole_to_hole": 0.5, "min_hole_clearance": 0.25, "min_copper_edge_clearance": 0.3,
        "min_silk_clearance": 0.0, "min_text_height": 0.8, "min_text_thickness": 0.08,
        "solder_mask_to_copper_clearance": 0.0, "min_microvia_diameter": 0.2,
        "min_microvia_drill": 0.1, "max_error": 0.005, "min_resolved_spokes": 1,
        "allow_blind_buried_vias": False, "allow_microvias": False, "use_height_for_length_calcs": True,
    }
    d.setdefault("meta", {"filename": PROJ + ".kicad_pro", "version": 3})
    with open(PRO, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, indent=2)


def apply_netclasses(board):
    ns = board.GetDesignSettings().m_NetSettings
    d = ns.GetDefaultNetclass()
    d.SetTrackWidth(mm(DEFAULT_TRACK))
    d.SetClearance(mm(DEFAULT_CLEAR))
    for i, (name, tw, cl, vd, vdr, nets) in enumerate(NETCLASSES):
        nc = pcbnew.NETCLASS(name)
        nc.SetTrackWidth(mm(tw))
        nc.SetClearance(mm(cl))
        nc.SetViaDiameter(mm(vd))
        nc.SetViaDrill(mm(vdr))
        nc.SetPriority(i)
        ns.SetNetclass(name, nc)
        for n in nets:
            ns.SetNetclassPatternAssignment(n, name)
    ns.RecomputeEffectiveNetclasses()
    board.SynchronizeNetsAndNetClasses(False)


# ============================================================== build
def build():
    comps, nets = read_netlist()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(1.6))
    tb = board.GetTitleBlock()
    tb.SetTitle("ETX-90EC controller")
    tb.SetRevision(REV)
    tb.SetDate(DATE)

    # outline
    rect = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECT)
    rect.SetStart(V(0, 0))
    rect.SetEnd(V(W, H))
    rect.SetLayer(pcbnew.Edge_Cuts)
    rect.SetWidth(mm(0.1))
    board.Add(rect)

    # nets
    netinfo = {}
    for name in sorted(nets):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        netinfo[name] = ni
    pin_net = {}
    for name, nodes in nets.items():
        for ref, pin in nodes:
            pin_net[(ref, pin)] = name

    fps = {}
    for ref, c in sorted(comps.items()):
        if not c["fp"]:
            sys.exit("%s has no footprint" % ref)
        fp = load_fp(c["fp"])
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        fp.SetFPIDAsString(c["fp"]) if hasattr(fp, "SetFPIDAsString") else None
        if c["dnp"]:
            fp.SetDNP(True)
        fp.SetExcludedFromBOM(False)
        for fname, fval in (("Description", c["desc"]), ("Datasheet", c["datasheet"])):
            f = fp.GetField(fname)
            if f is not None:
                f.SetText(fval)
        for fname, fval in c["fields"]:
            if fname in ("Footprint", "Datasheet", "Description"):
                continue
            fp.SetField(fname, fval)
            f = fp.GetField(fname)
            if f:
                f.SetVisible(False)
                f.SetLayer(pcbnew.F_Fab)
        # panel-cutout outlines some connector footprints carry would break the board outline
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() == pcbnew.Edge_Cuts:
                fp.Remove(g)
        board.Add(fp)
        for pad in fp.Pads():
            n = pin_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(netinfo[n])
        fps[ref] = fp

    # mounting holes (board-only, not in the BOM)
    for i, (x, y) in enumerate(holes(), 1):
        h = load_fp("MountingHole:MountingHole_6.5mm")
        for pad in h.Pads():               # 1/4-20 clearance
            pad.SetDrillSize(pcbnew.VECTOR2I(mm(HOLE_DRILL), mm(HOLE_DRILL)))
            pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(mm(HOLE_DRILL), mm(HOLE_DRILL)))
        h.SetReference("H%d" % i)
        h.SetValue("1/4-20")
        h.SetPosition(V(x, y))
        h.SetBoardOnly(True)
        h.SetExcludedFromBOM(True)
        h.SetExcludedFromPosFiles(True)
        h.Reference().SetVisible(False)
        board.Add(h)
        fps["H%d" % i] = h

    # placement
    taken = []
    add_keepouts(board)
    for ref, (anchor, x, y, rot) in FIXED.items():
        put(fps[ref], x, y, rot, anchor)
        taken.append(cbox(fps[ref]))
    placed = set(FIXED) | {"H1", "H2", "H3", "H4"}
    for g in GROUPS:
        placed |= set(g[3])
    missing = sorted(set(fps) - placed)
    if missing:
        sys.exit("not placed: " + ", ".join(missing))
    perrs = []
    pack(fps, GROUPS, taken, perrs)
    errs = perrs + check(fps)

    silkscreen(board, fps)
    # module outlines on the fab and silk layers, so nothing tall goes under them
    for name, (x0, y0, x1, y1) in MODULES.items():
        for layer in (pcbnew.F_Fab,):
            s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECT)
            s.SetStart(V(x0, y0))
            s.SetEnd(V(x1, y1))
            s.SetLayer(layer)
            s.SetWidth(mm(0.1))
            board.Add(s)
    return board, fps, errs


def _bb(item):
    b = item.GetBoundingBox()
    return (pcbnew.ToMM(b.GetLeft()) - OX, pcbnew.ToMM(b.GetTop()) - OY,
            pcbnew.ToMM(b.GetRight()) - OX, pcbnew.ToMM(b.GetBottom()) - OY)


SILK_TAKEN = []


def nudge_free(t, fps, x, y):
    """Move a free silkscreen text to the nearest spot (0.5 mm steps, up to 8 mm)
    where it covers no pad, no reference and no other label."""
    pads = [_bb(p) for fp in fps.values() for p in fp.Pads()]
    refs = [_bb(fp.Reference()) for fp in fps.values() if fp.Reference().IsVisible()] + SILK_TAKEN
    for rad in [i * 0.5 for i in range(17)]:
        for dx, dy in ((0, 0), (0, -rad), (0, rad), (-rad, 0), (rad, 0),
                       (-rad, -rad), (rad, -rad), (-rad, rad), (rad, rad)):
            t.SetPosition(V(x + dx, y + dy))
            tb = _bb(t)
            if tb[0] < 0.3 or tb[1] < 0.3 or tb[2] > W - 0.3 or tb[3] > H - 0.3:
                continue
            if not any(overlap(tb, q, 0.2) for q in pads + refs) and not hits_hole(tb, 0.2):
                SILK_TAKEN.append(tb)
                return
    t.SetPosition(V(x, y))
    SILK_TAKEN.append(_bb(t))


PIN_NAMES = {
    "GND": "GND", "+3V3": "3V3", "+5V": "5V", "I2C_SDA": "SDA", "I2C_SCL": "SCL",
    "IMU_SDA": "SDA", "IMU_SCL": "SCL", "MDM_TXD": "TXD", "MDM_RXD": "RXD", "MDM_RTS": "RTS",
    "MDM_CTS": "CTS", "MDM_PWR_ON_N": "PWRON", "MDM_RESET_N": "RESET", "MDM_SPARE_RAW": "SPARE",
    "HBX_P1_12V": "12V", "HBX_P2_AUX_CLK": "AUXCK", "HBX_P3_AUX_DATA": "AUXDA",
    "HBX_P4_ALT_CLK": "ALTCK", "HBX_P5_ALT_DATA": "ALTDA", "HBX_P6_AZ_CLK": "AZCK",
    "HBX_P7_AZ_DATA": "AZDA", "GPS_TXD": "TX", "GPS_RXD": "RX", "GPS_PPS": "PPS", "GPS_FIX": "FIX",
    "GPS_EN": "EN", "RTC_SQW_N": "SQW", "INA_ALERT_N": "ALERT", "VBAT_MEAS": "VBUS",
    "VIN_RAW": "+12V", "VBAT_PROT": "VIN+", "IOX_GPA6": "GPA6",
}
# connectors that get pin names (devkit sockets are covered by the module: names are in pinmap.md)
LABEL_PINS = ("J104", "J303", "J401", "J402", "J501", "J701", "J702", "J703", "J704")
SHORT_VAL = {"Device:R": True}
PART_NO = [("2N7000", "2N7000"), ("2N3904", "2N3904"), ("IRF4905", "IRF4905"), ("TL431", "TL431"),
           ("LM393", "LM393"), ("PC817", "PC817"), ("MCP23017", "MCP23017"),
           ("TSR 2-2450", "TSR2-2450"), ("TSR 1-2433", "TSR1-2433")]
TITLE = [("Project", "ETX-90EC controller"), ("Designer", "Mike Montana"),
         ("Email", "mikemontana@gmail.com"), ("Rev", "v0.1 (A)"), ("Date", DATE)]
TITLE_BOX = (116.3, 1.0, 144.6, 15.5)    # top right, left of the top-right hole keepout


def _text(board, s, x, y, size=1.0, layer=None, ang=0, just=None):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetLayer(pcbnew.F_SilkS if layer is None else layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(0.15))
    t.SetTextAngleDegrees(ang)
    if just == "L":
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    elif just == "R":
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    t.SetPosition(V(x, y))
    return t


def _line(board, x0, y0, x1, y1, w=0.15, layer=None):
    s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(V(x0, y0))
    s.SetEnd(V(x1, y1))
    s.SetLayer(pcbnew.F_SilkS if layer is None else layer)
    s.SetWidth(mm(w))
    board.Add(s)


def _rect(board, x0, y0, x1, y1, w=0.15):
    for a in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        _line(board, *a, w=w)


def short_value(v):
    v = v.split()[0]
    for a, b in (("uF", "u"), ("nF", "n"), ("pF", "p"), ("R", "R")):
        if v.endswith(a):
            v = v[: -len(a)] + b
    return v


def silkscreen(board, fps):
    pads = [_bb(p) for fp in fps.values() for p in fp.Pads()]
    taken = SILK_TAKEN
    taken.append(TITLE_BOX)

    def free(tb, gap=0.15):
        if tb[0] < 0.3 or tb[1] < 0.3 or tb[2] > W - 0.3 or tb[3] > H - 0.3:
            return False
        return not any(overlap(tb, q, gap) for q in pads) and not any(overlap(tb, q, 0.1) for q in taken)                and not hits_hole(tb, 0.2)

    # 1. values inside passive bodies (R, C, CP), 1.0 mm text
    for ref, fp in fps.items():
        v = fp.Value()
        v.SetLayer(pcbnew.F_Fab)
        lib = str(fp.GetFPID().GetLibNickname())
        if ref[0] in "RC" and lib in ("Resistor_THT", "Capacitor_THT"):
            x0, y0, x1, y1 = cbox(fp)
            t = _text(board, short_value(fp.GetValue()), (x0 + x1) / 2, (y0 + y1) / 2,
                      ang=90 if (y1 - y0) > (x1 - x0) else 0)
            tb = _bb(t)
            if free(tb, 0.1):
                board.Add(t)
                taken.append(tb)

    # 1b. part numbers inside transistor / IC / regulator outlines
    for ref, fp in sorted(fps.items()):
        if ref[0] not in "QU":
            continue
        val = fp.GetValue()
        pn = next((v for k, v in PART_NO if k in val), None)
        if not pn:
            continue
        x0, y0, x1, y1 = cbox(fp)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ang = 90 if (y1 - y0) > 1.3 * (x1 - x0) else 0
        done = False
        for size in (1.0, 0.8):
            for dx, dy in ((0, 0), (0, -0.8), (0, 0.8), (0, -1.6), (0, 1.6), (-0.8, 0), (0.8, 0),
                           (0, -2.4), (0, 2.4)):
                if ang:
                    dx, dy = dy, dx
                t = _text(board, pn, cx + dx, cy + dy, size=size, ang=ang)
                if size < 1.0:
                    t.SetTextThickness(mm(0.12))
                tb = _bb(t)
                if tb[0] >= x0 - 0.3 and tb[2] <= x1 + 0.3 and tb[1] >= y0 - 0.3 and tb[3] <= y1 + 0.3                         and free(tb, 0.15):
                    board.Add(t)
                    taken.append(tb)
                    done = True
                    break
            if done:
                break
        if not done:
            print("no room for part number on", ref)

    # 2. pin names next to header / socket / terminal pins
    for ref in LABEL_PINS:
        fp = fps[ref]
        pl = list(fp.Pads())
        xs = {round(pcbnew.ToMM(p.GetPosition().x), 2) for p in pl}
        ys = {round(pcbnew.ToMM(p.GetPosition().y), 2) for p in pl}
        vertical = len(xs) <= len(ys)
        two_row = (len(xs) == 2 and vertical) or (len(ys) == 2 and not vertical)
        cx = (min(xs) + max(xs)) / 2
        cy = (min(ys) + max(ys)) / 2
        for p in pl:
            net = p.GetNetname().split("/")[-1]
            name = "NC" if (not net or net.startswith("unconnected")) else PIN_NAMES.get(net, net.replace("IOX_", "")[:7])
            px, py = pcbnew.ToMM(p.GetPosition().x) - OX, pcbnew.ToMM(p.GetPosition().y) - OY
            half = pcbnew.ToMM(max(p.GetSize().x, p.GetSize().y)) / 2
            if vertical:
                sides = [-1, 1] if not two_row else ([-1] if px + OX < cx else [1])
                cands = [(px + sd * (half + 0.4), py, 0, "R" if sd < 0 else "L") for sd in sides]
            else:
                sides = [-1, 1] if not two_row else ([-1] if py + OY < cy else [1])
                cands = [(px, py + sd * (half + 0.4), 90, "L" if sd < 0 else "R") for sd in sides]
            for x, y, ang, j in cands:
                t = _text(board, name, x, y, ang=ang, just=j)
                tb = _bb(t)
                if free(tb):
                    board.Add(t)
                    taken.append(tb)
                    break

    # terminal blocks: name each screw just outside the body, on the side away from the edge
    for ref, names in (("J101", {"1": "+12V", "2": "GND"}), ("J103", {"1": "TO VIN+", "2": "VIN-"})):
        fp = fps[ref]
        x0, y0, x1, y1 = cbox(fp)
        for p in fp.Pads():
            px = pcbnew.ToMM(p.GetPosition().x) - OX
            t = _text(board, names[p.GetNumber()], px, y0 - 0.9)
            board.Add(t)
            taken.append(_bb(t))

    # 3. references (1.0 mm), wherever they fit
    for ref, fp in sorted(fps.items()):
        r = fp.Reference()
        if ref.startswith("H"):
            continue
        r.SetTextSize(pcbnew.VECTOR2I(mm(1.0), mm(1.0)))
        r.SetTextThickness(mm(0.15))
        r.SetKeepUpright(True)
        x0, y0, x1, y1 = cbox(fp)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        tall = (y1 - y0) > 1.6 * (x1 - x0)
        best = None
        for ang in ((90, 0) if tall else (0, 90)):
            for px, py in ((cx, y0 - 0.8), (cx, y1 + 0.8), (x0 - 1.8, cy), (x1 + 1.8, cy), (cx, cy),
                           (cx, (y0 + cy) / 2), (cx, (y1 + cy) / 2)):
                r.SetTextAngleDegrees(ang)
                r.SetPosition(V(px, py))
                if free(_bb(r)):
                    best = (ang, px, py)
                    break
            if best:
                break
        if best is None:
            # nowhere clear on the silkscreen: keep it on the assembly drawing only
            r.SetTextAngleDegrees(90 if tall else 0)
            r.SetPosition(V(cx, cy))
            r.SetLayer(pcbnew.F_Fab)
            continue
        r.SetTextAngleDegrees(best[0])
        r.SetPosition(V(best[1], best[2]))
        taken.append(_bb(r))

    # 4. connector labels, + / GND marks on the power connectors
    for item in SILK:
        text, x, y, size, rot = item[:5]
        t = _text(board, text, x, y, size=max(size, 1.0), ang=rot)
        nudge_free(t, fps, x, y)
        board.Add(t)
    for ref in ("J102", "J105"):
        x0, y0, x1, y1 = cbox(fps[ref])
        t = _text(board, "+CTR  GND=SLV", (x0 + x1) / 2, y0 - 0.9)
        nudge_free(t, fps, (x0 + x1) / 2, y0 - 0.9)
        board.Add(t)

    # 5. devkit outline with its USB connector (module plugs in this way round)
    x0, y0, x1, y1 = MODULES["DEVKIT"]
    _rect(board, x0, y0, x1, y1)
    ux = (x0 + x1) / 2
    _rect(board, ux - 4.0, y1 - 5.5, ux + 4.0, y1 + 0.5)
    board.Add(_text(board, "USB", ux, y1 - 2.6, size=1.2))

    # 6. title block, top right
    bx0, by0, bx1, by1 = TITLE_BOX
    _rect(board, bx0, by0, bx1, by1, w=0.2)
    rh = (by1 - by0) / len(TITLE)
    split = bx0 + 7.6
    _line(board, split, by0, split, by1)
    for i, (k, v) in enumerate(TITLE):
        yy = by0 + rh * (i + 0.5)
        if i:
            _line(board, bx0, by0 + rh * i, bx1, by0 + rh * i)
        board.Add(_text(board, k, bx0 + 0.6, yy, size=1.0, just="L"))
        board.Add(_text(board, v, split + 0.6, yy, size=1.0, just="L"))


def place_refs(board, fps):
    """Put each reference where it hits no pad, no other reference and stays on
    the board: centre of the part first, then just outside each side."""
    pads = [_bb(p) for fp in fps.values() for p in fp.Pads()]
    taken = []
    for ref, fp in sorted(fps.items()):
        if ref.startswith("H"):
            continue
        r = fp.Reference()
        x0, y0, x1, y1 = cbox(fp)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        best = None
        for ang in ((90, 0) if (y1 - y0) > 1.6 * (x1 - x0) else (0, 90)):
            for px, py in ((cx, cy), (cx, y0 - 0.7), (cx, y1 + 0.7), (x0 - 1.5, cy), (x1 + 1.5, cy),
                           (cx, (y0 + cy) / 2), (cx, (y1 + cy) / 2)):
                r.SetTextAngleDegrees(ang)
                r.SetPosition(V(px, py))
                tb = _bb(r)
                if tb[0] < 0.3 or tb[1] < 0.3 or tb[2] > W - 0.3 or tb[3] > H - 0.3:
                    continue
                if any(overlap(tb, q, 0.15) for q in pads) or any(overlap(tb, q, 0.2) for q in taken):
                    continue
                best = (ang, px, py)
                break
            if best:
                break
        if best is None:
            best = (90 if (y1 - y0) > 1.6 * (x1 - x0) else 0, cx, cy)
        r.SetTextAngleDegrees(best[0])
        r.SetPosition(V(best[1], best[2]))
        taken.append(_bb(r))


def add_keepouts(board):
    """Washer keepout around each 1/4-20 hole: no tracks, vias, pads, pour or parts, both layers."""
    for cx, cy in holes():
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetLayerSet(pcbnew.LSET.AllCuMask())
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowFootprints(False)
        z.SetZoneName("washer keepout")
        ol = z.Outline()
        ol.NewOutline()
        n = 48
        for k in range(n):
            a = 2 * math.pi * k / n
            ol.Append(mm(OX + cx + HOLE_KEEP * math.cos(a) / math.cos(math.pi / n)),
                      mm(OY + cy + HOLE_KEEP * math.sin(a) / math.cos(math.pi / n)))
        board.Add(z)


def add_zones(board):
    gnd = board.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(gnd)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((0, 0), (W, 0), (W, H), (0, H)):
            ol.Append(mm(OX + x), mm(OY + y))
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.25))
        z.SetThermalReliefGap(mm(0.5))
        z.SetThermalReliefSpokeWidth(mm(0.5))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)


def stitch(board, step=4.0, edge=1.6):
    """GND stitching vias on a grid, wherever nothing else is close."""
    gnd = board.FindNet("GND")
    vr, cl = 0.4, 0.35
    pads = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            pads.append((pcbnew.ToMM(bb.GetLeft()) - OX, pcbnew.ToMM(bb.GetTop()) - OY,
                         pcbnew.ToMM(bb.GetRight()) - OX, pcbnew.ToMM(bb.GetBottom()) - OY))
    segs, vias = [], []
    for t in board.GetTracks():
        a, b = t.GetStart(), t.GetEnd()
        is_via = t.GetClass() == "PCB_VIA"
        w = t.GetWidth(pcbnew.F_Cu) if is_via else t.GetWidth()
        item = (pcbnew.ToMM(a.x) - OX, pcbnew.ToMM(a.y) - OY, pcbnew.ToMM(b.x) - OX,
                pcbnew.ToMM(b.y) - OY, pcbnew.ToMM(w) / 2)
        (vias if is_via else segs).append(item)

    def seg_d(px, py, x0, y0, x1, y1):
        dx, dy = x1 - x0, y1 - y0
        L = dx * dx + dy * dy
        u = 0 if L == 0 else max(0, min(1, ((px - x0) * dx + (py - y0) * dy) / L))
        return math.hypot(px - x0 - u * dx, py - y0 - u * dy)

    n = 0
    y = edge
    while y <= H - edge:
        x = edge
        while x <= W - edge:
            ok = all(math.hypot(x - hx, y - hy) > HOLE_KEEP + 1.0 for hx, hy in holes())
            m = vr + cl
            ok = ok and not any(p[0] - m < x < p[2] + m and p[1] - m < y < p[3] + m for p in pads)
            ok = ok and not any(seg_d(x, y, *sg[:4]) < sg[4] + m for sg in segs)
            ok = ok and not any(math.hypot(x - v[0], y - v[1]) < v[4] + vr + 0.5 for v in vias)
            if ok:
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(V(x, y))
                v.SetWidth(pcbnew.F_Cu, mm(2 * vr))
                v.SetWidth(pcbnew.B_Cu, mm(2 * vr))
                v.SetDrill(mm(0.4))
                v.SetNet(gnd)
                board.Add(v)
                vias.append((x, y, x, y, vr))
                n += 1
            x += step
        y += step
    print("stitching vias:", n)


def drc_json(path):
    out = os.path.join(tempfile.gettempdir(), PROJ + "_drc.json")
    subprocess.run([CLI, "pcb", "drc", "--severity-all", "--format", "json", "-o", out, path],
                   capture_output=True, text=True)
    return json.load(open(out, encoding="utf-8"))


def fix_starved(path, rounds=4):
    """Pads whose thermal spokes are cut off by tracks get a solid connection instead."""
    import re
    for _ in range(rounds):
        d = drc_json(path)
        bad = set()
        dead = set()
        for v in d.get("violations", []) + d.get("unconnected_items", []):
            if v.get("type") not in ("via_dangling", "unconnected_items"):
                continue
            for it in v.get("items", []):
                if it.get("description", "").startswith("Via [GND]"):
                    pos = it.get("pos", {})
                    dead.add((round(pos.get("x", 0), 3), round(pos.get("y", 0), 3)))
        for v in d.get("violations", []):
            if v.get("type") != "starved_thermal":
                continue
            for it in v.get("items", []):
                m = re.search(r"pad (\S+) \[GND\] of (\S+)", it.get("description", ""))
                if m:
                    bad.add((m.group(2), m.group(1)))
        if not bad and not dead:
            return
        board = pcbnew.LoadBoard(path)
        for t in list(board.GetTracks()):
            if t.GetClass() == "PCB_VIA":
                p = t.GetPosition()
                if (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3)) in dead:
                    board.Remove(t)
        if dead:
            print("removed %d isolated stitching vias" % len(dead))
        for ref, num in bad:
            fp = board.FindFootprintByReference(ref)
            for pad in fp.Pads():
                if pad.GetNumber() == num:
                    pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        board.Save(path)
        print("solid zone connection on:", ", ".join("%s.%s" % b for b in sorted(bad)))


def run_freerouting(board, passes=60):
    dsn = os.path.join(tempfile.gettempdir(), PROJ + ".dsn")
    ses = os.path.join(tempfile.gettempdir(), PROJ + ".ses")
    if os.path.exists(ses):
        os.remove(ses)
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        sys.exit("DSN export failed")
    cmd = [JAVA, "-jar", FREEROUTING, "-de", dsn, "-do", ses, "-mp", str(passes),
           "--gui.enabled=false", "--usage_and_diagnostic_data.disable_analytics=true"]
    print(" ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    log = (r.stdout or "") + (r.stderr or "")
    open(os.path.join(tempfile.gettempdir(), PROJ + "_freerouting.log"), "w", encoding="utf-8").write(log)
    if not os.path.exists(ses):
        print(log[-3000:])
        sys.exit("Freerouting produced no session file")
    print("importing session", flush=True)
    if not pcbnew.ImportSpecctraSES(board, ses):
        sys.exit("SES import failed")


def main():
    route = "--no-route" not in sys.argv
    write_project()
    board, fps, errs = build()
    if errs:
        print("PLACEMENT PROBLEMS:")
        for e in errs:
            print("  " + e)
    board.Save(PCB)
    write_project()                    # Save() rewrote the .kicad_pro with default net classes
    board = pcbnew.LoadBoard(PCB)      # picks up the net classes from the .kicad_pro
    apply_netclasses(board)            # in-process reload keeps the cached project: set them directly
    if route and not errs:
        run_freerouting(board)
        print("routed; stitching", flush=True)
        stitch(board)
    add_zones(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB)
    if route and not errs:
        fix_starved(PCB)
    print("saved", PCB, "(%d placement problems)" % len(errs))
    if errs:
        sys.exit(1)


if __name__ == "__main__":
    main()
