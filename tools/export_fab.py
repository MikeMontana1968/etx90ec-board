"""Export fabrication and documentation outputs from the routed board.

    python tools/export_fab.py

  fab/gerbers/          Gerbers (Protel extensions) + Excellon drill, JLCPCB-style
  fab/etx90ec-controller-gerbers.zip   the same, zipped for upload
  docs/drc.rpt          KiCad DRC report
  docs/board-top.png    3D render, top
  docs/board-bottom.png 3D render, bottom
  docs/board-iso.png    3D render, angled
  docs/assembly-top.pdf assembly drawing (references on silk, values on fab)
"""
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KICAD_BIN = os.environ.get("KICAD_BIN", r"C:\Program Files\KiCad\10.0\bin")
CLI = os.path.join(KICAD_BIN, "kicad-cli.exe" if os.name == "nt" else "kicad-cli")
PCB = os.path.join(ROOT, "kicad", "etx90ec-controller.kicad_pcb")
FAB = os.path.join(ROOT, "fab")
GERB = os.path.join(FAB, "gerbers")
DOCS = os.path.join(ROOT, "docs")


def run(*args):
    r = subprocess.run([CLI] + list(args), capture_output=True, text=True)
    if r.returncode not in (0, 5):     # 5 = DRC found violations (reported, not fatal here)
        sys.exit("kicad-cli %s failed:\n%s%s" % (" ".join(args), r.stdout, r.stderr))
    return r.stdout


def main():
    os.makedirs(GERB, exist_ok=True)
    for f in os.listdir(GERB):
        os.remove(os.path.join(GERB, f))
    run("pcb", "export", "gerbers", "--layers",
        "F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts",
        "--subtract-soldermask", "--no-x2", "-o", GERB + os.sep, PCB)
    run("pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm",
        "--excellon-zeros-format", "decimal", "--excellon-oval-format", "route",
        "--generate-map", "--map-format", "gerberx2", "-o", GERB + os.sep, PCB)
    z = os.path.join(FAB, "etx90ec-controller-gerbers.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(os.listdir(GERB)):
            zf.write(os.path.join(GERB, f), f)
    print(run("pcb", "drc", "--severity-all", "--schematic-parity", "-o",
              os.path.join(DOCS, "drc.rpt"), PCB).strip())
    for side in ("top", "bottom"):
        run("pcb", "render", "--side", side, "--quality", "high", "-w", "2000", "-h", "1800",
            "-o", os.path.join(DOCS, "board-%s.png" % side), PCB)
    run("pcb", "render", "--side", "top", "--quality", "high", "--perspective", "--rotate", "-50,0,25",
        "--zoom", "0.9", "-w", "2000", "-h", "1400", "-o", os.path.join(DOCS, "board-iso.png"), PCB)
    run("pcb", "export", "pdf", "--layers", "F.Fab,F.Silkscreen,Edge.Cuts", "--mode-single",
        "--include-border-title", "-o", os.path.join(DOCS, "assembly-top.pdf"), PCB)
    print("wrote", z)


if __name__ == "__main__":
    main()
