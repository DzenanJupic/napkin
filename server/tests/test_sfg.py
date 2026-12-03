"""sfg: layout and Mason's gain formula."""

import re

import pytest

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.sfg import MAX_LOOPS, Graph
from napkin.theme import Theme

TWO_LOOPS = {"R -> x1": 1, "x1 -> x2": "G1", "x2 -> x3": "G2", "x3 -> x4": "G3",
             "x4 -> C": 1, "x2 -> x1": "-H1", "x4 -> x3": "-H2", "x4 -> x1": "-H3"}


def test_mason_counts_non_touching_loops():
    info = Graph({"branches": TWO_LOOPS}).info()
    c = info["C"]
    assert c.summary == ("output C: C/R = (G1*G2*G3)/(1 + G1*H1 + G3*H2 + G1*G2*G3*H3 + "
                         "G1*G3*H1*H2) (Mason)")
    assert c.lines[0] == "P1 = G1*G2*G3 (R → x1 → x2 → x3 → x4 → C), Δ1 = 1"
    assert c.lines[1:4] == ["L1 = -G1*H1 (x1 → x2 → x1)", "L2 = -G1*G2*G3*H3 (x1 → x2 → x3 → "
                            "x4 → x1)", "L3 = -G3*H2 (x3 → x4 → x3)"]
    assert info["x3"].summary.startswith("node x3: x3/R = (G1*G2)/(1 + ")
    assert info["x2-x1"].summary == "branch x2 → x1: gain -H1; in loop L1"
    assert info["R"].summary == "input R"


def test_mason_with_a_touching_path_and_numbers():
    g = Graph({"branches": {"u -> a": 2, "a -> b": 3, "b -> a": -0.5, "u -> b": 1}})
    y = g.info()["b"]
    # P1 = 6 and P2 = 1 both touch the loop (gain −1.5): (6 + 1)/(1 + 1.5)
    assert y.summary == "output b: b/u = 2.8 (Mason)"
    assert y.lines[:2] == ["P1 = 6 (u → a → b), Δ1 = 1", "P2 = 1 (u → b), Δ2 = 1"]


def test_layout_lines_up_forward_branches():
    g = Graph({"branches": {"x1 -> x2": "a", "x2 -> x2": "-b", "x2 -> x3": 2,
                            "x3 -> x2": 0.5, "x1 -> x3": "c", "x3 -> x1": "d"}})
    assert g.order == ["x1", "x2", "x3"]
    sides = {b.id: g.side(b) for b in g.branches.values()}
    assert sides == {"x1-x2": 0, "x2-x2": 2, "x2-x3": 0, "x3-x2": -1, "x1-x3": 1, "x3-x1": -1}
    assert g.levels["x2", "x2"] == 1 and g.levels["x1", "x3"] == 2  # the arc clears the loop
    assert g.levels["x3", "x2"] == 1 and g.levels["x3", "x1"] == 2  # nested below
    assert g.label_side("x2") == "below left"  # a loop on top, an arc leaving below to the right
    assert g.label_side("x1") == "below left" or g.label_side("x1").startswith("above")


def test_highlight_and_ids_in_tex():
    g = Graph({"branches": TWO_LOOPS, "highlight": ["x3 -> x4 -> x3"], "labels": {"R": "R(s)"}})
    tex = g.tex(Theme())
    assert "napkin id=x4-x3" in tex and "napkin id=R}" not in tex and "napkin id=R]" in tex
    assert tex.count("lit") == 3  # the style and two branches
    assert "$R(s)$" in tex


def test_mason_is_skipped_for_tangles():
    names = [f"n{k}" for k in range(6)]
    branches = {f"{a} -> {b}": 1 for a in names for b in names if a != b}
    g = Graph({"branches": {"u -> n0": 1, **branches}})
    assert g.loops() is None and len(branches) > MAX_LOOPS
    assert g.info()["n5"].summary == "node n5"


@pytest.mark.parametrize(("spec", "message"), [
    ({"branches": {"x1 - x2": 1}}, "branches: write a branch as `x1 -> x2`"),
    ({"branches": {"a -> b": 1, "a->b": 2}}, "branches.a->b: `a -> b` twice"),
    ({"branches": {"a -> b": "G +"}}, "branches.a -> b: column"),
    ({"branches": {"a -> b": 1}, "labels": {"c": "c"}}, "labels.c: `c` is not a node"),
    ({"branches": {"a -> b": 1}, "highlight": ["a -> b -> a"]}, "highlight[0]: no branch `b -> a`"),
])
def test_errors_name_the_field(env, spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["sfg"](env).normalize(spec)
