"""Build grouped, vendor-ready BOMs from the KiCad schematic.

    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" tools/make_bom.py [--boards N]

Why this exists: a KiCad BOM exported without grouping has one row per
reference, each with Qty 1. Upload that to Mouser and every line reads "1".
This script groups by part, writes an explicit integer Quantity column, and
checks the totals against the netlist before anything is uploaded.

Outputs (bom/):
  bom-master.csv    every line, kit and distributor, with per-board and total qty
  bom-digikey.csv   distributor lines only, DigiKey BOM Manager headers
  bom-mouser.csv    distributor lines only, Mouser BOM tool headers
  bom-jlcpcb.csv    distributor lines only, JLCPCB/LCSC assembly headers
  amazon-kits.md    the kit-sourced parts as a shopping / sorting list
  tht-joints.md     solder-joint count per part (hand-assembly estimate)
"""
import argparse
import collections
import csv
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sexpr import parse, find, findall  # noqa

ROOT = os.path.dirname(HERE)
SCH = os.path.join(ROOT, "kicad", "etx90ec-controller.kicad_sch")
BOMDIR = os.path.join(ROOT, "bom")
KICAD_BIN = os.environ.get("KICAD_BIN", r"C:\Program Files\KiCad\10.0\bin")
CLI = os.path.join(KICAD_BIN, "kicad-cli.exe" if os.name == "nt" else "kicad-cli")
FP_DIR = os.environ.get("KICAD_FOOTPRINT_DIR",
                        os.path.join(os.path.dirname(KICAD_BIN), "share", "kicad", "footprints"))
EXTRA_LINES = [
    {"Qty per board": 1, "References": "(off-board, wired to J501)", "Value": "Modem board: TBD",
     "Footprint": "", "Manufacturer": "", "MPN": "Modem board: TBD", "MPN status": "TBD",
     "Source": "TBD (see docs/modem.md)", "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "",
     "DNP": ""},
    # premade off-board cables, bought not built (listed under "Cables" in amazon-kits.md)
    {"Qty per board": 1, "References": "(off-board) J301 -> ETX HBX port", "Value": "HBX link cable",
     "Footprint": "", "Manufacturer": "",
     "MPN": "4 ft (1.2 m) Cat5e/Cat6 Ethernet patch cable, straight-through T568B both ends, "
            "NOT crossover (carries +12 V on pin 1)",
     "MPN status": "generic", "Source": "Amazon", "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "",
     "DNP": ""},
    {"Qty per board": 1, "References": "(off-board) J105 SCOPE 12V OUT -> ETX power jack",
     "Value": "Scope power cable", "Footprint": "", "Manufacturer": "",
     "MPN": "4 ft DC cable, 5.5 mm male to 5.5 mm male barrel, 18 AWG or heavier; "
            "TODO inner pin 2.1 vs 2.5 mm and polarity unconfirmed (default 5.5x2.1 centre +)",
     "MPN status": "generic", "Source": "Amazon", "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "",
     "DNP": ""},
    {"Qty per board": 1, "References": "(off-board, on the scope) via the IMU socket",
     "Value": "IMU breakout", "Footprint": "", "Manufacturer": "Adafruit",
     "MPN": "4517 (LSM6DSOX + LIS3MDL 9-DoF, STEMMA QT)", "MPN status": "catalog",
     "Source": "Adafruit / DigiKey (breakout board)", "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "",
     "DNP": ""},
    {"Qty per board": 1, "References": "(off-board) IMU socket -> IMU breakout",
     "Value": "IMU cable", "Footprint": "", "Manufacturer": "",
     "MPN": "STEMMA QT / Qwiic (JST-SH 4-pin) to 0.1 in male jumper cable, 0.5-1 m",
     "MPN status": "generic", "Source": "Amazon", "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "",
     "DNP": ""},
    {"Qty per board": 1, "References": "(off-board) J601 CAMERA -> Canon 70D remote port",
     "Value": "Camera shutter cable", "Footprint": "", "Manufacturer": "",
     "MPN": "Shutter release cable, 3.5 mm stereo male to Canon E3 (2.5 mm stereo) male, 3-4 ft",
     "MPN status": "generic", "Source": "Amazon", "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "",
     "DNP": ""},
]
def _encl(qty, value, mpn, source, mfr="", status="generic"):
    return {"Qty per board": qty, "References": "(enclosure)", "Value": value, "Footprint": "",
            "Manufacturer": mfr, "MPN": mpn, "MPN status": status, "Source": source,
            "Mouser PN": "", "DigiKey PN": "", "LCSC PN": "", "DNP": "", "Heading": "Enclosure"}


