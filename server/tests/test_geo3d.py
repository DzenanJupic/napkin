"""geo3d: projection, computed vectors and planes, coordinate frames, hidden
edges, label placement and errors."""

from __future__ import annotations

import math

import numpy as np
import pytest

from napkin.blocks import SpecError
from napkin.components.geo3d import (
    Drawing,
    Geo3d,
    Projection,
    Scene,
    _coordinate_form,
    _free,
    _info,
    vector_tex,
)
from napkin.theme import Theme


def scene(spec, theme=None):
    return Scene(spec, theme or Theme())


def info(spec):
    return {k: v.summary for k, v in _info(scene(spec)).items()}


def test_projection_matches_tikz_3dplot():
    """\\tdplotsetmaincoords{90}{90}: x points at the viewer, y right, z up."""
    proj = Projection(90, 90)
    assert proj(np.array([0, 1, 0])) == pytest.approx([1, 0])
    assert proj(np.array([0, 0, 1])) == pytest.approx([0, 1])
    assert proj(np.array([1, 0, 0])) == pytest.approx([0, 0], abs=1e-12)
    assert proj.toward == pytest.approx([1, 0, 0])
    default = Projection(65, 115)  # the toward vector is orthogonal to the paper axes
    assert default.matrix() @ default.toward == pytest.approx([0, 0], abs=1e-12)


@pytest.mark.parametrize("n,p,text", [
    ((0, 0, 1), (0, 0, 2), "z = 2"),
    ((2, -1, 3), (1, 1, 1), "2x - y + 3z = 4"),
    ((0.5, 0.25, 0), (2, 0, 0), "2x + y = 4"),
    ((-1, 0, 0), (3, 0, 0), "-x = -3"),
])
def test_coordinate_form_uses_small_integers(n, p, text):
    assert _coordinate_form(np.array(n, float), np.array(p, float)) == text


def test_cross_products_and_sums_are_computed():
    got = info({"vectors": {"a": [1, 0, 0], "b": [0, 2, 0], "n": {"cross": ["a", "b"]},
                            "s": {"sum": ["a", "b"]}}})
    assert got["n"] == "vector n = a × b = (0, 0, 2), |n| = 2"
    assert got["s"].startswith("vector s = a + b = (1, 2, 0)")


def test_a_vector_between_points_is_named_after_them():
    sc = scene({"points": {"P": [1, 0, 0], "Q": [1, 2, 2]}, "vectors": {"PQ": {"from": "P",
                                                                              "to": "Q"}}})
    v = sc.vectors["PQ"]
    assert v.label == "\\overrightarrow{PQ}"
    assert _info(sc)["PQ"].summary == "vector PQ = Q − P = (0, 2, 2), |PQ| = 2.828, from (1, 0, 0)"


def test_vector_labels_follow_the_theme():
    assert vector_tex("e_x", "arrow") == "\\vec{e}_{x}"
    assert vector_tex("a", "bold") == "\\boldsymbol{a}"
    sc = scene({"vectors": {"a": [1, 1, 0]}}, Theme(vectors="plain"))
    assert sc.vectors["a"].label == "a"


def test_cylindrical_and_spherical_points():
    got = info({"points": {"C": {"at": {"cyl": [2, 90, 1]}, "frame": "cylindrical"},
                           "S": {"at": {"sph": [2, 90, 0]}, "frame": "spherical"}}})
    assert got["C"] == "point C = (0, 2, 1); ρ = 2, φ = 90°, z = 1"
    assert got["S"] == "point S = (2, 0, 0); r = 2, θ = 90°, φ = 0°"


def test_frame_vectors_are_orthonormal_and_right_handed():
    sc = scene({"points": {"P": {"at": {"sph": [2, 50, 40]}, "frame": "spherical"}}})
    (_, er), (_, et), (_, ep) = sc.frame_vectors(sc.points["P"])
    m = np.array([er, et, ep])
    assert m @ m.T == pytest.approx(np.eye(3), abs=1e-12)
    assert np.cross(er, et) == pytest.approx(ep)  # e_r × e_θ = e_φ


