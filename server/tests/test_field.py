"""field: equilibria, trajectories, streamlines, charges, currents and errors."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from napkin import flow
from napkin.blocks import SpecError
from napkin.components.field import Field, Figure, _level_step
from napkin.theme import Theme


def picture(spec):
    return Field.picture(spec, Theme())


def linear(a, b, c, d, **extra):
    return {"x": [-2, 2], "y": [-2, 2], "f": [f"{a}*x + {b}*y", f"{c}*x + {d}*y"], **extra}


@pytest.mark.parametrize("matrix,kind", [
    ((1, 0, 0, -1), "saddle"),
    ((-1, 0, 0, -2), "stable node"),
    ((2, 0, 1, 1), "unstable node"),
    ((-0.5, 1, -1, -0.5), "stable focus"),
    ((0.2, -1, 1, 0.2), "unstable focus"),
    ((0, 1, -1, 0), "center"),
])
def test_linear_systems_are_classified(matrix, kind):
    _, pic = picture(linear(*matrix))
    assert pic.info["eq1"].summary.startswith(f"equilibrium (0, 0): {kind}")


def test_equilibria_of_the_pendulum_are_found_and_numbered_by_x():
    _, pic = picture({"x": {"var": "phi", "min": "-2*pi", "max": "2*pi"}, "y": ["w", -3, 3],
                      "f": ["w", "-sin(phi) - 0.2*w"]})
    kinds = [pic.info[f"eq{k}"].summary for k in range(1, 6)]
    assert "eq6" not in pic.info
    assert [s.split(": ")[1].split(",")[0] for s in kinds] == \
        ["stable focus", "saddle", "stable focus", "saddle", "stable focus"]
    assert kinds[1].startswith("equilibrium (-3.142, 0)")
    assert "λ = -1.105, 0.905" in kinds[1]  # eigenvalues of [[0, 1], [1, -0.2]]


def test_eigenvalues_of_a_focus_read_as_a_conjugate_pair():
    _, pic = picture(linear(-0.5, 1, -1, -0.5))
    assert pic.info["eq1"].summary.endswith("λ = -0.5 ± 1j")


def test_a_trajectory_says_where_it_goes():
    _, pic = picture(linear(-0.5, 1, -1, -0.5, through={"A": [1.5, 0]}))
    assert pic.info["A"].summary == "trajectory through (1.5, 0), to eq1 (stable focus)"
    fig, pic = picture(linear(0, 1, -1, 0, through={"A": [1, 0]}))
    assert pic.info["A"].summary.endswith("a closed orbit")
    path = next(layer for layer in pic.layers if layer.id == "A").paths[0]
    assert path.closed
    radii = np.hypot(*(path.points - fig.paper(0, 0)).T)
    assert radii.max() - radii.min() < 1e-6  # a circle


def test_trajectories_follow_time():
    """A path runs in the field's direction: here x' = 1, so x grows along it."""
    _, pic = picture({"x": [-1, 1], "y": [-1, 1], "f": ["1", "0"], "through": {"A": [0, 0]}})
    pts = next(layer for layer in pic.layers if layer.id == "A").paths[0].points
    assert pts[0][0] == pytest.approx(0) and pts[-1][0] == pytest.approx(pic_width(), abs=1e-6)


def pic_width():
    return Figure({"x": [-1, 1], "y": [-1, 1], "f": ["1", "0"]}, Theme()).size[0]


def test_streamlines_start_at_a_saddle():
    fig, pic = picture(linear(1, 0, 0, -1, streamlines=True))
    lines = next(layer for layer in pic.layers if layer.id == "streamlines").paths
    centre = fig.paper(0, 0)
    from_saddle = [p for p in lines if math.hypot(*(p.points[0] - centre)) < 1e-9
                   or math.hypot(*(p.points[-1] - centre)) < 1e-9]
    assert len(from_saddle) == 4  # the separatrices: two in, two out
    assert pic.info["streamlines"].summary.endswith("separatrices first")
    for path in lines:  # inside the box
        assert (path.points >= -1e-9).all() and (path.points <= np.array(fig.size) + 1e-9).all()


def test_arrows_default_to_what_else_is_drawn():
    assert Figure(linear(1, 0, 0, 1), Theme()).arrows == "scaled"
    assert Figure(linear(1, 0, 0, 1, through={"A": [1, 1]}), Theme()).arrows == "unit"
    assert Figure(linear(1, 0, 0, 1, streamlines=True), Theme()).arrows == "none"


def test_aspect_is_equal_unless_the_spans_differ_much():
    assert Figure(linear(1, 0, 0, 1), Theme()).size == pytest.approx((8, 8))
    wide = Figure({"x": [-4, 4], "y": [-1, 1], "f": ["1", "0"]}, Theme())
    assert wide.size == (7.0, 7.0)


def test_field_lines_leave_charges_in_proportion():
    _, pic = picture({"charges": {"Q1": {"at": [-1, 0], "q": 2}, "Q2": {"at": [1, 0], "q": 1}}})
    assert pic.info["lines"].summary == "field lines of E: 16 from Q1, 8 from Q2 (∝ |q|)"
    assert pic.info["Q1"].summary == "point charge q = +2 at (-1, 0)"


def test_more_negative_charge_sends_the_lines_from_the_negative_side():
    fig, pic = picture({"charges": {"Q": {"at": [0, 0], "q": -1}}, "lines": 4})
    paths = next(layer for layer in pic.layers if layer.id == "lines").paths
    assert len(paths) == 4
    centre = fig.paper(0, 0)
    for p in paths:  # along E: inwards, ending at the charge
        assert math.hypot(*(p.points[-1] - centre)) < math.hypot(*(p.points[0] - centre))


def test_equipotentials_include_zero_between_opposite_charges():
    _, pic = picture({"charges": {"A": {"at": [-1, 0], "q": 1}, "B": {"at": [1, 0], "q": -1}},
                      "equipotentials": 3})
    assert pic.info["equipotentials"].summary.startswith("7 equipotentials")
    _, pic = picture({"charges": {"A": {"at": [0, 0], "q": 1}}, "equipotentials": False})
    assert "equipotentials" not in pic.info


def test_b_lines_circle_a_current_by_the_right_hand_rule():
    fig, pic = picture({"currents": {"I": {"at": [0, 0], "i": 1}}})
    closed = [p for p in next(layer for layer in pic.layers if layer.id == "lines").paths
              if p.closed]
    assert closed
    for p in closed:  # counter-clockwise: positive signed area
        x, y = p.points.T
        assert np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]) > 0
    radii = sorted(float(np.hypot(*(p.points - fig.paper(0, 0)).T).mean()) for p in closed)
    ratios = [b / a for a, b in itertools.pairwise(radii)]
    assert max(ratios) - min(ratios) < 0.02  # equal flux steps: radii in a geometric row
    assert pic.info["I"].summary.endswith("out of the plane (⊙)")


def test_the_view_fits_the_sources():
    fig = Figure({"charges": {"A": {"at": [-1, 0], "q": 1}, "B": {"at": [1, 0], "q": -1}}},
                 Theme())
    assert (fig.x.lo, fig.x.hi) == (-2.5, 2.5) and fig.y.lo == -fig.y.hi
    assert fig.axes == "none"


def wedge():
    """+1 at 30° in a 90° corner of grounded plates: three images."""
    c, d = math.cos(math.pi / 6), math.sin(math.pi / 6)
    return {"charges": {"Q": {"at": [c, d], "q": 1}, "A": {"at": [c, -d], "q": -1},
                        "B": {"at": [-c, d], "q": -1}, "C": {"at": [-c, -d], "q": 1}},
            "x": [-0.5, 2], "y": [-0.5, 2], "lines": 0,
            "region": [[0, 0], [3, 0], [3, 3], [0, 3]],
            "walls": {"px": {"from": [3, 0], "to": [0, 0]}, "py": {"path": [[0, 0], [0, 3]],
                                                                    "label": "B"}}}


def test_a_region_hides_its_images_and_clips_the_lines():
    fig, pic = picture(wedge())
    assert [fig.inside(s.x, s.y) for s in fig.sources] == [True, False, False, False]
    assert pic.info["A"].summary.endswith("an image outside the region, not drawn")
    assert pic.info["px"].summary == "conductor (wall) (3, 0) – (0, 0)"
    assert {layer.id for layer in pic.layers} == {"equipotentials"}  # lines: 0
    tex = Field.__new__(Field).tex(wedge(), Theme())
    assert tex.count("\\clip") == 2 and "-- cycle;" in tex
    assert "napkin id=Q]" in tex and "napkin id=A]" not in tex
    assert "napkin id=px" in tex and "napkin id=py" in tex and "$B$" in tex


def test_in_a_region_the_levels_split_its_own_potential():
    spec = wedge()
    free = Figure({k: v for k, v in spec.items() if k not in ("region", "walls")}, Theme())
    fig = Figure(spec, Theme())
    px, py = np.meshgrid(*fig.grid())
    phi = sum(s.q / np.maximum(np.hypot(px - p[0], py - p[1]), 1e-9)
              for s, p in zip(fig.sources, (fig.paper(s.x, s.y) for s in fig.sources)))
    # The images weaken the field near the walls, so the steps get finer.
    assert _level_step(fig, px, py, phi) < _level_step(free, px, py, phi)


def test_tex_marks_every_id():
    spec = linear(-0.5, 1, -1, -0.5, through={"A": [1, 0]}, streamlines=True, nullclines=True)
    tex = Field.__new__(Field).tex(spec, Theme())
    for name in ("A", "eq1", "streamlines", "nullclines"):
        assert f"napkin id={name}" in tex
    assert "\\dot{x} = 0" in tex and "\\dot{y} = 0" in tex


@pytest.mark.parametrize("spec,where,message", [
    ({"x": [-1, 1]}, None, "needs exactly one of `f`"),
    ({"f": ["1", "0"], "charges": {"Q": {"at": [0, 0], "q": 1}}}, None, "got f, charges"),
    ({"charges": {"Q": {"at": [0, 0], "q": 1}}, "through": {"A": [0, 0]}}, "through",
     "`through` goes with `f`"),
    ({"x": [-1, 1], "y": [-1, 1], "f": ["1", "0"], "lines": 4}, "lines",
     "`lines` goes with `charges` or `currents`"),
    ({"f": ["1", "0"], "x": [-1, 1]}, "y", "needs `x` and `y`"),
    ({"x": ["x", -1, 1], "y": ["x", -1, 1], "f": ["1", "0"]}, "y.var", "both `x`"),
    ({"params": {"x": 1}, "x": [-1, 1], "y": [-1, 1], "f": ["1", "0"]}, "x.var",
     "both an axis and a param"),
    ({"x": [-1, 1], "y": [-1, 1], "f": ["z", "0"]}, "f[0]", "unknown name `z`"),
    ({"x": [1, -1], "y": [-1, 1], "f": ["1", "0"]}, "x", "min must be below max"),
    ({"x": [-1, 1], "y": [-1, 1], "f": ["1", "0"], "through": {"eq1": [0, 0]}}, "through.eq1",
     "a name napkin uses"),
    ({"charges": {"Q": {"at": [0, 0], "q": 0}}}, "charges.Q.q", "`q` is 0"),
    ({"charges": {"Q": {"at": [0, 0], "q": 1}}, "region": [[0, 0], [1, 0]]}, "region",
     "at least three corners"),
    ({"charges": {"Q": {"at": [0, 0], "q": 1}}, "walls": {"Q": {"from": [0, 0], "to": [1, 0]}}},
     "walls.Q", "rename the wall"),
    ({"x": [-1, 1], "y": [-1, 1], "f": ["1", "0"], "region": [[0, 0], [1, 0], [0, 1]]},
     "region", "`region` goes with `charges` or `currents`"),
])
def test_errors_name_the_field(spec, where, message):
    with pytest.raises(SpecError) as e:
        Field.__new__(Field).normalize(spec)
    assert e.value.path == where
    assert message in str(e.value)


def test_simplify_keeps_corners_and_drops_collinear_points():
    pts = np.array([[0, 0], [1, 0], [2, 0], [2, 1], [2, 2]], dtype=float)
    assert flow.simplify(pts, 1e-6).tolist() == [[0, 0], [2, 0], [2, 2]]
