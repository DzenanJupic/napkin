"""Builds blinker.kicad_pcb with KiCad's own Python API (KiCad 7, footprints
from the official library), so the example is a real board that passes DRC:

    python3 make-blinker.py   # needs KiCad's `pcbnew` module and kicad-footprints

A 555 astable (datasheet Figure 8-6) blinks an LED at f = 1.44 / ((R1 + 2 R2) C1)
≈ 1 Hz. Top layer: parts and tracks; bottom layer: a ground pour.
"""

from pathlib import Path

import pcbnew
from pcbnew import FromMM, VECTOR2I

LIB = Path("/usr/share/kicad/footprints")
OUT = Path(__file__).with_name("blinker.kicad_pcb")

# ref: (library, footprint, value, x, y, rotation)
PARTS = {
    "U1": ("Package_SO", "SOIC-8_3.9x4.9mm_P1.27mm", "NE555", 150, 100, 0),
    "R1": ("Resistor_SMD", "R_0805_2012Metric", "1k", 157, 96.4, 270),
    "R2": ("Resistor_SMD", "R_0805_2012Metric", "68k", 157, 100, 270),
    "C1": ("Capacitor_SMD", "C_0805_2012Metric", "10u", 157, 103.5, 270),
    "C2": ("Capacitor_SMD", "C_0805_2012Metric", "100n", 154.3, 94, 0),
    "R3": ("Resistor_SMD", "R_0805_2012Metric", "470", 143.5, 100.635, 180),
    "D1": ("LED_SMD", "LED_0805_2012Metric", "red", 142.5875, 97.9, 270),
    "J1": ("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "5V", 139, 103, 0),
}
NETS = {
    "VCC": ["J1.1", "U1.8", "U1.4", "R1.1", "C2.1"],
    "GND": ["J1.2", "U1.1", "C1.2", "C2.2", "D1.1"],
    "DIS": ["U1.7", "R1.2", "R2.1"],
    "THR": ["U1.6", "U1.2", "R2.2", "C1.1"],
    "OUT": ["U1.3", "R3.1"],
    "LED": ["R3.2", "D1.2"],
}
POWER, SIGNAL = 0.5, 0.25  # track widths, mm


def build() -> pcbnew.BOARD:
    board = pcbnew.BOARD()
    fps = {}
    for ref, (lib, name, value, x, y, rot) in PARTS.items():
        fp = pcbnew.FootprintLoad(str(LIB / f"{lib}.pretty"), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(value)
        fp.SetPosition(VECTOR2I(FromMM(x), FromMM(y)))
        fp.SetOrientationDegrees(rot)
        board.Add(fp)
        fps[ref] = fp
    nets = {}
    for name, pads in NETS.items():
        nets[name] = net = pcbnew.NETINFO_ITEM(board, name)
        board.Add(net)
        for pad in pads:
            ref, number = pad.split(".")
            fps[ref].FindPadByNumber(number).SetNet(net)

    def at(pad: str) -> tuple[float, float]:
        ref, number = pad.split(".")
        p = fps[ref].FindPadByNumber(number).GetPosition()
        return pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)

    def track(net: str, width: float, *points) -> None:
        pts = [at(p) if isinstance(p, str) else p for p in points]
        for a, b in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(VECTOR2I(FromMM(a[0]), FromMM(a[1])))
            t.SetEnd(VECTOR2I(FromMM(b[0]), FromMM(b[1])))
            t.SetWidth(FromMM(width))
            t.SetLayer(pcbnew.F_Cu)
            t.SetNet(nets[net])
            board.Add(t)

    def via(net: str, x: float, y: float) -> tuple[float, float]:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(VECTOR2I(FromMM(x), FromMM(y)))
        v.SetWidth(FromMM(0.8))
        v.SetDrill(FromMM(0.4))
        v.SetNet(nets[net])
        board.Add(v)
        return x, y

    u = {n: at(f"U1.{n}") for n in "12345678"}
    # supply: J1 up the left edge and along the top to C2, which sits at U1's VCC pin
    r1 = at("R1.1")
    track("VCC", POWER, "J1.1", (139, 94), "C2.1")
    track("VCC", POWER, "U1.8", (153.5, u["8"][1]), (153.5, r1[1]), (153.5, 94))
    track("VCC", POWER, (153.5, r1[1]), "R1.1")
    x = u["4"][0] - 1.3  # RESET to VCC, bending down to the header
    track("VCC", POWER, "U1.4", (x, u["4"][1]), (x - 1.1, 103), "J1.1")
    # timing: R1, R2 and C1 in a column right of U1; TRIG joins THR under the body
    track("DIS", SIGNAL, "U1.7", (157, u["7"][1]))
    track("DIS", SIGNAL, "R1.2", "R2.1")
    track("THR", SIGNAL, "U1.6", (157, u["6"][1]))
    track("THR", SIGNAL, "R2.2", "C1.1")
    track("THR", SIGNAL, "U1.2", (u["2"][0] + 1.075, u["2"][1]),
          (u["2"][0] + 2.345, u["6"][1]), "U1.6")
    # output: R3 and the LED left of U1
    track("OUT", SIGNAL, "U1.3", "R3.1")
    track("LED", SIGNAL, "R3.2", "D1.2")
    # ground: every GND pad drops a via into the bottom pour
    gnd = via("GND", 145.8, u["1"][1])
    track("GND", POWER, "U1.1", gnd)
    k = at("D1.1")
    track("GND", POWER, "D1.1", (gnd[0] - 1.1, k[1]), gnd)
    track("GND", POWER, "C2.2", via("GND", at("C2.2")[0], 92.6))
    track("GND", POWER, "C1.2", via("GND", 157, 105.9))

    outline(board, 136, 91, 160, 108, 1.5)
    pour(board, nets["GND"], 136, 91, 160, 108)
    label = pcbnew.PCB_TEXT(board)
    label.SetText("555 blinker")
    label.SetPosition(VECTOR2I(FromMM(150), FromMM(106.2)))
    label.SetLayer(pcbnew.F_SilkS)
    label.SetTextSize(VECTOR2I(FromMM(1), FromMM(1)))
    label.SetTextThickness(FromMM(0.15))
    board.Add(label)
    return board


def outline(board: pcbnew.BOARD, x0: float, y0: float, x1: float, y1: float, r: float) -> None:
    """A rectangle with rounded corners on Edge.Cuts."""
    def shape(kind, *pts):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(kind)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(FromMM(0.1))
        if kind == pcbnew.SHAPE_T_SEGMENT:
            s.SetStart(VECTOR2I(FromMM(pts[0][0]), FromMM(pts[0][1])))
            s.SetEnd(VECTOR2I(FromMM(pts[1][0]), FromMM(pts[1][1])))
        else:
            s.SetArcGeometry(*(VECTOR2I(FromMM(x), FromMM(y)) for x, y in pts))
        board.Add(s)

    k = r * (1 - 2 ** -0.5)  # the arc's midpoint, in from the corner
    shape(pcbnew.SHAPE_T_SEGMENT, (x0 + r, y0), (x1 - r, y0))
    shape(pcbnew.SHAPE_T_ARC, (x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
    shape(pcbnew.SHAPE_T_SEGMENT, (x1, y0 + r), (x1, y1 - r))
    shape(pcbnew.SHAPE_T_ARC, (x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1))
    shape(pcbnew.SHAPE_T_SEGMENT, (x1 - r, y1), (x0 + r, y1))
    shape(pcbnew.SHAPE_T_ARC, (x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))
    shape(pcbnew.SHAPE_T_SEGMENT, (x0, y1 - r), (x0, y0 + r))
    shape(pcbnew.SHAPE_T_ARC, (x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0))


def pour(board: pcbnew.BOARD, net, x0: float, y0: float, x1: float, y1: float) -> None:
    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.B_Cu)
    zone.SetNet(net)
    zone.SetLocalClearance(FromMM(0.4))
    poly = zone.Outline()
    poly.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        poly.Append(FromMM(x), FromMM(y))
    board.Add(zone)


if __name__ == "__main__":
    build().Save(str(OUT))
    # The zone filler needs a board loaded from a file (with its project).
    board = pcbnew.LoadBoard(str(OUT))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(OUT))
    for suffix in (".kicad_pro", ".kicad_prl"):  # written by LoadBoard; not needed
        OUT.with_suffix(suffix).unlink(missing_ok=True)
    print("wrote", OUT)
