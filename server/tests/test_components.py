"""Each component: its examples render live and statically, ids are clickable
(present as data-napkin-id), and the static SVG matches a golden file.

Regenerate goldens with NAPKIN_UPDATE_GOLDEN=1 after an intended change, then
render them to PNG and look at them."""

import math
import os
import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.plot import build_model
from napkin.paths import components_dir
from napkin.tex import _postprocess
from napkin.theme import Theme

GOLDEN = Path(__file__).parent / "golden"
EXAMPLES = sorted(components_dir().glob("*/examples/*.yaml"))


def load(path):
    spec = yaml.safe_load(path.read_text())
    return spec.pop("kind"), spec


def normalize_svg(svg):
    # Ids carry a content hash that includes the TeX version; numbers are stable.
    return re.sub(r"\bn[0-9a-f]{8}-", "N-", svg)


EXPECTED_IDS = {
    "math/rc-time-constant": {"tau", "R", "C"},
    "plot/rc-charging": {"uC", "uR", "tau"},
    "plot/sampling": {"x", "xk"},
    "plot/cosine-spectrum": {"pos", "neg"},
    "plot/rc-lowpass-gain": {"H", "fc"},
    "bode/second-order": {"mag", "phase", "w0"},
    "bode/lead-lag": {"lead_mag", "lead_phase", "lag_mag", "lag_phase"},
    "nyquist/third-order": {"H", "crit"},
    "pz/second-order": {"p1", "p2", "p3", "z1"},
    "pz/discrete": {"p1", "p2", "z1"},
    "table/full-adder": {"A", "B", "Cin", "S", "Cout", *(f"m{k}" for k in range(8))},
    "kmap/four-inputs": {*(f"m{k}" for k in range(16)), "g1", "g2"},
    "kmap/bcd-segment": {*(f"m{k}" for k in range(16)), "g1", "g2"},
    "timing/spi": {"CS", "SCLK", "MOSI", "MISO", "a-b", *(f"MOSI.{k}" for k in range(8)),
                   *(f"MISO.{k}" for k in range(8))},
    "timing/handshake": {"clk", "addr", "data", "req", "ack", "addr.0", "data.0"},
    "logic/mux": {"S", "A", "B", "g1", "g2", "Y"},
    "rlocus/third-order": {"p1", "p2", "p3", "b1", "b2", "b3", "asym", "bp1", "c1", "K1"},
    "rlocus/with-zero": {"p1", "p2", "z1", "b1", "b2", "bp1", "bp2"},
    "phasor/series-rl": {"I", "UR", "UL", "U", "phi"},
    "phasor/series-rlc": {"I", "UR", "UL", "UC", "U", "phi"},
    "logic/full-adder": {"A", "B", "Cin", "P", "S", "g1", "g2", "Cout"},
    "logic/counter": {"E", "Q0", "Q1", "Q2", "g1", "g2", "clk"},
    "logic/shift-register": {"S", "Q0", "Q1", "Q2", "Q3", "clk"},
    "logic/detector": {"X", "Q0", "Q1", "Z", "g1", "g2", "g3", "clk"},
    "sfg/two-loops": {"R", "x1", "x2", "x3", "x4", "x5", "C", "R-x1", "x1-x2", "x2-x3",
                      "x3-x4", "x4-x5", "x5-C", "x2-x1", "x4-x3", "x5-x1"},
    "sfg/canonical-form": {"U", "v", "x2", "x1", "Y", "U-v", "v-x2", "x2-x1", "x1-Y",
                           "x2-Y", "x2-v", "x1-v"},
    "filter/fir": {"x", "y", "d1", "d2", "b0", "b1", "b2", "s1", "s2"},
    "filter/biquad": {"x", "y", "d1", "d2", "a1", "a2", "b0", "b1", "b2", "s1", "s2", "s3",
                      "s4"},
    "filter/resonator": {"x", "y", "d1", "d2", "a1", "a2", "b0", "b2", "s1", "s2", "s3"},
    "filter/direct1": {"x", "y", "dx1", "dy1", "b0", "b1", "a1", "s1", "s2"},
    "graph/ladder": {"0", "1", "2", "3", "V1", "R1", "C1", "R2", "L1"},
    "graph/bridge": {"0", "1", "2", "3", "V1", "R1", "R2", "R3", "R4", "R5"},
    "graph/parallel": {"0", "1", "2", "3", "V1", "R1", "C1", "R2", "L1", "R3", "C2"},
    "band/pn-junction": {"Ec", "Ev", "Ei", "EFn", "EFp", "xp", "xn", "rho", "field", "phi"},
    "band/n-type": {"Ec", "Ev", "Ei", "EF"},
    "smith/stub-match": {"ZL", "d", "B", "vswr", "g1"},
    "smith/l-network": {"ZL", "L1", "C1", "g1"},
    "smith/quarter-wave": {"ZL", "T", "vswr"},
    "field/damped-oscillator": {"streamlines", "A", "eq1"},
    "field/pendulum": {"streamlines", "nullclines", *(f"eq{k}" for k in range(1, 6))},
    "field/rotation": {"arrows", "eq1"},
    "field/dipole": {"Q1", "Q2", "lines", "equipotentials"},
    "field/two-wires": {"I1", "I2", "lines"},
    "geo3d/components": {"axes", "e_x", "e_y", "e_z", "a"},
    "geo3d/cross-product": {"a", "b", "n", "A", "phi"},
    "geo3d/plane-distance": {"P0", "Q", "F", "E", "n0", "r", "foot", "d"},
    "geo3d/spherical": {"axes", "P"},
    "geo3d/control-volume": {"V", "wire", "E", "n"},
    "blockdiagram/control-loop": {"r", "e", "C", "u", "G", "y", "H"},
    "blockdiagram/cascade": {"w", "e1", "C1", "e2", "C2", "G1", "x", "s", "z", "G2", "y"},
    "blockdiagram/pid": {"e", "P", "I", "D", "s", "u"},
    "blockdiagram/am": {"x", "m1", "s", "ch", "m2", "lp", "y", "c1", "c2"},
    "code/blink": {f"L{n}" for n in range(1, 16)},
    "code/counter": {f"L{n}" for n in range(1, 20)},
    "numberline/inequality": {"A", "B", "S"},
    "numberline/interval": {"D", "x0"},
    "blockdiagram/bypass": {"A", "H", "V", "s", "W"},
    "plot/histogram": {"h", "p"},
    "plot/cdf": {"F0", "F1", "F2", "a0", "a1", "b0", "b1"},
    "plot/support": {"p00", "p10", "p01", "p11"},
    "plot/area": {"fX"},
    "markov/buffer": {"0", "1", "2", "L", "0-0", "0-1", "1-0", "1-1", "1-2", "2-1", "2-2",
                      "2-L", "L-2", "L-L"},
    "markov/matrix": {"0", "1", "2", "0-0", "0-1", "1-0", "1-1", "1-2", "2-1", "2-2"},
    "plot/realizations": {"r1", "r2"},
    "geo2d/charges": {"q1", "q2", "q3", "q4", "q5", "x", "y", "a1", "a2"},
    "geo2d/interface": {"G", "B1", "B2", "n", "m1", "m2", "xyz"},
    "geo2d/wire": {"w", "c", "O", "alpha", "r"},
    "venn/disjoint": {"A", "B", "C", "universe"},
    "venn/shaded": {"A", "B", "C", "shade", "universe"},
    "fsm/sequence-detector": {"S0", "S1", "S2", "S0-S0", "S0-S1", "S1-S1", "S1-S2", "S2-S0",
                              "S2-S1"},
    "fsm/traffic-light": {"R", "RY", "G", "Y", "R-RY", "RY-G", "G-Y", "Y-R"},
    "fsm/counter": {"00", "01", "10", "11", "00-11", "00-01", "01-00", "01-10", "10-01", "10-11",
                    "11-10", "11-00"},
    "circuit/rc-lowpass": {"V1", "R1", "C1"},
    "circuit/common-emitter": {"Q1", "RC", "R1", "R2", "RE", "CE", "Cin", "Cout", "Pin", "Pout"},
    "circuit/small-signal": {"P1", "Rbe", "G1", "Rce", "P2"},
    "tikz/unit-circle": {"P", "cos", "sin"},
    "pinout/ne555": {"GND", "TRIG", "OUT", "RESET", "CONT", "THRES", "DISCH", "VCC"},
    "pinout/raspberry-pi-pico": {*(f"GP{i}" for i in (*range(23), 26, 27, 28)),
                                 *(f"GND{i}" for i in (3, 8, 13, 18, 23, 28, 38)), "AGND",
                                 "VBUS", "VSYS", "3V3_EN", "3V3", "ADC_VREF", "RUN"},
    "pcb/blinker": {"U1", "R1", "R2", "R3", "C1", "C2", "D1", "J1",
                    *(f"U1.{n}" for n in range(1, 9)), "J1.1", "J1.2",
                    *(f"{r}.{n}" for r in ("R1", "R2", "R3", "C1", "C2", "D1") for n in (1, 2)),
                    "VCC", "GND", "DIS", "THR", "OUT", "LED"},
    "pcb/decoupling": {"U1", "C1", "C2", "R1", "R2", *(f"U1.{n}" for n in range(1, 9)),
                       *(f"{r}.{n}" for r in ("R1", "R2", "C1", "C2") for n in (1, 2)),
                       "VCC", "GND", "DIS", "THR", "OUT"},
    "pinout/esp32-c3-supermini": {"5V", "GND", "3V3", *(f"GPIO{i}" for i in
                                                        (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 21))},
}


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: f"{p.parts[-3]}/{p.stem}")
async def test_example(path, env):
    kind, spec = load(path)
    component = COMPONENTS[kind](replace(env, files=path.parent))  # files next to the example
    spec = component.normalize({k: v for k, v in spec.items() if k != "id"})
    rendered = await component.render(spec, Theme())
    svg = await component.static_svg(spec, Theme())
    ids = set(re.findall(r"data-napkin-id='([^']+)'", svg))
    key = f"{kind}/{path.stem}"
    assert ids == EXPECTED_IDS[key]
    assert set(rendered.info) >= ids - {"tau"} or kind in ("plot", "bode")
    golden = GOLDEN / f"{kind}-{path.stem}.svg"
    if os.environ.get("NAPKIN_UPDATE_GOLDEN") or not golden.exists():
        golden.write_text(svg)
    assert normalize_svg(svg) == normalize_svg(golden.read_text())


