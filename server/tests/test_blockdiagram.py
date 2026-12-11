"""blockdiagram: paths, signals, loops, layout and errors."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.blockdiagram import Diagram
from napkin.paths import components_dir
from napkin.theme import Theme

LOOP = {"blocks": {"e": {"sum": "+-"}, "G": "G(s)"}, "paths": ["r -> e -> G -> y", "y -> e"]}


def example(name: str) -> dict:
    spec = yaml.safe_load(Path(components_dir() / "blockdiagram" / "examples" / f"{name}.yaml")
                          .read_text())
    spec.pop("kind")
    return spec


def test_signals_are_inputs_outputs_or_wire_names():
    d = Diagram(example("control-loop"))
    assert d.signals == ["r", "u", "y"]
    assert d.nodes["r"].kind == "input" and "u" not in d.nodes and "y" not in d.nodes
    assert d.nets["C"].name == "u" and d.nets["G"].name == "y" and d.nets["G"].output
    assert d.edges == [("r", "e"), ("e", "C"), ("C", "G"), ("G", "H"), ("H", "e")]
    assert d.labels["r"] == "r"


def test_loops_close_with_back_edges_and_feedback_runs_below():
    d = Diagram(example("control-loop"))
    assert d.back == [("H", "e")]
    assert d.nodes["H"].feedback and d.nodes["H"].row == 1
    assert [d.nodes[n].col for n in ("e", "C", "G", "H")] == [0, 1, 2, 1]
    assert all(d.nodes[n].row == 0 for n in d.main if d.nodes[n].kind != "input")


def test_nested_loops_stack_inner_first():
    d = Diagram(example("cascade"))
    inner, outer = d.feedback
    assert inner.bare == ("G1", "e2") and inner.row == 1
    assert outer.bare == ("G2", "e1") and outer.row == 2
    assert d.side[("z", "s")] == "north" and d.side[("G1", "e2")] == "south"


def test_parallel_branches_go_above_and_below():
    d = Diagram(example("pid"))
    assert (d.nodes["I"].row, d.nodes["D"].row) == (-1, 1)
    assert d.nodes["I"].col == d.nodes["P"].col == 0 and d.nodes["s"].col == 1
    assert d.side[("I", "s")] == "north" and d.side[("D", "s")] == "south"


def test_a_second_input_chain_enters_from_the_left_and_carriers_dodge_it():
    d = Diagram({"blocks": {"M1": "mul", "M2": "mul", "S": "sum"},
                 "paths": ["x1 -> M1 -> y1 -> S -> z", "s1 -> M1", "x2 -> M2 -> y2 -> S",
                           "s2 -> M2"]})
    assert d.nodes["M2"].row == -1 and d.nodes["M2"].col == d.nodes["M1"].col
    assert d.side[("x2", "M2")] == "west" and d.side[("s2", "M2")] == "north"
    assert d.side[("s1", "M1")] == "south"  # M2 sits right above M1


def test_a_feedback_path_stretches_the_main_line_to_fit():
    d = Diagram({"blocks": {"e": {"sum": "+-"}, "G": "G", "H1": "H_1", "H2": "H_2"},
                 "paths": ["r -> e -> G -> y", "y -> H1 -> H2 -> e"]})
    assert [d.nodes[n].col for n in ("e", "G", "H1", "H2")] == [0, 3, 2, 1]


def test_a_branch_below_only_where_no_feedback_runs():
    d = Diagram({"blocks": {"e": {"sum": "+-"}, "C": "C", "s": "sum", "G": "G", "F": "F",
                            "F2": "F_2"},
                 "paths": ["r -> e -> C -> s -> G -> y", "r -> F -> s", "r -> F2 -> s",
                           "y -> e"]})
    assert d.nodes["F"].row < 0 and d.nodes["F2"].row < 0


def test_a_bare_wire_past_main_line_blocks_runs_in_a_row_of_its_own():
    d = Diagram(example("bypass"))  # W = H(A) - A
    assert d.bypass[("A", "s")].row == 1 and d.side[("A", "s")] == "south"
    assert "-| (b-s)" in d.tex() and "(fb-1)" in d.tex()
    d = Diagram({"blocks": {"e": {"sum": "+-"}, "C": "C", "s": "sum", "G": "G"},
                 "paths": ["r -> e -> C -> s -> G -> y", "r -> s", "y -> e"]})
    assert d.bypass[("r", "s")].row == -1  # above: the feedback runs below
    assert d.side[("r", "s")] == "north"


def test_info():
    d = Diagram(example("control-loop"))
    info = d.info()
    assert info["e"].summary == "sum e = r - H"
    assert info["G"].summary == "block G = \\frac{1}{s(1 + sT)}: u → y"
    assert info["H"].summary == "block H = \\frac{1}{1 + sT_m}: y → H, feedback"
    assert info["y"].summary == "output y from G → H"
    assert info["u"].summary == "signal u from C → G"
    assert info["r"].summary == "input r → e"
    assert Diagram(example("am")).info()["m1"].summary == "product m1 = x · c1"


def test_tex():
    tex = COMPONENTS["blockdiagram"](None).tex(example("control-loop"), Theme())
    assert "\\matrix (napkin-m)" in tex and "napkin id=G" in tex
    assert "\\fill (t-G-0) circle" in tex  # the take-off to the sensor
    assert "(t-G-0) |- (b-H)" in tex and "(b-H.west) -| (b-e)" in tex
    assert "{$-$}" in tex and "node[left] {$r$}" in tex


def test_a_mul_given_one_input_twice_squares_it():
    spec = {"blocks": {"M": "mul", "S": "S"}, "paths": ["x -> M -> q -> S -> y", "x -> M"]}
    d = Diagram(spec)
    assert d.nodes["M"].inputs == ["x"] and d.nodes["M"].square == "x"
    assert d.info()["M"].summary == "product M = x · x"
    tex = COMPONENTS["blockdiagram"](None).tex(spec, Theme())
    assert "($(b-M.west) + (-4.5mm, 0.0mm)$) -- ++(0mm, -6mm) -| (b-M.south)" in tex
    assert "\\fill ($(b-M.west) + (-4.5mm, 0.0mm)$) circle" in tex


@pytest.mark.parametrize("spec,message", [
    ({"blocks": {"G": "G"}, "paths": ["r - G"]}, "paths.0: expected names joined by ->"),
    ({"blocks": {"G": "G"}, "paths": ["G"]}, "paths.0: expected names joined by ->"),
    ({"blocks": {"G": "G"}, "paths": ["r -> x -> G"]}, "`r -> x`: two signals in a row"),
    ({"blocks": {"G": "G", "H": "H"}, "paths": ["r -> G -> y", "r -> H -> y"]},
     "paths.1: `y` has two sources (G and H); add a sum"),
    ({"blocks": {"G": "G"}, "paths": ["r -> G -> y", "G -> z"]},
     "`G` drives both `y` and `z`"),
    ({"blocks": {"G": "G", "H": "H"}, "paths": ["r -> G", "z -> H -> G"]},
     "blocks.G: `G` has 2 inputs (r, H); only a sum or mul takes more"),
    ({"blocks": {"e": {"sum": "+-+"}, "G": "G"}, "paths": ["r -> e -> G -> y", "y -> e"]},
     "blocks.e.sum: 3 signs for 2 inputs (r, y), in the order they appear in `paths`"),
    ({"blocks": {"e": {"sum": "+x"}, "G": "G"}, "paths": ["r -> e -> G"]},
     "blocks.e.sum: signs are + and -"),
    ({"blocks": {"G": "G", "H": "H"}, "paths": ["r -> G -> y"]}, "blocks.H: `H` is in no path"),
    ({"blocks": {"s": "sum"}, "paths": ["r -> s -> s"]}, "`s` feeds itself"),
    ({"blocks": {"G": "G", "H": "H"}, "paths": ["r -> G -> y", "x -> H -> z"]},
     "paths: `H` is not connected to the first path"),
    ({**LOOP, "labels": {"q": "q"}}, "labels.q: `q` is not a signal (signals: r, y)"),
    ({"blocks": {"M": "mul"}, "paths": ["x -> M -> y", "x -> M", "x -> M"]},
     "paths.2: `M` takes `x` twice already; a mul squares, it does not cube"),
])
def test_errors(spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["blockdiagram"](None).normalize(spec)


def test_a_group_frames_its_blocks_with_a_label_on_top():
    spec = {"blocks": {"H1": "h_1(t)", "H2": "h_2(t)", "s": "sum", "H3": "h_3(t)"},
            "paths": ["x -> H1 -> s -> r -> H3 -> y", "x -> H2 -> s"],
            "groups": {"h": {"blocks": ["H1", "H2", "s"], "label": "h(t)"}}}
    d = Diagram(spec)
    assert d.groups == {"h": (["H1", "H2", "s"], "h(t)")}
    assert d.info()["h"].summary == "group h(t): H1, H2, s"
    frame = next(line for line in d.tex().splitlines() if "dashed" in line)
    assert "fit=(b-H1)(b-H2)(b-s)" in frame and "above:$h(t)$" in frame


@pytest.mark.parametrize("groups, path", [
    ({"h": {"blocks": ["H9"]}}, "groups.h.blocks"),
    ({"x": {"blocks": ["H1"]}}, "groups.x"),
])
def test_a_group_holds_blocks_and_has_a_name_of_its_own(groups, path):
    spec = {"blocks": {"H1": "h_1(t)"}, "paths": ["x -> H1 -> y"], "groups": groups}
    with pytest.raises(SpecError) as err:
        Diagram(spec)
    assert err.value.path == path
