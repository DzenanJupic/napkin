"""fsm: state tables, machine kinds, layout and errors."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.fsm import (
    LABEL_CLEAR,
    Machine,
    _curve,
    _label_anchor,
    _ring_order,
    layout,
)
from napkin.paths import components_dir
from napkin.theme import Theme

DETECTOR = {"transitions": {"S0": {0: "S0/0", 1: "S1/0"}, "S1": {0: "S2/0", 1: "S1/0"},
                            "S2": {0: "S0/0", 1: "S1/1"}}}


def example(name: str) -> dict:
    spec = yaml.safe_load(Path(components_dir() / "fsm" / "examples" / f"{name}.yaml").read_text())
    spec.pop("kind")
    return spec


def test_state_names_are_typeset():
    tex = COMPONENTS["fsm"](None).tex({"transitions": {"S0": {0: "idle"}, "idle": {0: "00"},
                                                        "00": {0: "S0"}}}, Theme())
    assert "$S_{0}$" in tex and "$\\mathit{idle}$" in tex and "{$00$}" in tex


def test_machine_kinds():
    assert Machine(DETECTOR).kind == "mealy"
    assert Machine(example("traffic-light")).kind == "moore"
    plain = Machine({"transitions": {"q0": {"a": "q1"}, "q1": {"a": "q0", "b": "q1"}},
                     "accepting": ["q1"]})
    assert plain.kind == "plain" and plain.accepting == {"q1"}


def test_inputs_to_the_same_state_share_one_edge():
    m = Machine({"transitions": {"A": {0: "B", 1: "B"}, "B": None}})
    assert [e.labels for e in m.edges.values()] == [["0", "1"]]
    assert m.row_text("B") == "no transitions"


def test_states_are_ordered_by_reach():
    m = Machine({"transitions": {"X": {0: "X"}, "A": {0: "C"}, "C": {0: "A"}}, "initial": "A"})
    assert m.states == ["A", "C", "X"]


def test_ring_puts_connected_states_side_by_side():
    m = Machine(example("counter"))
    order = _ring_order(m)
    n = len(order)
    assert order[0] == "00"
    assert all(min(abs(order.index(a) - order.index(b)), n - abs(order.index(a) - order.index(b)))
               == 1 for a, b in m.edges)


def test_bends():
    m = Machine(example("counter"))
    layout(m, {})
    assert all(e.bend == 15 for e in m.edges.values())  # every edge has its reverse
    m = Machine(example("traffic-light"))
    layout(m, {})
    assert all(e.bend == 0 for e in m.edges.values())


def test_a_row_bends_edges_around_states_and_labels():
    m = Machine(DETECTOR)
    lay = layout(m, {"layout": "row"})
    assert lay.pos["S2"] == 2 * lay.pos["S1"]
    back, pair = m.edges[("S2", "S0")], m.edges[("S2", "S1")]
    assert back.bend >= 30 and pair.bend == 15
    label = _label_anchor(lay.pos["S2"], lay.pos["S1"], pair.bend, lay.sides[("S2", "S1")])
    assert min(abs(q - label) for q in _curve(lay.pos["S2"], lay.pos["S0"], back.bend, 32)) \
        >= LABEL_CLEAR


def test_loops_and_the_initial_arrow_keep_clear_of_edges():
    m = Machine(DETECTOR)
    lay = layout(m, {"layout": "row"})
    assert lay.initial == "left"
    assert lay.loops["S0"] == 90 and lay.loops["S1"] == 90  # the edges leave sideways
    lay = layout(Machine({"transitions": {"A": {0: "B"}, "B": {0: "A"}}}), {
        "at": {"A": [1, 0], "B": [0, 0]}})
    assert lay.initial != "left"  # B is on A's left


def test_info():
    fsm = COMPONENTS["fsm"](None)
    info = fsm.info(fsm.normalize(DETECTOR))
    assert info["S0"].summary == "initial state S0: 0 → S0/0, 1 → S1/0"
    assert info["S2-S1"].summary == "S2 → S1 on 1/1"
    info = fsm.info(example("traffic-light"))
    assert info["G"].summary == "state G, output 001: t → Y"


def test_tex():
    fsm = COMPONENTS["fsm"](None)
    tex = fsm.tex(example("traffic-light") | {"active": "G"}, Theme())
    assert "circle split" in tex and "\\nodepart{lower} $001$" in tex
    assert "fill=napkinaccent!25" in tex and "napkin id=R-RY" in tex
    tex = fsm.tex({"transitions": {"q0": {"a": "q0"}}, "accepting": ["q0"]}, Theme())
    assert "accepting" in tex and "loop" in tex


@pytest.mark.parametrize("spec,message", [
    ({"transitions": {"A": {0: "B C"}}}, "transitions.A.0: expected a next state like S1"),
    ({"transitions": {"A": {0: "B/1"}}, "outputs": {"A": 0, "B": 1}},
     "transitions.A.0: a Moore cell names the next state only"),
    ({"transitions": {"A": {0: "B/1", 1: "A"}}}, "transitions.A.1: a Mealy cell is next/output"),
    ({"transitions": {"A": {0: "A"}}, "outputs": {"A": 0, "B": 1}},
     "outputs.B: `B` is not a state (states: A)"),
    ({"transitions": {"A": {0: "B"}}, "outputs": {"A": 0}}, "outputs: `B` has no output"),
    ({"transitions": {"A": {0: "A"}}, "initial": "Z"}, "initial: `Z` is not a state"),
    ({"transitions": {"A": {0: "A"}}, "accepting": ["Z"]}, "accepting: `Z` is not a state"),
    ({"transitions": {"A": {0: "A"}}, "active": "Z"}, "active: `Z` is not a state"),
    ({"transitions": {"A": {0: "B"}}, "at": {"A": [0, 0]}}, "at: `B` has no position"),
])
def test_errors(spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["fsm"](None).normalize(spec)
