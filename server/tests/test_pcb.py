"""pcb: the KiCad reader against KiCad's own numbers, and the drawing's ids,
colours, crop and errors."""

import math
import re
from dataclasses import replace
from pathlib import Path

import pytest

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.pcb import View, ident
from napkin.kicad import BoardError, arc_points, load_board, parse_board, parse_sexpr
from napkin.paths import components_dir
from napkin.theme import Theme

EXAMPLES = components_dir() / "pcb" / "examples"
BLINKER = EXAMPLES / "blinker.kicad_pcb"

# A KiCad 8 style board: properties instead of fp_text, an inner layer, an arc
# track whose net is given by number, an oval drill and a chamfered pad.
MINI = """(kicad_pcb (version 20240108) (generator "test")
  (general (thickness 1.6))
  (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (31 "B.Cu" signal)
          (37 "F.SilkS" user "F.Silkscreen") (44 "Edge.Cuts" user))
  (net 0 "") (net 1 "/VIN") (net 2 "+5V")
  (footprint "Lib:X" (layer "F.Cu") (at 10 10 90)
    (property "Reference" "J1" (at 0 -2 90) (layer "F.SilkS") (effects (font (size 1 1))))
    (property "Value" "conn" (at 0 2 90) (layer "F.Fab") (hide yes)
      (effects (font (size 1 1))))
    (pad "1" thru_hole oval (at 1 0 90) (size 1.5 2.5) (drill oval 0.8 1.6)
      (layers "*.Cu" "*.Mask") (net 1 "/VIN"))
    (pad "2" smd rect (at -1 0 90) (size 1 1) (layers "F.Cu") (chamfer_ratio 0.25)
      (chamfer top_left) (net 2 "+5V")))
  (arc (start 2 5) (mid 3 4) (end 4 5) (width 0.2) (layer "In1.Cu") (net 2))
  (gr_rect (start 0 0) (end 20 20) (stroke (width 0.1) (type default)) (fill none)
    (layer "Edge.Cuts"))
)"""


@pytest.fixture
def pcb(env):
    return COMPONENTS["pcb"](replace(env, files=EXAMPLES))


def view(spec: dict) -> View:
    return View(load_board(BLINKER), {"file": "blinker.kicad_pcb", **spec}, Theme())


def test_pads_sit_where_kicad_puts_them():
    # pcbnew's PAD.GetPosition(), GetOrientationDegrees() and GetNetname()
    kicad = {"U1.8": (152.475, 98.095, 0, "VCC"), "R1.1": (157, 95.4875, 270, "VCC"),
             "R3.1": (144.4125, 100.635, 180, "OUT"), "C1.2": (157, 104.45, 270, "GND"),
             "D1.1": (142.5875, 96.9625, 270, "GND"), "J1.2": (139, 105.54, 0, "GND")}
    pads = {pad.id: pad for fp in load_board(BLINKER).footprints for pad in fp.pads}
    for pid, (x, y, angle, net) in kicad.items():
        pad = pads[pid]
        assert pad.at == pytest.approx((x, y), abs=1e-9), pid
        assert pad.angle % 360 == angle and pad.net == net, pid


def test_board_contents():
    board = load_board(BLINKER)
    assert board.copper == ["F.Cu", "B.Cu"] and board.thickness == 1.6
    assert board.nets == ["DIS", "GND", "LED", "OUT", "THR", "VCC"]
    assert [z.net for z in board.zones] == ["GND"] and board.zones[0].polygons
    assert len(board.vias) == 3 and all(v.net == "GND" for v in board.vias)
    r1 = next(fp for fp in board.footprints if fp.ref == "R1")
    assert (r1.value, r1.lib) == ("1k", "Resistor_SMD:R_0805_2012Metric")
    ref = next(t for t in r1.texts if t.text == "R1")
    assert ref.angle == 90  # the footprint turns by 270°; KiCad keeps the text upright


def test_arcs_follow_their_midpoint():
    for mid in ((1, 1), (1, -1)):
        pts = arc_points((0, 0), mid, (2, 0))
        assert pts[0] == (0, 0) and pts[-1] == (2, 0)
        assert all(math.dist(p, (1, 0)) == pytest.approx(1) for p in pts)
        assert all(p[1] * mid[1] >= -1e-9 for p in pts)  # on the midpoint's side
    big = arc_points((0, 0), (1, -1), (2, 0.001))  # nearly a full turn the long way round
    assert len(big) > 3