def test_svg_glyphs_sorted_whatever_order_dvisvgm_wrote():
    """Builds of dvisvgm order the fonts differently; the goldens hold on any of them."""
    raw = ("<?xml version='1.0'?>\n<svg>\n<defs>\n<path id='g2-49' d='M1'/>\n<clipPath id='c'/>\n"
           "<path id='g1-97' d='M2'/>\n<path id='g1-66' d='M3'/>\n</defs>\n<use xlink:href='#g1-66'/>\n</svg>")
    assert _postprocess(raw, "n1") == (
        "<svg>\n<defs>\n<path id='n1-g1-66' d='M3'/>\n<clipPath id='n1-c'/>\n<path id='n1-g1-97' d='M2'/>\n"
        "<path id='n1-g2-49' d='M1'/>\n</defs>\n<use xlink:href='#n1-g1-66'/>\n</svg>\n")


async def test_math_rejects_unbalanced_and_unknown_labels(env):
    math = COMPONENTS["math"](env)
    with pytest.raises(SpecError, match="unclosed"):
        math.normalize({"tex": "\\frac{a}{b"})
    with pytest.raises(SpecError, match="labels.x: no \\\\htmlId"):
        math.normalize({"tex": "a", "labels": {"x": "y"}})


async def test_plot_canonical_form_and_layout(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["t", 0, "5ms"], "params": {"U0": "5V", "tau": ["1ms", "0.1ms", "2ms"]},
                           "y": {"unit": "V"}, "f": {"u": "U0*(1-exp(-t/tau))"}})
    assert spec["x"] == {"var": "t", "min": 0, "max": "5ms"}
    assert spec["params"]["tau"] == {"value": "1ms", "min": "0.1ms", "max": "2ms"}
    data = (await plot.render(spec, Theme())).data
    assert data["x"]["scale"] == 1e-3 and data["x"]["label"] == r"t \;/\; \mathrm{m}\mathrm{s}"
    assert data["panels"][0]["y"]["label"] == r"\mathrm{V}"
    assert data["params"][1] == {"name": "tau", "value": 1e-3, "min": 1e-4, "max": 2e-3,
                                 "step": None, "unit": "s", "label": "\\tau"}