EXTRA_LINES += [
    _encl(1, "Enclosure", "1554QA2GYCL (IP68, clear lid; PCB up to ~127 x 127 mm)", "DigiKey",
          "Hammond Manufacturing", "catalog"),
    _encl(1, "Inner panel", "1554QPL (board mounts on M3 standoffs on this panel)", "DigiKey",
          "Hammond Manufacturing", "catalog"),
    _encl(4, "Standoff", "M3 x 10 mm nylon or brass standoff + screws", "Amazon"),
    _encl(2, "RJ-45 bulkhead", "IP67 RJ-45 (8P8C) panel-mount bulkhead coupler, straight-through",
          "Amazon"),
    _encl(2, "DC bulkhead", "IP67 panel-mount 5.5 x 2.1 mm DC jack with short leads (12 V in, scope out)",
          "Amazon"),
    _encl(2, "Short patch cable", "RJ-45 Cat5e/Cat6 patch cable 0.15-0.3 m, straight-through (bulkhead to board)",
          "Amazon"),
    _encl(2, "DC pigtail", "5.5 x 2.1 mm DC plug pigtail, 18 AWG (bulkhead lugs to board jack)", "Amazon"),
    _encl(2, "SMA bulkhead", "u.FL (IPEX) to SMA female bulkhead pigtail, ~15 cm (GPS, modem antennas)",
          "Amazon"),
    _encl(3, "Cable gland", "PG7 / M12 IP68 cable gland (battery lead, camera lead, IMU lead)", "Amazon"),
]
FIELDS = ["Reference", "Value", "Footprint", "Manufacturer", "MPN", "MPN status", "Source",
          "Mouser PN", "DigiKey PN", "LCSC PN", "${DNP}"]


