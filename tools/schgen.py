"""Tiny schematic generator: places library symbols on a grid and connects
every pin with a short wire stub + net label (local label if the net lives in
one sheet, global label if it crosses sheets). Unused pins get a no-connect
flag. Not pretty, but every connection is explicit and ERC-checkable."""
import copy
import math
import os
import uuid as _uuid

from sexpr import (Sym, dump, find, findall, get_symbol, pins_of, bbox, q, fmt)

GRID = 2.54
STUB = 2.54
PROJECT = "etx90ec-controller"
NS = _uuid.UUID("6f1c2a52-9e0b-4d7e-9d2e-1f0e5a7c0b90")


def uid(*parts):
    return str(_uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def snap(v, g=GRID):
    return round(v / g) * g


CUSTOM = {}   # lib_id -> symdef (project library etx90ec)


def box_symbol(name, left=(), right=(), top=(), bottom=(), ref="U",
               value=None, footprint="", datasheet="", description=""):
    """Rectangle symbol. Pin lists are (number, name, type)."""
    rows = max(len(left), len(right), 1)
    cols = max(len(top), len(bottom), 1)
    h = (rows + 1) * GRID
    w = max(cols + 1, 6) * GRID
    longest = max([len(p[1]) for p in list(left) + list(right)] + [1])
    w = max(w, snap((longest * 2 + 4) * 1.27 + GRID))
    w = snap(w / 2) * 2
    h = snap(h / 2) * 2
    x0, x1, y0, y1 = -w / 2, w / 2, -h / 2, h / 2
    L = GRID
    pins = []

    def pin(num, pname, typ, x, y, ang):
        pins.append([Sym("pin"), Sym(typ), Sym("line"),
                     [Sym("at"), x, y, ang], [Sym("length"), L],
                     [Sym("name"), pname, [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]]]],
                     [Sym("number"), num, [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]]]]])
    for i, (n, nm, t) in enumerate(left):
        pin(n, nm, t, x0 - L, y1 - GRID * (i + 1), 0)
    for i, (n, nm, t) in enumerate(right):
        pin(n, nm, t, x1 + L, y1 - GRID * (i + 1), 180)
    for i, (n, nm, t) in enumerate(top):
        pin(n, nm, t, x0 + GRID * (i + 1), y1 + L, 270)
    for i, (n, nm, t) in enumerate(bottom):
        pin(n, nm, t, x0 + GRID * (i + 1), y0 - L, 90)

    def prop(k, v, y, hide=False):
        e = [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]]]
        if hide:
            e.append([Sym("hide"), Sym("yes")])
        return [Sym("property"), k, v, [Sym("at"), 0, y, 0], e]
    lib_id = "etx90ec:" + name
    sym = [Sym("symbol"), lib_id,
           [Sym("pin_names"), [Sym("offset"), 1.016]],
           [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes")],
           [Sym("on_board"), Sym("yes")],
           prop("Reference", ref, y1 + 1.27 + (L if top else 0)),
           prop("Value", value or name, y0 - 1.27 - (L if bottom else 0)),
           prop("Footprint", footprint, 0, True),
           prop("Datasheet", datasheet, 0, True),
           prop("Description", description, 0, True),
           [Sym("symbol"), name + "_0_1",
            [Sym("rectangle"), [Sym("start"), x0, y1], [Sym("end"), x1, y0],
             [Sym("stroke"), [Sym("width"), 0.254], [Sym("type"), Sym("default")]],
             [Sym("fill"), [Sym("type"), Sym("background")]]]],
           [Sym("symbol"), name + "_1_1"] + pins]
    CUSTOM[lib_id] = sym
    return lib_id


def lookup(lib_id):
    if lib_id in CUSTOM:
        return copy.deepcopy(CUSTOM[lib_id])
    return get_symbol(lib_id)


class Part:
    def __init__(self, lib_id, ref, value, nets, footprint=None, unit=1,
                 dnp=False, note=None):
        self.lib_id, self.ref, self.value = lib_id, ref, value
        self.nets, self.footprint, self.unit = nets, footprint, unit
        self.dnp, self.note = dnp, note
        self.fields = {}   # BOM fields: Manufacturer, MPN, Mouser PN, ...
        self.sym = lookup(lib_id)
        self.pins = [p for p in pins_of(self.sym) if p["unit"] in (0, unit)]
        self.resolved = {}   # (x,y) -> net or None
        # resolve nets: key may be pin number or pin name
        for k in nets:
            hit = [p for p in self.pins if p["number"] == k] or \
                  [p for p in self.pins if p["name"] == k]
            if not hit:
                raise KeyError("%s (%s): no pin %r" % (ref, lib_id, k))
        for p in self.pins:
            if p["number"] in nets:
                net = nets[p["number"]]
            elif p["name"] in nets:
                net = nets[p["name"]]
            else:
                net = "__UNSET__"
            key = (p["x"], p["y"])
            prev = self.resolved.get(key)
            if prev is not None and prev[0] not in ("__UNSET__", None) and net == "__UNSET__":
                continue
            if p["type"] == "no_connect" and net == "__UNSET__":
                if key not in self.resolved:
                    self.resolved[key] = ("__SKIP__", p)
                continue
            self.resolved[key] = (net, p)
        self.unset = [p for (n, p) in self.resolved.values() if n == "__UNSET__"]

    def extents(self):
        x0, y0, x1, y1 = bbox(self.sym, self.unit)
        for p in self.pins:
            x0, x1 = min(x0, p["x"]), max(x1, p["x"])
            y0, y1 = min(y0, p["y"]), max(y1, p["y"])
        # label room per side
        room = {"L": 0, "R": 0, "U": 0, "D": 0}
        for (net, p) in self.resolved.values():
            if net in ("__SKIP__",):
                continue
            n = len(net) if isinstance(net, str) and net not in ("__UNSET__",) else 0
            d = side(p["angle"])
            room[d] = max(room[d], STUB + n * 1.3 + 4)
        return x0, y0, x1, y1, room


def side(angle):
    a = int(round(angle)) % 360
    return {0: "L", 180: "R", 90: "D", 270: "U"}[a]


class Sheet:
    def __init__(self, name, title, index):
        self.name, self.title, self.index = name, title, index
        self.parts = []
        self.notes = []
        self.counters = {}
        self.uuid = uid("sheet", name)

    def ref(self, prefix):
        n = self.counters.get(prefix, 0) + 1
        self.counters[prefix] = n
        return "%s%d%02d" % (prefix, self.index, n)

    def add(self, lib_id, ref, value, nets, **kw):
        if ref.endswith("?"):
            ref = self.ref(ref[:-1])
        p = Part(lib_id, ref, value, nets, **kw)
        self.parts.append(p)
        return p

    def note(self, text):
        self.notes.append(text)


def label_geom(px, py, angle):
    """pin end (sch coords) + lib angle -> stub end, label angle, justify."""
    a = math.radians(angle)
    dx, dy = -math.cos(a), math.sin(a)
    dx, dy = round(dx), round(dy)
    ex, ey = px + dx * STUB, py + dy * STUB
    if dx < 0:
        return ex, ey, 180, "right"
    if dx > 0:
        return ex, ey, 0, "left"
    if dy < 0:
        return ex, ey, 90, "left"
    return ex, ey, 270, "right"


PAPERS = [("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594), ("A0", 1189, 841)]


def layout(sheet):
    for paper, W, H in PAPERS:
        x, y, rowh = 25.4, 30.48, 0
        ok = True
        placed = []
        for p in sheet.parts:
            x0, y0, x1, y1, room = p.extents()
            w = (x1 - x0) + room["L"] + room["R"] + 12
            h = (y1 - y0) + room["U"] + room["D"] + 14
            if x + w > W - 20:
                x = 25.4
                y += rowh
                rowh = 0
            ox = snap(x + room["L"] - x0 + 4)
            oy = snap(y + room["U"] + y1 + 6)
            placed.append((p, ox, oy))
            x += w
            rowh = max(rowh, h)
        if y + rowh < H - 50:
            return paper, W, H, placed
    return paper, W, H, placed


def eff(size=1.27, justify=None, hide=False):
    e = [Sym("effects"), [Sym("font"), [Sym("size"), size, size]]]
    if justify:
        e.append([Sym("justify")] + [Sym(j) for j in justify.split()])
    if hide:
        e.append([Sym("hide"), Sym("yes")])
    return e


def render_sheet(sheet, global_nets, root_uuid, page, is_root=False,
                 sheets=None):
    out = [Sym("kicad_sch"), [Sym("version"), 20250114],
           [Sym("generator"), "etx90ec_schgen"],
           [Sym("generator_version"), "9.0"],
           [Sym("uuid"), root_uuid if is_root else sheet.uuid]]
    paper, W, H, placed = layout(sheet) if sheet.parts else ("A4", 297, 210, [])
    out.append([Sym("paper"), paper])
    out.append([Sym("title_block"), [Sym("title"), sheet.title],
                [Sym("date"), "2026-12-05"], [Sym("rev"), "v0 draft"],
                [Sym("company"), "etx90ec-board"],
                [Sym("comment"), 1, "UNVERIFIED first draft - generated by tools/gen_schematic.py"]])
    libs = [Sym("lib_symbols")]
    seen = set()
    for p in sheet.parts:
        if p.lib_id not in seen:
            seen.add(p.lib_id)
            libs.append(lookup(p.lib_id))
    out.append(libs)
    path = "/%s/%s" % (root_uuid, sheet.uuid)
    items = []
    for p, ox, oy in placed:
        sid = uid(sheet.name, p.ref, p.unit)
        x0, y0, x1, y1 = bbox(p.sym, p.unit)
        small = (x1 - x0) < 5
        props = {pr[1]: pr for pr in findall(p.sym, "property")}
        fp = p.footprint if p.footprint is not None else props["Footprint"][2]
        if small:
            rpos, rj = (ox + 3.81, oy - 1.27), "left"
            vpos, vj = (ox + 3.81, oy + 1.27), "left"
        else:
            rpos, rj = (ox + x0, oy - y1 - 1.27), "left bottom"
            vpos, vj = (ox + x0, oy - y0 + 3.81), "left top"
        s = [Sym("symbol"), [Sym("lib_id"), p.lib_id], [Sym("at"), ox, oy, 0],
             [Sym("unit"), p.unit], [Sym("exclude_from_sim"), Sym("no")],
             [Sym("in_bom"), Sym("no") if p.ref.startswith("#") else Sym("yes")],
             [Sym("on_board"), Sym("no") if p.ref.startswith("#") else Sym("yes")],
             [Sym("dnp"), Sym("yes") if p.dnp else Sym("no")],
             [Sym("uuid"), sid],
             [Sym("property"), "Reference", p.ref, [Sym("at"), rpos[0], rpos[1], 0],
              eff(justify=rj, hide=p.ref.startswith("#"))],
             [Sym("property"), "Value", p.value, [Sym("at"), vpos[0], vpos[1], 0],
              eff(justify=vj)],
             [Sym("property"), "Footprint", fp, [Sym("at"), ox, oy, 0], eff(hide=True)],
             [Sym("property"), "Datasheet",
              props["Datasheet"][2] if "Datasheet" in props else "",
              [Sym("at"), ox, oy, 0], eff(hide=True)],
             [Sym("property"), "Description",
              p.note or (props["Description"][2] if "Description" in props else ""),
              [Sym("at"), ox, oy, 0], eff(hide=True)]]
        for k, v in p.fields.items():
            s.append([Sym("property"), k, v, [Sym("at"), ox, oy, 0], eff(hide=True)])
        s.append([Sym("instances"), [Sym("project"), PROJECT,
                  [Sym("path"), path, [Sym("reference"), p.ref], [Sym("unit"), p.unit]]]])
        items.append(s)
        for (net, pin) in p.resolved.values():
            if net == "__SKIP__":
                continue
            px, py = ox + pin["x"], oy - pin["y"]
            if net in (None, "__UNSET__"):
                items.append([Sym("no_connect"), [Sym("at"), px, py],
                              [Sym("uuid"), uid(sid, pin["number"], "nc")]])
                continue
            ex, ey, ang, just = label_geom(px, py, pin["angle"])
            items.append([Sym("wire"), [Sym("pts"), [Sym("xy"), px, py], [Sym("xy"), ex, ey]],
                          [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
                          [Sym("uuid"), uid(sid, pin["number"], "w")]])
            if net in global_nets:
                items.append([Sym("global_label"), net, [Sym("shape"), Sym("passive")],
                              [Sym("at"), ex, ey, ang], [Sym("fields_autoplaced"), Sym("yes")],
                              eff(justify=just), [Sym("uuid"), uid(sid, pin["number"], "gl")],
                              [Sym("property"), "Intersheetrefs", "${INTERSHEET_REFS}",
                               [Sym("at"), ex, ey, 0], eff(justify=just, hide=True)]])
            else:
                items.append([Sym("label"), net, [Sym("at"), ex, ey, ang],
                              eff(justify=just + " bottom"),
                              [Sym("uuid"), uid(sid, pin["number"], "l")]])
    # notes block
    ny = H - 45
    for i, t in enumerate(sheet.notes):
        items.append([Sym("text"), t, [Sym("exclude_from_sim"), Sym("no")],
                      [Sym("at"), 25.4, ny - 4 * (len(sheet.notes) - i), 0],
                      eff(size=1.778, justify="left bottom"),
                      [Sym("uuid"), uid(sheet.name, "note", i)]])
    if is_root:
        x = 30
        for i, sh in enumerate(sheets):
            sx, sy = 25.4 + (i % 4) * 70, 50.8 + (i // 4) * 50
            items.append([Sym("sheet"), [Sym("at"), sx, sy], [Sym("size"), 50.8, 30.48],
                          [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes")],
                          [Sym("on_board"), Sym("yes")], [Sym("dnp"), Sym("no")],
                          [Sym("fields_autoplaced"), Sym("yes")],
                          [Sym("stroke"), [Sym("width"), 0.1524], [Sym("type"), Sym("solid")]],
                          [Sym("fill"), [Sym("color"), 0, 0, 0, 0.0]],
                          [Sym("uuid"), sh.uuid],
                          [Sym("property"), "Sheetname", sh.name, [Sym("at"), sx, sy - 0.7, 0],
                           eff(justify="left bottom")],
                          [Sym("property"), "Sheetfile", sh.name + ".kicad_sch",
                           [Sym("at"), sx, sy + 31.1, 0], eff(justify="left top")],
                          [Sym("instances"), [Sym("project"), PROJECT,
                           [Sym("path"), "/" + root_uuid, [Sym("page"), str(i + 2)]]]]])
    out.extend(items)
    if is_root:
        out.append([Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]])
    out.append([Sym("embedded_fonts"), Sym("no")])
    return dump(out) + "\n"


def custom_lib_text():
    lib = [Sym("kicad_symbol_lib"), [Sym("version"), 20241209],
           [Sym("generator"), "etx90ec_schgen"], [Sym("generator_version"), "9.0"]]
    for lid, s in CUSTOM.items():
        s = copy.deepcopy(s)
        s[1] = lid.split(":", 1)[1]
        lib.append(s)
    return dump(lib) + "\n"