async def test_plot_semantic_errors(env):
    plot = COMPONENTS["plot"](env)
    with pytest.raises(SpecError, match="params.tau: value 5ms is outside"):
        plot.normalize({"x": ["t", 0, 1], "params": {"tau": ["5ms", "1ms", "2ms"]},
                        "f": {"y": "t"}})
    with pytest.raises(SpecError, match="f.y: column 7: unknown name `tauu`"):
        plot.normalize({"x": ["t", 0, 1], "params": {"tau": 1}, "f": {"y": "t/2 + tauu"}})
    with pytest.raises(SpecError, match="x: min must be below max"):
        plot.normalize({"x": ["t", 1, 0], "f": {"y": "t"}})


async def test_plot_slider_and_probe(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["t", 0, "5ms"], "params": {"tau": ["1ms", "0.1ms", "2ms"]},
                           "y": {"unit": "V"}, "f": {"u": "1 - exp(-t/tau)"}})
    moved = plot.set_param(spec, "tau", 0.0015)
    assert moved["params"]["tau"]["value"] == "1.5ms"
    assert plot.set_param(spec, "tau", 1.0)["params"]["tau"]["value"] == "2ms"  # clamped
    assert plot.probe(spec, "u", 0.001) == "t=1ms: u=632mV"


async def test_plot_ticks_at_params_carry_their_expression(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": {"var": "x", "min": 0, "max": 5, "ticks": [2, "pi/2", "tau"]},
                           "params": {"tau": [1, 0.1, 2]}, "f": {"u": "exp(-x/tau)"}})
    ticks = (await plot.render(spec, Theme())).data["x"]["ticks"]
    assert ticks == [[2, "2"], [pytest.approx(math.pi / 2), "\\frac{\\pi}{2}"],
                     [1, "\\tau", "tau"]]  # only the param's tick follows the slider
    assert "xtick={2,1.5708,1}" in plot.tex(spec, Theme())


