"""Label placement before compiling: the clearest corner of a label's point."""

import numpy as np

from napkin import placement
from napkin.components.plot import build_layout, build_model
from napkin.theme import Theme

SIZE = (1.0, 0.5)


def test_text_size_grows_with_the_text_and_its_scripts():
    w1, h1 = placement.text_size("x")
    w2, h2 = placement.text_size("x_0 + x_M(t)")
    assert w2 > 3 * w1 - 1
    assert h2 > h1  # scripts reach below the line
    assert placement.text_size(r"\tau") == placement.text_size("t")  # a symbol is one letter


def test_the_first_candidate_wins_a_tie():
    scene = placement.Scene()
    assert scene.place([((0, 0), a) for a in placement.ABOVE], SIZE) == (0, "south west")


def test_a_line_through_the_preferred_corner_moves_the_label():
    scene = placement.Scene(lines=[np.array([(0, 0), (2, 1)])])  # rising to the right
    assert scene.place([((0, 0), a) for a in placement.ABOVE], SIZE)[1] == "south east"


def test_labels_avoid_each_other_and_stay_in_the_frame():
    scene = placement.Scene(frame=placement.Box(0, 0, 3, 3))
    scene.place([((2.5, 1.5), a) for a in placement.ABOVE], SIZE)  # can't go right: left
    assert scene.labels[-1].x1 == 2.5
    assert scene.place([((2.5, 1.5), a) for a in placement.ABOVE], SIZE)[1] == "north east"


def test_around_starts_towards_the_direction():
    assert placement.around(1j)[:3] == ["south", "south west", "south east"]
    assert placement.around(complex(-1, -1))[0] == "north east"


def test_inside_length_clips_and_skips_breaks():
    box = placement.Box(0, 0, 1, 1)
    assert placement.inside_length(np.array([(-1, 0.5), (2, 0.5)]), box) == 1
    assert placement.inside_length(np.array([(0.5, 0.5), (np.nan, np.nan), (5, 5)]), box) == 0


def test_a_curve_label_near_the_right_edge_goes_left():
    spec = {"x": {"var": "x", "min": 0, "max": 1},
            "f": {"g": {"expr": "0*x + 0.5", "label": "g", "at": 0.97}}}
    layout = build_layout(build_model(spec), Theme())
    assert layout.anchors(0) == {"g": "south east"}


def test_a_label_by_a_steep_curve_keeps_off_it():
    spec = {"x": {"var": "x", "min": 0, "max": 1}, "y": {"min": -0.2, "max": 1.2},
            "f": {"g": {"expr": "4*x - 1.5", "label": "g", "at": 0.5}}}
    layout = build_layout(build_model(spec), Theme())
    assert layout.anchors(0)["g"] in ("south east", "north west")
