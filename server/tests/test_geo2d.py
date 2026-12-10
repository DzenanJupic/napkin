"""geo2d: coordinates, arcs, angles, dimensions, label placement and errors."""

from __future__ import annotations

import math

import numpy as np
import pytest

from napkin.blocks import SpecError
from napkin.components.geo2d import Drawing, Scene, _info
from napkin.theme import Theme


def scene(spec):
    return Scene(spec, Theme())


def test_coordinates_polar_relative_and_by_name():
    s = scene({"params": {"R": 2},
               "points": {"A": [1, 1], "B": {"pol": ["R", 90]}, "C": {"pol": [1, 0], "from": "A"}},
               "vectors": {"v": {"from": "A", "dir": [0, 1]}},
               "paths": {"p": {"from": "v", "to": "B"}}})
    assert s.points["B"].at == pytest.approx([0, 2])
    assert s.points["C"].at == pytest.approx([2, 1])
    assert s.paths["p"].pts[0] == pytest.approx([1, 2])  # the vector's tip


def test_arc_continues_the_path_with_its_radius():
    s = scene({"paths": {"w": {"path": [[3, 0], [1, 0], {"around": [0, 0], "by": 90}, [0, 3]]}}})
    w = s.paths["w"]
    assert w.pts[-2] == pytest.approx([0, 1])  # the arc ends a quarter turn on
    assert w.length == pytest.approx(2 + math.pi / 2 + 2, rel=1e-3)  # arcs are sampled
    assert [k for k, _ in w.tikz] == ["move", "line", "arc", "line"]
    tex = Drawing(s).tex()
    assert "arc[start angle=0.000, end angle=90.000" in tex


def test_circle_and_closed_paths():
    s = scene({"paths": {"c": {"circle": {"center": [0, 0], "radius": 1}},
                         "t": {"path": [[0, 0], [1, 0], [0, 1]], "closed": True}}})
    assert s.paths["c"].length == pytest.approx(2 * math.pi, rel=1e-3)
    assert s.paths["t"].length == pytest.approx(2 + math.sqrt(2))
    assert "-- cycle" in Drawing(s).tex()


def test_angle_is_the_smaller_one_and_takes_points_vectors_degrees():
    s = scene({"points": {"O": [0, 0], "P": [0, 1]},
               "vectors": {"u": [1, 0]},
               "angles": {"a": {"at": "O", "from": "P", "to": "u"},
                          "b": {"at": "O", "from": 350, "to": 20},
                          "c": {"at": "O", "from": [1, 1], "to": [-1, 1], "right": True}}})
    assert s.angles["a"].degrees == pytest.approx(90)
    assert s.angles["b"].degrees == pytest.approx(30)
    assert s.angles["c"].degrees == pytest.approx(90)
    info = {k: v.summary for k, v in _info(s).items()}
    assert info["a"] == "angle 90° at (0, 0)"


def test_info_reports_lengths_and_areas():
    s = scene({"points": {"q": [3, 4]},
               "vectors": {"E": {"from": [1, 0], "dir": [0, 2]}},
               "dims": {"d": {"from": [0, 0], "to": [3, 4]}},
               "regions": {"M": {"rect": [[0, 0], [2, 3]]}, "C": {"circle": {"center": [0, 0],
                                                                             "radius": 1}}}})
    info = {k: v.summary for k, v in _info(s).items()}
    assert info["q"] == "point q = (3, 4); r = 5, φ = 53.13°"
    assert info["E"].startswith("vector E = (0, 2), |E| = 2, at 90°")
    assert info["d"] == "distance 5 from (0, 0) to (3, 4)"
    assert info["M"] == "region M, area 6"
    assert info["C"] == f"region C, area {math.pi:.4g}"


def test_dimension_offset_goes_left_of_its_direction():
    s = scene({"points": {"A": [0, 0]}, "dims": {"d": {"from": [0, 0], "to": [2, 0],
                                                       "offset": 0.5}}})
    d = s.dims["d"]
    assert s.dim_normal(d) * d.offset == pytest.approx([0, 0.5])
    tex = Drawing(s).tex()
    assert "Bar[width=2mm]" in tex and "densely dotted" in tex


def test_hatch_ticks_lie_on_the_named_side():
    s = scene({"paths": {"G": {"from": [0, 0], "to": [4, 0], "hatch": "right"}}})
    d = Drawing(s)
    ticks = d.hatch(s.paths["G"].pts, "right", "napkinink")
    assert ticks and all("-- (" in t for t in ticks)
    ends = [float(t.split("-- (")[1].split(",")[1].rstrip(");")) for t in ticks]
    assert all(y < 0 for y in ends)  # right of a path running in +x is below it


def test_marks_and_frames():
    s = scene({"points": {"a": {"at": [0, 0], "mark": "out"}, "b": {"at": [1, 0], "mark": "in"},
                          "c": {"at": [2, 0], "mark": "none", "label": "Q"}},
               "frames": {"f": {"at": [0, 1], "right": "x", "down": "y", "in": "z"}}})
    tex = Drawing(s).tex()
    assert tex.count("circle (1.1mm)") == 3  # ⊙, ⊗ and the frame's ⊗
    assert "{$Q$}" in tex


def test_labels_avoid_lines_and_each_other():
    s = scene({"paths": {"h": {"from": [-2, 0], "to": [2, 0]}, "v": {"from": [0, -2], "to": [0, 2]}},
               "points": {"O": {"at": [0, 0], "label": "O"}}})
    d = Drawing(s)
    d.tex()
    box = d.labels.labels.pop()
    assert d.labels.cost(box) < 0.05


@pytest.mark.parametrize(("spec", "message"), [
    ({}, "nothing to draw"),
    ({"points": {"A": [0, 0]}, "paths": {"A": {"from": [0, 0], "to": [1, 0]}}}, "names are ids"),
    ({"paths": {"p": {"from": "Q", "to": [1, 0]}}}, "unknown point `Q`"),
    ({"paths": {"p": {"path": [{"around": [0, 0], "by": 90}, [1, 1]]}}}, "give a point before"),
    ({"paths": {"p": {"path": [[0, 0], {"around": [0, 0], "by": 90}]}}}, "centre is the point"),
    ({"vectors": {"v": {"from": [0, 0]}}}, "give `to`"),
    ({"vectors": {"v": [0, 0]}}, "length 0"),
    ({"points": {"A": {"at": [0, 0], "mark": "star"}}}, "unknown mark"),
    ({"points": {"A": [0, 0]}, "frames": {"f": {"right": "x", "left": "y"}}}, "one of right/left"),
    ({"points": {"A": [0, 0]}, "dims": {"d": {"from": "A", "to": "A"}}}, "two different"),
])
def test_errors_name_the_fix(spec, message):
    with pytest.raises(SpecError, match=message):
        scene(spec)


def test_fit_scales_into_the_page():
    s = scene({"paths": {"p": {"from": [0, 0], "to": [100, 0]}}})
    assert s.scale == pytest.approx(0.09)
    assert scene({"points": {"A": [0, 0]}}).scale == 2.0
    assert scene({"points": {"A": [0, 0]}, "scale": 1.5}).scale == 1.5
    assert np.allclose(scene({"points": {"A": [0, 0], "B": [1, 1]}}).points["B"].at, [1, 1])