async def test_plot_panel_size_and_line_label_position(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["t", 0, 1], "panels": [
        {"f": {"a": "t"}},
        {"y": {"size": 2}, "f": {"b": "t"}, "lines": {"T": {"x": 0.5, "label": "T", "pos": 0.1}}}]})
    tex = plot.tex(spec, Theme())
    assert "height=4.2cm" in tex and "height=8.4cm" in tex
    data = (await plot.render(spec, Theme())).data
    assert [p["y"]["size"] for p in data["panels"]] == [1, 2]
    assert data["panels"][1]["lines"][0]["pos"] == 0.1


async def test_circuit_errors_name_the_line(env):
    circuit = COMPONENTS["circuit"](env)
    with pytest.raises(SpecError, match="netlist line 2: Unknown component X1"):
        circuit.normalize({"netlist": "R1 1 2 1k; right\nX1 2 0"})
    with pytest.raises(SpecError, match="netlist line 1: unknown hint `rihgt`; did you mean `right`"):
        circuit.normalize({"netlist": "R1 1 2 1k; rihgt"})
    with pytest.raises(SpecError, match="horizontal layout is contradictory"):
        circuit.normalize({"netlist": "R1 1 2; right\nR2 2 1; right"})
    with pytest.raises(SpecError, match="notes.R9: no part `R9`"):
        circuit.normalize({"netlist": "R1 1 2; right", "notes": {"R9": "x"}})
    # A transistor fixes its base 0.55 from the collector-emitter line; a wire that
    # contradicts it used to send Lcapy's layout into an endless loop.
    with pytest.raises(SpecError, match=r"netlist line 4: `W 0_1 0_2; right` must be 0.55 "
                                        r"long here.*`right=0.55`"):
        circuit.normalize({"netlist": "Q1 c b e npn; right\nR1 b 0_1; down\nR2 e 0_2; down\n"
                                      "W 0_1 0_2; right\nR3 c 0_3; down\nW 0_2 0_3; right"})
    with pytest.raises(SpecError, match="netlist line 1: the value `r_{be}` is not an expression"):
        circuit.tex(circuit.normalize({"netlist": "R1 1 0 r_{be}; down"}), Theme())