def run(args):
    r = subprocess.run([CLI] + args, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("kicad-cli failed: %s\n%s" % (" ".join(args), r.stderr))


def export_rows(tmp):
    """One row per placed symbol (ungrouped) -- grouping is done here, on purpose."""
    out = os.path.join(tmp, "flat.csv")
    run(["sch", "export", "bom", "--fields", ",".join(FIELDS),
         "--labels", ",".join(f.strip("${}") for f in FIELDS),
         "--group-by", "", "--ref-range-delimiter", "", "-o", out, SCH])
    with open(out, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def netlist_components(tmp):
    out = os.path.join(tmp, "net.net")
    run(["sch", "export", "netlist", "--format", "kicadsexpr", "-o", out, SCH])
    with open(out, encoding="utf-8") as f:
        tree = parse(f.read())[0]
    comps = {}
    for c in findall(find(tree, "components"), "comp"):
        ref = find(c, "ref")[1]
        props = {find(p, "name")[1]: (find(p, "value") or [None, ""])[1]
                 for p in findall(c, "property")}
        comps[ref] = {"dnp": "dnp" in props, "footprint": (find(c, "footprint") or [None, ""])[1]}
    return comps


def ref_key(r):
    m = re.match(r"([A-Za-z#]+)(\d+)", r)
    return (m.group(1), int(m.group(2))) if m else (r, 0)


_pad_cache = {}


def tht_pads(fp):
    """Number of through-hole pads in a footprint (= solder joints)."""
    if not fp:
        return None
    if fp in _pad_cache:
        return _pad_cache[fp]
    lib, name = fp.split(":", 1)
    path = os.path.join(FP_DIR, lib + ".pretty", name + ".kicad_mod")
    n = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            txt = f.read()
        n = len(re.findall(r"\(pad\s+\"[^\"]*\"\s+(?:thru_hole|np_thru_hole)", txt))
        n -= len(re.findall(r"\(pad\s+\"[^\"]*\"\s+np_thru_hole", txt))  # unplated: no joint
    _pad_cache[fp] = n
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", type=int, default=1, help="number of boards to buy for")
    a = ap.parse_args()
    os.makedirs(BOMDIR, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        rows = export_rows(tmp)
        comps = netlist_components(tmp)

    # group: one line per (Manufacturer, MPN, Footprint, DNP); Value is not a key,
    # so one MPN used under different labels (e.g. two PJ-063AH jacks) is one line
    groups = collections.OrderedDict()
    for r in sorted(rows, key=lambda r: ref_key(r["Reference"])):
        dnp = bool(r.get("DNP", "").strip())
        key = (r["Manufacturer"], r["MPN"] or r["Value"], r["Footprint"], dnp)
        groups.setdefault(key, []).append(r)

    lines = []
    for (mfr, mpn, fp, dnp), rs in groups.items():
        refs = sorted({r["Reference"] for r in rs}, key=ref_key)
        first = rs[0]
        val = " / ".join(sorted({r["Value"] for r in rs}))
        mpn = first["MPN"]
        lines.append({
            "Qty per board": 0 if dnp else len(refs),
            "Qty total": 0 if dnp else len(refs) * a.boards,
            "References": ", ".join(refs), "Value": val, "Footprint": fp,
            "Manufacturer": mfr, "MPN": mpn, "MPN status": first["MPN status"],
            "Source": first["Source"], "Mouser PN": first["Mouser PN"],
            "DigiKey PN": first["DigiKey PN"], "LCSC PN": first["LCSC PN"],
            "DNP": "DNP" if dnp else "", "_n": len(refs)})
    # parts that are bought but not placed on the board (no footprint, not counted
    # in the netlist check, never sent to a distributor file)
    for x in EXTRA_LINES:
        lines.append(dict(x, **{"Qty total": x["Qty per board"] * a.boards, "_n": 0, "_extra": True}))
    # kit lines first, then distributor lines, DNP last
    lines.sort(key=lambda l: (l["DNP"] != "", not l["Source"].startswith("Amazon"),
                              l["Source"], l["Value"]))
    for i, l in enumerate(lines, 1):
        l["Line"] = i

    # ---- checks: fail loudly before anything reaches a vendor
    fitted = [r for r, c in comps.items() if not c["dnp"]]
    total = sum(l["Qty per board"] for l in lines if not l.get("_extra"))
    placed_rows = {r["Reference"] for r in rows}
    assert placed_rows == set(comps), "BOM export and netlist disagree on references: %s" % (
        placed_rows ^ set(comps))
    assert total == len(fitted), "sum(Qty per board)=%d but %d fitted components" % (total, len(fitted))
    for l in lines:
        if not l["DNP"] and not l.get("_extra"):
            assert l["Qty per board"] == l["_n"] and l["Qty total"] == l["_n"] * a.boards
            assert isinstance(l["Qty total"], int) and l["Qty total"] >= 1

    master_cols = ["Line", "Qty per board", "Qty total", "References", "Value", "Footprint",
                   "Manufacturer", "MPN", "MPN status", "Source", "Mouser PN", "DigiKey PN",
                   "LCSC PN", "DNP"]
    with open(os.path.join(BOMDIR, "bom-master.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, master_cols, extrasaction="ignore", quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(lines)

    dist = [l for l in lines if not l["DNP"] and not l.get("_extra")
            and not l["Source"].startswith("Amazon")]
    kits = [l for l in lines if not l["DNP"] and l["Source"].startswith("Amazon")]

    def write(name, header, rowf):
        with open(os.path.join(BOMDIR, name), "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, quoting=csv.QUOTE_ALL)
            w.writerow(header)
            for l in dist:
                w.writerow(rowf(l))

    write("bom-mouser.csv",
          ["Mouser Part Number", "Manufacturer Part Number", "Manufacturer", "Quantity",
           "Customer Part Number"],
          lambda l: [l["Mouser PN"], l["MPN"], l["Manufacturer"], l["Qty total"], l["References"]])
    write("bom-digikey.csv",
          ["Digi-Key Part Number", "Manufacturer Part Number", "Manufacturer", "Quantity",
           "Customer Reference"],
          lambda l: [l["DigiKey PN"], l["MPN"], l["Manufacturer"], l["Qty total"], l["References"]])
    write("bom-jlcpcb.csv", ["Comment", "Designator", "Footprint", "LCSC Part #"],
          lambda l: [l["MPN"] or l["Value"], l["References"].replace(" ", ""),
                     l["Footprint"].split(":")[-1], l["LCSC PN"]])

    # ---- kit shopping list
    with open(os.path.join(BOMDIR, "amazon-kits.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Kit-sourced parts (generated by tools/make_bom.py, %d board%s)\n\n" % (
            a.boards, "" if a.boards == 1 else "s"))
        f.write("Buy one assortment per heading; check the kit contains every value listed.\n")
        by = collections.OrderedDict()
        for l in kits:
            by.setdefault(l.get("Heading", "Cables") if l.get("_extra") else l["Source"], []).append(l)
        for src, ls in by.items():
            f.write("\n## %s\n\n| Value / part | Qty | References |\n|---|---|---|\n" % src.replace("Amazon kit: ", "").replace("Amazon: ", ""))
            for l in ls:
                f.write("| %s | %d | %s |\n" % (l["MPN"], l["Qty total"], l["References"]))

    # ---- through-hole joints
    joints, unknown = 0, []
    per = []
    for ref, c in sorted(comps.items(), key=lambda kv: ref_key(kv[0])):
        if c["dnp"]:
            continue
        n = tht_pads(c["footprint"])
        if n is None:
            unknown.append(ref)
            n = 3
        joints += n
        per.append((ref, c["footprint"], n))
    with open(os.path.join(BOMDIR, "tht-joints.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Through-hole solder joints per board (generated)\n\n")
        f.write("Total: **%d joints** on %d fitted parts (DNP excluded).\n\n" % (joints, len(per)))
        if unknown:
            f.write("No footprint yet, counted as 3 joints: %s.\n\n" % ", ".join(unknown))
        f.write("| Ref | Footprint | Joints |\n|---|---|---|\n")
        for ref, fp, n in per:
            f.write("| %s | %s | %d |\n" % (ref, fp.split(":")[-1] if fp else "(none)", n))

    # ---- summary
    print("%-4s %-5s %-6s %-40s %-28s %s" % ("Line", "Qty/b", "Total", "MPN / value", "Source", "References"))
    for l in lines:
        print("%-4s %-5s %-6s %-40.40s %-28.28s %s" % (l["Line"], l["Qty per board"], l["Qty total"],
                                                     l["MPN"] or l["Value"], l["Source"], l["References"]))
    print("\nlines: %d (distributor %d, kit %d, DNP %d)" % (
        len(lines), len(dist), len(kits), sum(1 for l in lines if l["DNP"])))
    print("fitted parts per board: %d == sum(Qty per board) %d  OK" % (len(fitted), total))
    print("THT solder joints per board: %d%s" % (joints, " (incl. estimates for %s)" % ", ".join(unknown) if unknown else ""))


if __name__ == "__main__":
    main()
