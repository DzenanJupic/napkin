"""phasor: values, head-to-tail sums, scales, label placement and errors."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.phasor import (
    LABEL_GAP,
    Placed,
    _anchor,
    _place_labels,
    _view,
    default_phasor_label,
)
from napkin.paths import components_dir
from napkin.theme import Theme


def example(name: str) -> dict:
    spec = yaml.safe_load(Path(components_dir() / "phasor" / "examples" / f"{name}.yaml")
                          .read_text())
    spec.pop("kind")
    return COMPONENTS["phasor"](None).normalize(spec)


def test_labels():
    assert default_phasor_label("UR") == "\\underline{U}_{R}"
    assert default_phasor_label("I") == "\\underline{I}"
    assert default_phasor_label("U_ab") == "\\underline{U}_{ab}"


async def test_series_rl_values_and_info():
    phasor = COMPONENTS["phasor"](None)
    spec = example("series-rl")
    info = (await phasor.render(spec, Theme())).info
    assert info["U"].summary == "U = UR + UL = 137∠43.3° (100 + 94.25j)"
    assert info["UL"].summary == "UL = 94.2∠90° (0 + 94.25j)"  # cos 90° is 0, not 6e-15
    assert info["I"].summary.endswith("drawn ×50")
    assert info["phi"].summary == "phi = 43.3°: from I to U"
    assert info["L"].summary == "slider 50mH … 1H" and not any(k.startswith("_") for k in info)


def test_sums_are_drawn_head_to_tail():
    placed = Placed.of(example("series-rlc"))
    segs = placed.segments()
    assert segs["UR"][:2] == segs["U"][:2] == (0, 0)
    assert segs["UL"][:2] == segs["UR"][2:]
    assert segs["UC"][:2] == segs["UL"][2:]
    assert segs["UC"][2:] == pytest.approx(segs["U"][2:])  # the polygon closes


def test_a_tiny_quantity_is_scaled_but_not_onto_another_phasor():
    # I×50 would lie exactly on U_R (50 V): the next round factor is taken.
    assert Placed.of(example("series-rlc")).scale["I"] == 20
    assert Placed.of(example("series-rl")).scale["I"] == 50
    spec = {"phasors": {"a": [1, 2], "b": [0.1, 0], "c": {"sum": ["a", "b"]}}}
    assert set(Placed.of(spec).scale.values()) == {1}  # one sum: one quantity
    spec = {"phasors": {"U": [100, 0], "I": {"re": 1, "im": 0, "scale": 1}}}
    assert Placed.of(spec).scale["I"] == 1


def test_from_places_at_a_tip():
    segs = Placed.of({"phasors": {"A": [1, 0], "B": {"re": 0, "im": 2, "from": "A"}}}).segments()
    assert segs["B"] == (1, 0, 1, 2)


def test_labels_keep_apart():
    placed = Placed.of(example("series-rlc"))
    segs = placed.segments()
    x0, x1, y0, y1 = _view(segs)
    span = max(x1 - x0, y1 - y0)
    labels = _place_labels(segs, {}, span)
    anchors = [_anchor(segs[n], labels.sides[n], labels.pos[n], span) for n in segs]
    closest = min(abs(a - b) for i, a in enumerate(anchors) for b in anchors[:i])
    assert closest >= LABEL_GAP * span * 0.99


def test_compiles_to_an_equal_aspect_plot():
    phasor = COMPONENTS["phasor"](None)
    plot = phasor.compile(example("series-rl"), Theme())
    assert plot["aspect"] == "equal" and plot["x"]["ticks"] == []
    assert next(iter(plot["lines"])) == "U"  # longest first: short arrows stay on top
    assert plot["lines"]["I"]["color"] == 0 and plot["lines"]["UR"]["color"] == 1
    assert plot["params"]["_UL_x0"] == "_UR_x1"
    assert "axis equal image" in phasor.tex(example("series-rl"), Theme())


def test_slider():
    phasor = COMPONENTS["phasor"](None)
    spec = example("series-rl")
    moved = phasor.set_param(spec, "L", 0.5)
    assert moved["params"]["L"]["value"] == "500mH" and set(moved["params"]) == set(spec["params"])
    assert phasor.param_text(moved, "L") == "500mH"


@pytest.mark.parametrize("spec,message", [
    ({"phasors": {"A": [1, 0], "S": {"sum": ["A", "B"]}}},
     "phasors.S.sum: `B` is not a phasor (phasors: A, S)"),
    ({"phasors": {"A": [1, 0], "B": [0, 1], "S": {"sum": ["A", "B"]}, "T": {"sum": ["A", "B"]}}},
     "phasors.T: `A` is in two sums (`S` and `T`)"),
    ({"phasors": {"A": [1, 0], "B": {"re": 0, "im": 1, "from": "A"}, "S": {"sum": ["A", "B"]}}},
     "phasors.B.from: `B` is placed by the sum `S`; drop its `from`"),
    ({"phasors": {"A": [1, 0], "B": [0, 1], "S": {"sum": ["T", "A"]}, "T": {"sum": ["S", "B"]}}},
     "phasors.S.sum: `S` is a sum of itself"),
    ({"phasors": {"A": {"re": 1, "im": 0, "from": "B"}, "B": {"re": 0, "im": 1, "from": "A"}}},
     "starts at its own tip"),
    ({"params": {"I": 1}, "phasors": {"I": [1, 0]}},
     "phasors.I: `I` is both a phasor and a param"),
    ({"phasors": {"A": [1, 0]}, "angles": {"phi": ["A", "A"]}},
     "angles.phi: needs two different phasors"),
    ({"phasors": {"A": [1, 0]}, "angles": {"A": ["A", "A"]}},
     "angles.A: `A` names two things"),
    ({"phasors": {"U": ["1V", 0], "I": ["1A", 0], "S": {"sum": ["U", "I"]}}},
     "phasors.S.sum: adds A and V"),
    ({"phasors": {"U": {"re": 1, "im": 0, "scale": 2}, "UR": {"re": 1, "im": 0, "scale": 3}}},
     "U, UR are one quantity"),
    ({"phasors": {"A": {"mag": "x", "angle": 0}}}, "phasors.A.mag: column 1: unknown name `x`"),
    ({"params": {"_A_re": 1}, "phasors": {"A": [1, 0]}}, "params._A_re: names starting with `_`"),
])
def test_errors(spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["phasor"](None).normalize(spec)