def test_circuit_layout_cycles_stop():
    """Lcapy follows `next` pointers until they end; a cycle of two must stop."""
    from napkin.components.circuit import lcapy_schematic

    lcapy_schematic()  # installs the guard
    from lcapy.schemgraph import Graph

    class Node:
        next = None

    class Edge:
        def __init__(self, to):
            self.to_gnode = to

    a, b = Node(), Node()
    a.next, b.next = Edge(b), Edge(a)
    graph = Graph.__new__(Graph)
    graph.name = "horizontal"
    with pytest.raises(ValueError, match="horizontal graph has a loop"):
        graph.makepath(a)


async def test_circuit_arrows_follow_din_with_iec_symbols(env):
    """+ is at a part's first node. DIN arrows point from + to −, so a source,
    which Lcapy draws from its second node, gets its arrow turned (`v<`)."""
    circuit = COMPONENTS["circuit"](env)
    spec = circuit.normalize({"netlist": "V1 1 0_1; down, v=$u$, i=$i$\nR1 1 2; right, v=$u_R$\n"
                                         "E1 2 0 1 0 2; down\nW 0_1 0; right"})
    iec = circuit.tex(spec, Theme())
    assert "voltage dir=EF" in iec and "v_<=$u$" in iec and "i=$i$" in iec
    assert "v_=$u_R$" in iec or "v^=$u_R$" in iec
    assert "european controlled voltage source" in iec
    ieee = circuit.tex(spec, Theme(symbols="ieee"))
    assert "voltage dir=RP" in ieee and "<=$u$" not in ieee
    assert "american controlled voltage source" in ieee


async def test_circuit_info_and_labels(env):
    circuit = COMPONENTS["circuit"](env)
    spec = circuit.normalize({"netlist": "V1 1 0 5; down\nR1 1 2 4.7k; right\nC1 2 0_2 100n; down\n"
                                         "W 0 0_2; right", "notes": {"R1": "limits current"}})
    rendered = await circuit.render(spec, Theme())
    assert rendered.info["R1"].summary == "resistor, 4.7kΩ, nodes 1–2, limits current"
    assert rendered.info["C1"].summary.startswith("capacitor, 100nF")
    body = circuit.tex(spec, Theme())
    assert "R_{1} = 4.7\\,\\mathrm{k}\\Omega" in body
    assert "american" not in body and "american" in circuit.tex(spec, Theme(symbols="ieee"))


async def test_pinout_unknown_part_and_pin(env):
    pinout = COMPONENTS["pinout"](env)
    with pytest.raises(SpecError, match="did you mean `esp32-c3-supermini`"):
        pinout.normalize({"part": "esp32c3-supermini"})
    with pytest.raises(SpecError, match="no pin `GPIO11`"):
        pinout.normalize({"part": "esp32-c3-supermini", "highlight": ["GPIO11"]})