def test_planes_know_their_equation_and_area():
    got = info({"points": {"A": [1, 0, 0], "B": [0, 1, 0], "C": [0, 0, 1]},
                "planes": {"E": {"through": ["A", "B", "C"]}},
                "vectors": {"a": [2, 0, 0], "b": [0, 3, 0]},
                "angles": {"phi": ["a", "b"]}})
    assert got["E"].startswith("plane x + y + z = 1")
    got = info({"vectors": {"a": [2, 0, 0], "b": [1, 3, 0]},
                "planes": {"A": {"span": ["a", "b"]}}, "angles": {"phi": ["a", "b"]}})
    assert got["A"] == "parallelogram, area 6; plane z = 0"
    assert got["phi"] == f"angle {math.degrees(math.atan2(3, 1)):.4g}°"


def test_hidden_box_edges_are_dashed():
    """Seen from the default view, three of a box's twelve edges are hidden."""
    tex = Geo3d.__new__(Geo3d).tex({"solids": {"B": {"box": [[0, 0, 0], [1, 2, 1]]}}}, Theme())
    assert tex.count("dashed, line width=0.4pt") == 3
    assert tex.count("line width=0.6pt, draw=napkinink") == 9


def test_labels_go_into_the_widest_gap():
    right, up, left = np.array([1.0, 0]), np.array([0, 1.0]), np.array([-1.0, 0])
    assert _free([], up) is up
    assert _free([right], right) == pytest.approx(left)
    assert _free([right, left, up], right) == pytest.approx([0, -1])
    assert _free([right], up) is up  # 90° clear: the preferred side stays


def test_a_point_label_avoids_the_vectors_at_it():
    sc = scene({"points": {"Q": [0, 2, 2]}, "vectors": {"r": {"to": "Q"}}, "axes": False})
    d = Drawing(sc)
    taken = d.attached[(0.0, 2.0, 2.0)]
    assert len(taken) == 2  # the shaft and the vector's own label beyond the tip
    tex = d.tex()
    q = tex[tex.index("napkin id=Q"):]
    assert "anchor=south west" not in q.split("\\end{scope}")[0]  # not where r's label is


def test_tex_marks_every_id():
    spec = {"points": {"P": {"at": [1, 1, 1], "frame": "cylindrical"}},
            "vectors": {"v": {"dir": [1, 2, 1], "components": True}},
            "lines": {"l": {"point": "P", "dir": [0, 1, 0]}},
            "solids": {"S": {"sphere": {"radius": 0.5}}, "Z": {"cylinder": {"radius": 1,
                                                                             "height": 1}}}}
    tex = Geo3d.__new__(Geo3d).tex(spec, Theme())
    for name in ("P", "v", "l", "S", "Z", "axes"):
        assert f"napkin id={name}" in tex
    assert "$v_x$" in tex and "$v_z$" in tex


@pytest.mark.parametrize("spec,where,message", [
    ({}, None, "nothing to draw"),
    ({"points": {"P": [0, 0, 0]}, "vectors": {"P": [1, 0, 0]}}, "vectors.P",
     "both in points and in vectors"),
    ({"points": {"axes": [0, 0, 0]}}, "points.axes", "a name napkin uses"),
    ({"vectors": {"a": {"from": [0, 0, 0]}}}, "vectors.a", "needs one of `to`"),
    ({"vectors": {"n": {"cross": ["a", "b"]}}}, "vectors.n.cross", "unknown vector `a`"),
    ({"vectors": {"a": {"to": "Q"}}}, "vectors.a.to", "unknown point `Q`"),
    ({"vectors": {"a": [1, 0, 0], "b": [2, 0, 0]}, "planes": {"E": {"span": ["a", "b"]}}},
     "planes.E.span", "parallel"),
    ({"points": {"A": [0, 0, 0], "B": [1, 1, 1], "C": [2, 2, 2]},
      "planes": {"E": {"through": ["A", "B", "C"]}}}, "planes.E.through", "on one line"),
    ({"vectors": {"a": [1, 0, 0], "b": [-1, 0, 0]}, "angles": {"t": ["a", "b"]}}, "angles.t",
     "parallel"),
    ({"solids": {"C": {"cylinder": {"radius": 1, "height": 0}}}}, "solids.C.cylinder",
     "positive"),
    ({"points": {"P": ["1/0", 0, 0]}}, "points.P", "non-finite"),
])
def test_errors_name_the_field(spec, where, message):
    with pytest.raises(SpecError) as e:
        Geo3d.__new__(Geo3d).normalize(spec)
    assert e.value.path == where
    assert message in str(e.value)
