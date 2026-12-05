"""Export fabrication and documentation outputs from the routed board.

    python tools/export_fab.py

  fab/gerbers/          Gerbers (Protel extensions) + Excellon drill, JLCPCB-style
  fab/etx90ec-controller-gerbers.zip   the same, zipped for upload
  docs/drc.rpt          KiCad DRC report
  docs/board-top.png    3D render, top
  docs/board-bottom.png 3D render, bottom
  docs/board-iso.png    3D render, angled
  docs/board-top-silk.png / .pdf  top without 3D models / flat copper + silkscreen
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
    # silkscreen views: a copy of the board without 3D models, and a flat PDF
    import tempfile
    bare = os.path.join(tempfile.gettempdir(), "etx_nomodels.kicad_pcb")
    code = ("import pcbnew, sys; b = pcbnew.LoadBoard(sys.argv[1]); "
            "[fp.Models().clear() for fp in b.GetFootprints()]; b.Save(sys.argv[2])")
    subprocess.run([os.path.join(KICAD_BIN, "python.exe"), "-c", code, PCB, bare],
                   capture_output=True, text=True)
    run("pcb", "render", "--side", "top", "--quality", "high", "--zoom", "1.35", "-w", "2400", "-h", "1300",
        "-o", os.path.join(DOCS, "board-top-silk.png"), bare)
    run("pcb", "export", "pdf", "--layers", "F.Cu,F.Mask,F.Silkscreen,Edge.Cuts", "--mode-single",
        "-o", os.path.join(DOCS, "board-top-silk.pdf"), PCB)
    run("pcb", "export", "pdf", "--layers", "F.Fab,F.Silkscreen,Edge.Cuts", "--mode-single",
        "--include-border-title", "-o", os.path.join(DOCS, "assembly-top.pdf"), PCB)
    print("wrote", z)


if __name__ == "__main__":
    main()