async def test_pinout_strapping_info(env):
    pinout = COMPONENTS["pinout"](env)
    info = pinout.info(env.parts.get("esp32-c3-supermini"))
    assert "strapping" in info["GPIO9"].summary and "BOOT" in info["GPIO9"].summary
    assert any("Table 3-3" in line for line in info["GPIO9"].lines)
    assert {r["label"] for r in info["GPIO9"].refs} >= {"ds", "sch"}
    assert "not 5 V tolerant" in " ".join(info["GPIO3"].lines)
    assert not any("5 V tolerant" in line for line in info["5V"].lines)


async def test_pinout_numbers_and_datasheet_names(env):
    pinout = COMPONENTS["pinout"](env)
    timer = pinout.info(env.parts.get("ne555"))
    assert (timer["TRIG"].title, timer["THRES"].title) == ("TRIG (pin 2)", "THRES (pin 6)")
    pico = pinout.info(env.parts.get("raspberry-pi-pico"))
    assert [pico[p].title for p in ("VBUS", "GP16", "GND13")] == [
        "VBUS (pin 40)", "GP16 (pin 21)", "GND (pin 13)"]
    opamp = env.parts.get("lm358")
    assert pinout.info(opamp)["IN1N"].title == "IN1− (pin 2)"
    tex = pinout.tex({"part": "lm358"}, Theme())
    assert r"\napkinbegin{IN1N}" in tex and r"IN1\textminus{}" in tex


async def test_plot_panels_stems_impulses_and_log_axes(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["n", -2, 5], "params": {"a": [0.5, 0.1, 0.9]}, "panels": [
        {"f": {"x": {"expr": "a^n*step(n)", "stem": True}}},
        {"y": {"min": 0, "max": 1}, "impulses": {"d": [1, "a"]}}]})
    data = (await plot.render(spec, Theme())).data
    assert [len(p["f"]) for p in data["panels"]] == [1, 0]
    assert data["panels"][1]["impulses"][0]["label"] == "(a)"
    assert plot.probe(spec, "x", 1.2) == "n=1: x=0.5"  # the nearest sample
    log = plot.normalize({"x": {"var": "f", "min": "10Hz", "max": "1MHz", "log": True},
                          "f": {"g": "1/f"}})
    data = (await plot.render(log, Theme())).data
    assert data["x"]["ticks"][0] == [10.0, "10^{1}"] and data["x"]["scale"] == 1