def test_kicad_8_names_inner_layers_and_pad_shapes():
    board = parse_board(MINI)
    assert board.copper == ["F.Cu", "In1.Cu", "B.Cu"]
    (fp,) = board.footprints
    assert (fp.ref, fp.value) == ("J1", "conn")
    assert [t.text for t in fp.texts] == ["J1"]  # the hidden value is not drawn
    oval, square = fp.pads
    assert oval.at == pytest.approx((10, 9))  # (1, 0) turned by 90° counter-clockwise
    assert oval.drill == (0.8, 1.6) and oval.on("B.Cu") and oval.shapes[0].corner == 0.75
    assert len(square.shapes[0].points) == 5  # one corner chamfered
    (arc,) = board.tracks
    assert arc.net == "+5V" and arc.layer == "In1.Cu"
    assert arc.length == pytest.approx(math.pi, rel=1e-2)  # half a circle of radius 1
    v = View(board, {"file": "x.kicad_pcb", "highlight": ["/VIN"]}, Theme())
    assert v.net_id == {"+5V": "+5V", "/VIN": "VIN"} and v.color == {"VIN": "napkinc0"}


@pytest.mark.parametrize(("text", "words"), [
    ("(kicad_sch (version 20230121))", "not a KiCad board"),
    ("(kicad_pcb (version 20171130))", "KiCad 5 board"),
    ("(kicad_pcb (version 20221018) (net 0 \"\")", "unbalanced parentheses"),
])
def test_reader_errors(text, words):
    with pytest.raises(BoardError, match=words):
        parse_board(text)


def test_sexpr_strings_and_escapes():
    assert parse_sexpr('(a "b \\"c\\"" (d 1.5))') == ["a", 'b "c"', ["d", "1.5"]]


def test_ids_keep_kicad_names_where_they_can():
    assert [ident(n) for n in ("GND", "/VIN", "+3V3", "Net-(R1-Pad2)", "~{RST}")] == [
        "GND", "VIN", "+3V3", "Net-(R1-Pad2)", "_RST_"]


def test_click_texts():
    info = view({}).info()
    assert info["U1"].title == "U1: NE555"
    assert info["U1"].summary == ("NE555, SOIC-8_3.9x4.9mm_P1.27mm (top); 1 GND, 2 THR, "
                                  "3 OUT, 4 VCC, 5 –, 6 THR, 7 DIS, 8 VCC")
    assert info["J1.1"].summary == "net VCC; through-hole rect 1.7 × 1.7 mm, drill ⌀1 mm"
    gnd = info["GND"].summary
    assert gnd.startswith("5 pads (C1.2, C2.2, D1.1, J1.2, U1.1); track ")
    assert gnd.endswith("3 vias; zone on B.Cu")
    assert info["THR"].lines == ["Track widths: 0.25 mm"]


def test_highlight_colours_and_greys():
    tex = view({"highlight": ["VCC", "C2"]}).tex()
    assert re.search(r"\\draw\[napkinc0, line width=0\.24\d*cm\]", tex)  # VCC, 0.5 mm
    assert "\\begin{scope}[napkin id=C2.1]\n\\fill[napkinc1" in tex  # the footprint wins
    assert "napkindim" in tex and "napkincu0," not in tex  # nothing else in layer colours


def test_focus_crops_to_the_elements():
    v = view({"focus": ["C2"]})
    assert v.box == pytest.approx((151.35, 91.765, 157.25, 96.235))  # C2's pads and silk
    assert set(v.info()) >= {"C2", "C2.1", "VCC", "GND"}
    assert "U1" not in v.info() and "J1" not in v.info()


async def test_render_and_relative_paths(pcb):
    rendered = await pcb.render(pcb.normalize({"file": "blinker.kicad_pcb"}), Theme())
    assert "data-napkin-id='U1.8'" in rendered.svg
    assert rendered.info["LED"].summary.startswith("2 pads (D1.2, R3.2)")


@pytest.mark.parametrize(("spec", "field", "words"), [
    ({"file": "missing.kicad_pcb"}, "file", "cannot read missing.kicad_pcb: No such file"),
    ({"file": "blinker.kicad_pcb", "layers": ["F.Cu", "F.Silkscreen"]}, "layers[1]",
     "no layer `F.Silkscreen` on this board (layers: F.Cu, B.Cu,"),
    ({"file": "blinker.kicad_pcb", "highlight": ["vcc"]}, "highlight[0]",
     "no footprint, pad or net `vcc` on this board; did you mean `VCC`?"),
    ({"file": "blinker.kicad_pcb", "focus": ["U9"]}, "focus[0]", "no footprint, pad or net `U9`"),
])
def test_errors_name_the_field(pcb, spec, field, words):
    with pytest.raises(SpecError) as e:
        pcb.normalize(spec)
    assert words in str(e.value)
    assert e.value.path == field


def test_a_server_without_files_says_so(env):
    with pytest.raises(SpecError, match="cannot read files") as e:
        COMPONENTS["pcb"](env).normalize({"file": str(BLINKER)})
    assert e.value.path == "file"


def test_the_example_board_is_kicad_output():
    assert Path(BLINKER).read_text().startswith("(kicad_pcb (version 20221018) (generator pcbnew)")