async def test_plot_arrows_arcs_and_equal_aspect(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({
        "x": ["x", -1, 2], "y": {"min": -1, "max": 2}, "aspect": "equal", "f": {"g": "x"},
        "params": {"a": [3, -3, 3]},
        "lines": {"v": {"from": [0, 0], "to": [1, 1], "style": "arrow", "color": 1,
                        "side": "right", "label": "v"}},
        "arcs": {"phi": {"at": [0, 0], "r": 0.5, "from": 0, "to": "a", "label": "\\phi"}}})
    data = (await plot.render(spec, Theme())).data
    assert data["aspect"] == "equal" and not data["panels"][0]["y"]["auto"]
    assert data["panels"][0]["lines"][0]["color"] == Theme().color(1)
    arc_data = data["panels"][0]["arcs"][0]
    assert (arc_data["r"], arc_data["to"], arc_data["label"]) == ("0.5", "a", "\\phi")
    assert (await plot.render(spec, Theme())).info["phi"].summary == "angle 172°"
    tex = plot.tex(spec, Theme())
    assert "axis equal image" in tex and "auto, swap" in tex and "Stealth[length=2.6mm]" in tex
    arc = build_model(spec).panels[0].arcs[0]
    pts = arc.points({"a": 3.5}, samples=4)  # past pi: the short way, clockwise
    assert pts[0] == pytest.approx([0.5, 0]) and pts[-1] == pytest.approx(
        [0.5 * math.cos(3.5), 0.5 * math.sin(3.5)])
    assert pts[2][1] < 0


@pytest.mark.parametrize("spec,message", [
    ({"x": ["x", 1, 2], "aspect": "equal", "y": {"log": True}, "f": {"g": "x"}},
     "aspect: aspect: equal needs linear axes"),
    ({"x": ["n", 0, 9], "params": {"T": [1, 0.5, 2]}, "f": {"x": {"expr": "n", "stem": "T"}}},
     "f.x.stem: the spacing may not depend on a slider"),
    ({"x": ["n", 0, 9999], "f": {"x": {"expr": "n", "stem": True}}}, "10000 samples in view"),
    ({"x": {"var": "f", "min": 0, "max": 10, "log": True}, "f": {"g": "f"}},
     "x.min: a log axis needs min above 0"),
    ({"x": ["t", 0, 1], "y": {"log": True}, "impulses": {"d": [0.5, 1]}},
     "impulses need a linear y axis"),
    ({"x": ["t", 0, 1], "f": {"a": "t"}, "panels": [{"f": {"b": "t"}}]},
     "f: `f` goes into each panel"),
    ({"x": ["t", 0, 1], "panels": [{"f": {"a": "t"}}, {"f": {"a": "t"}}]},
     "`a` names two things"),
    ({"x": ["t", 0, 1], "f": {"a": {"expr": "t", "fill": "b"}}},
     "f.a.fill: `b` is not another curve of this panel"),
    ({"x": ["n", 0, 9], "f": {"a": {"expr": "n", "stem": True, "fill": True}}},
     "f.a.fill: `fill` shades the area under a continuous curve"),
])
async def test_plot_new_feature_errors(env, spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["plot"](env).normalize(spec)


async def test_plot_fill_shades_down_to_zero_over_a_span_or_between_curves(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["x", -2, 2], "f": {
        "top": {"expr": "x/2 + 2", "domain": [0, 1], "fill": True},
        "bell": {"expr": "exp(-x^2)", "fill": [-1, 1]},
        "low": {"expr": "x/4", "fill": "bell"}}})
    model = build_model(spec)
    top, bell, low = model.panels[0].curves
    (x, upper, lower), = model.fill_area(top, model.panels[0].curves)
    assert (x[0], x[-1]) == (0, 1) and upper[-1] == pytest.approx(2.5) and not lower.any()
    (x, _, _), = model.fill_area(bell, model.panels[0].curves)
    assert (x[0], x[-1]) == (-1, 1)
    (x, upper, lower), = model.fill_area(low, model.panels[0].curves)
    assert (x[0], x[-1]) == (-2, 2) and lower[0] == pytest.approx(math.exp(-4))
    assert plot.tex(spec, Theme()).count("pattern=north east lines") == 3
    data = (await plot.render(spec, Theme())).data
    fills = [c.get("fill") for c in data["panels"][0]["f"]]
    assert fills[0] is True and [float(v) for v in fills[1]] == [-1, 1] and fills[2] == "bell"


def test_large_whole_tick_numbers_print_in_full():
    from napkin.units import format_number_tex
    assert format_number_tex(10000) == "10000"
    assert format_number_tex(0.25) == "0.25"
    assert format_number_tex(1.5e7) == "1.5\\cdot 10^{7}"


async def test_plot_curves_labelled_empty_stay_out_of_the_legend(env):
    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["y", -1, 6], "f": {
        "minus": {"expr": "y", "label": "f_1"},
        "low": {"expr": "0", "domain": [-1, 3], "label": ""},
        "plus": {"expr": "0.5", "domain": [3, 5], "label": "f_2"}}})
    tex = plot.tex(spec, Theme())
    assert tex.count("forget plot") == 1 and tex.count("\\addlegendentry") == 2
    alone = plot.normalize({"x": ["y", 0, 1], "f": {"a": "y", "b": {"expr": "0", "label": ""}}})
    assert "\\addlegendentry" not in plot.tex(alone, Theme())  # one named curve: no legend
