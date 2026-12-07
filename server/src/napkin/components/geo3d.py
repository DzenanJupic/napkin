"""geo3d: points, vectors, lines, planes, angles and solids in space.

The scene is projected here, orthographically, with tikz-3dplot's view angles
(`view: [θ, φ]`), and drawn as plain TikZ. Knowing the projection lets napkin
place labels by the direction a vector points on paper and dash the hidden
edges of solids. Values are computed, never typed in twice: `cross: [a, b]`
and `sum: [a, b]` are vectors, a plane through three points knows its
coordinate form, a point with a `frame` its cylindrical or spherical
coordinates and local unit vectors.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import expr, placement
from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered
from .plot import INK, palette_color, params_env, parse_expr

VIEW = (65.0, 115.0)  # tikz-3dplot's \tdplotsetmaincoords: x toward the viewer, y right, z up
FIT = (8.0, 6.5)  # cm: the scene is scaled into this box ...
MAX_SCALE = 1.6  # ... at no more than this many cm per unit
ARC = 0.3  # an angle's radius, of the shorter vector
FRAME = 0.3  # a frame's unit vectors, of the scene's size
SECTIONS = ("points", "vectors", "lines", "planes", "angles", "solids")
LINE_STYLES = {"helper": "dashed, line width=0.5pt", "solid": "line width=0.6pt",
               "dashed": "dashed, line width=0.6pt", "bold": "line width=1.2pt"}
VECTOR_STYLES = {"normal": "line width=0.9pt", "bold": "line width=1.4pt",
                 "thin": "line width=0.6pt"}
HEAD = "-{Stealth[length=2.4mm, width=1.7mm]}"


def _num(v: float) -> str:
    v = 0.0 if abs(v) < 1e-12 else v
    return f"{v:.4g}"


def _vec_text(v: np.ndarray) -> str:
    return f"({', '.join(_num(c) for c in v)})"


def _key(p: np.ndarray) -> tuple[float, ...]:
    return tuple(float(c) for c in np.round(p, 6))


def _free(taken: list[np.ndarray], prefer: np.ndarray) -> np.ndarray:
    """A paper direction for a label: `prefer` if it is 50° clear of every
    `taken` direction, else the middle of the widest gap between them."""
    if not taken:
        return prefer
    angles = sorted(math.atan2(d[1], d[0]) for d in taken)
    want = math.atan2(prefer[1], prefer[0])
    if all(abs((want - a + math.pi) % (2 * math.pi) - math.pi) > math.radians(50)
           for a in angles):
        return prefer
    width, start = max(((b - a) % (2 * math.pi) or 2 * math.pi, a)
                       for a, b in zip(angles, angles[1:] + angles[:1]))
    mid = start + width / 2
    return np.array([math.cos(mid), math.sin(mid)])


def vector_tex(name: str, style: str) -> str:
    """`e_x` -> `\\vec{e}_{x}` (or bold, or plain): the mark on the base only."""
    full = expr.name_tex(name, euler=False)
    base, _, sub = full.partition("_")
    mark = {"arrow": f"\\vec{{{base}}}", "bold": f"\\boldsymbol{{{base}}}",
            "plain": base}[style]
    return mark + (f"_{sub}" if sub else "")


@dataclass
class Projection:
    theta: float  # degrees
    phi: float
    scale: float = 1.0  # cm per unit

    def matrix(self) -> np.ndarray:
        t, p = math.radians(self.theta), math.radians(self.phi)
        return np.array([[math.cos(p), math.sin(p), 0.0],
                         [-math.cos(t) * math.sin(p), math.cos(t) * math.cos(p), math.sin(t)]])

    @property
    def toward(self) -> np.ndarray:
        """Unit vector from the scene toward the viewer."""
        t, p = math.radians(self.theta), math.radians(self.phi)
        return np.array([math.sin(t) * math.sin(p), -math.sin(t) * math.cos(p), math.cos(t)])

    def __call__(self, p: np.ndarray) -> np.ndarray:
        return self.scale * (np.asarray(p, dtype=float) @ self.matrix().T)


@dataclass
class Point:
    name: str
    at: np.ndarray
    label: str | None
    frame: str | None  # cylindrical, spherical


@dataclass
class Vector:
    name: str
    start: np.ndarray
    value: np.ndarray
    label: str | None
    color: int | str | None
    style: str
    components: bool
    how: str  # how it was given, for the info: "", "Q − P", "a × b", "a + b"

    @property
    def tip(self) -> np.ndarray:
        return self.start + self.value


@dataclass
class Line:
    name: str
    points: list[np.ndarray]
    label: str | None
    color: int | str | None
    style: str
    text: str  # for the info


@dataclass
class Plane:
    name: str
    corners: list[np.ndarray]
    normal: np.ndarray
    origin: np.ndarray  # a point in it
    label: str | None
    color: int | str | None
    text: str
    bounded: bool  # the plane is this shape, not a window into it

    @property
    def label_at(self) -> np.ndarray:
        """A shape (span, corners) is labelled in its middle; a window into an
        unbounded plane near its first corner, clear of what it was drawn around."""
        if self.bounded:
            return np.mean(self.corners, axis=0)
        c0, c1, c3 = self.corners[0], self.corners[1], self.corners[-1]
        return c0 + 0.12 * (c1 - c0) + 0.12 * (c3 - c0)


@dataclass
class Angle:
    name: str
    at: np.ndarray
    u: np.ndarray
    v: np.ndarray
    label: str | None

    @property
    def degrees(self) -> float:
        c = self.u @ self.v / (np.linalg.norm(self.u) * np.linalg.norm(self.v))
        return math.degrees(math.acos(min(1.0, max(-1.0, float(c)))))


@dataclass
class Solid:
    name: str
    kind: str  # box, cylinder, sphere
    a: np.ndarray  # box: a corner; cylinder: the bottom's centre; sphere: the centre
    b: np.ndarray  # box: the opposite corner; cylinder and sphere: [radius, height, 0]
    label: str | None
    color: int | str | None


@dataclass
class Axes:
    lo: np.ndarray  # per axis, ≤ 0
    hi: np.ndarray  # per axis, > 0
    labels: list[str]


def _plane_basis(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Two orthonormal directions in the plane with normal n, as close to the
    axes as possible (z = 0 gets x and y)."""
    n = n / np.linalg.norm(n)
    for axis in np.eye(3):
        u = axis - (axis @ n) * n
        if np.linalg.norm(u) > 0.3:
            u /= np.linalg.norm(u)
            return u, np.cross(n, u)
    raise AssertionError(n)


def _coordinate_form(n: np.ndarray, p: np.ndarray) -> str:
    """`2x - y + 3z = 4`: n·r = n·p, with small integers when they fit."""
    scale = max(abs(c) for c in n)
    m = n / scale
    for k in range(1, 13):  # clear denominators up to 12
        if np.allclose(m * k, np.round(m * k), atol=1e-9):
            m = np.round(m * k)
            break
    else:
        m = n
    terms = []
    for c, var in zip(m, "xyz"):
        if abs(c) < 1e-12:
            continue
        sign = "-" if c < 0 else "+"
        mag = "" if math.isclose(abs(c), 1) else _num(abs(c))
        terms.append((sign, f"{mag}{var}"))
    text = ("-" if terms[0][0] == "-" else "") + terms[0][1]
    text += "".join(f" {s} {t}" for s, t in terms[1:])
    return f"{text} = {_num(float(m @ p))}"


class Scene:
    """A spec, checked, with every element's coordinates."""

    def __init__(self, spec: dict[str, Any], theme: Theme):
        self.theme = theme
        self.env = params_env(spec)
        self.title = spec.get("title")
        view = spec.get("view", list(VIEW))
        self.projection = Projection(*(self._value(v, "view") for v in view))
        names: dict[str, str] = {}
        for section in SECTIONS:
            for name in spec.get(section, {}):
                if name in names:
                    raise SpecError(f"`{name}` is both in {names[name]} and in {section}; "
                                    "names are ids, rename one", f"{section}.{name}")
                if name == "axes":
                    raise SpecError("`axes` is a name napkin uses; rename it",
                                    f"{section}.{name}")
                names[name] = section
        self.points = {n: self._point(n, raw) for n, raw in spec.get("points", {}).items()}
        self.vectors: dict[str, Vector] = {}
        for n, raw in spec.get("vectors", {}).items():
            self.vectors[n] = self._vector(n, raw)
        self.lines = {n: self._line(n, raw) for n, raw in spec.get("lines", {}).items()}
        self.planes = {n: self._plane(n, raw) for n, raw in spec.get("planes", {}).items()}
        self.angles = {n: self._angle(n, raw) for n, raw in spec.get("angles", {}).items()}
        self.solids = {n: self._solid(n, raw) for n, raw in spec.get("solids", {}).items()}
        if not any((self.points, self.vectors, self.lines, self.planes, self.solids)):
            raise SpecError("nothing to draw: give points, vectors, lines, planes or solids")
        self.axes = self._axes(spec.get("axes", True))
        self._fit()

    # -- parsing -----------------------------------------------------------------------

    def _value(self, raw: Any, path: str) -> float:
        value = parse_expr(raw, path, set(self.env)).value(self.env)
        if not math.isfinite(value):
            raise SpecError("evaluates to a non-finite number", path)
        return value

    def _coords(self, raw: Any, path: str, tips: bool = False) -> np.ndarray:
        """[x, y, z], {cyl: [ρ, φ°, z]}, {sph: [r, θ°, φ°]}, a point's name, or
        (`tips`) a vector's name for its tip."""
        if isinstance(raw, str):
            if raw in self.points:
                return self.points[raw].at
            if tips and raw in self.vectors:
                return self.vectors[raw].tip
            known = sorted(self.points) + (sorted(self.vectors) if tips else [])
            raise SpecError(f"unknown point `{raw}`" + (f" (known: {', '.join(known)})"
                                                         if known else ""), path)
        if isinstance(raw, dict):
            kind, values = next(iter(raw.items()))
            a, b, c = (self._value(v, f"{path}.{kind}") for v in values)
            if kind == "cyl":
                return np.array([a * math.cos(math.radians(b)), a * math.sin(math.radians(b)), c])
            t, p = math.radians(b), math.radians(c)
            return a * np.array([math.sin(t) * math.cos(p), math.sin(t) * math.sin(p),
                                 math.cos(t)])
        return np.array([self._value(v, path) for v in raw])

    def _direction(self, raw: Any, path: str) -> np.ndarray:
        """A direction: [x, y, z] or a vector's name (its value)."""
        if isinstance(raw, str):
            if raw not in self.vectors:
                raise SpecError(f"unknown vector `{raw}` (define it above this one)", path)
            return self.vectors[raw].value
        return self._coords(raw, path)

    def _point(self, name: str, raw: Any) -> Point:
        path = f"points.{name}"
        obj = raw if isinstance(raw, dict) and "at" in raw else {"at": raw}
        return Point(name, self._coords(obj["at"], f"{path}.at" if "at" in raw else path),
                     obj.get("label", expr.name_tex(name)), obj.get("frame"))

    def _vector(self, name: str, raw: Any) -> Vector:
        path = f"vectors.{name}"
        obj = raw if isinstance(raw, dict) else {"dir": raw}
        start = self._coords(obj["from"], f"{path}.from", tips=True) if "from" in obj \
            else None
        how = ""
        given = [k for k in ("to", "dir", "cross", "sum") if k in obj]
        if len(given) != 1:
            raise SpecError("needs one of `to`, `dir`, `cross` or `sum`", path)
        key = given[0]
        if key == "to":
            if start is None:
                start = np.zeros(3)
            value = self._coords(obj["to"], f"{path}.to", tips=True) - start
            if isinstance(obj.get("from"), str) and isinstance(obj["to"], str):
                how = f"{obj['to']} − {obj['from']}"
        elif key == "dir":
            value = self._direction(obj["dir"], f"{path}.dir")
        else:
            parts = obj[key]
            for part in parts:
                if part not in self.vectors:
                    raise SpecError(f"unknown vector `{part}` (define it above this one)",
                                    f"{path}.{key}")
            vs = [self.vectors[p] for p in parts]
            value = np.cross(vs[0].value, vs[1].value) if key == "cross" else \
                np.sum([v.value for v in vs], axis=0)
            how = (" × " if key == "cross" else " + ").join(parts)
            if start is None:
                start = vs[0].start
        label = obj.get("label")
        if label is None:
            if isinstance(obj.get("from"), str) and obj.get("to") == name[len(obj["from"]):] \
                    and name == obj["from"] + str(obj.get("to")):
                label = f"\\overrightarrow{{{name}}}"
            else:
                label = vector_tex(name, self.theme.vectors)
        return Vector(name, np.zeros(3) if start is None else start, value, label,
                      obj.get("color"), obj.get("style", "normal"), obj.get("components", False),
                      how)

    def _line(self, name: str, raw: dict[str, Any]) -> Line:
        path = f"lines.{name}"
        if "path" in raw:
            pts = [self._coords(p, f"{path}.path", tips=True) for p in raw["path"]]
            text = "polyline " + " → ".join(_vec_text(p) for p in pts)
        elif "dir" in raw:
            p0 = self._coords(raw.get("point", [0, 0, 0]), f"{path}.point", tips=True)
            u = self._direction(raw["dir"], f"{path}.dir")
            t0, t1 = (self._value(t, f"{path}.t") for t in raw.get("t", [-1, 1]))
            pts = [p0 + t0 * u, p0 + t1 * u]
            text = f"line r = {_vec_text(p0)} + t·{_vec_text(u)}"
        else:
            pts = [self._coords(raw[k], f"{path}.{k}", tips=True) for k in ("from", "to")]
            text = f"segment {_vec_text(pts[0])} → {_vec_text(pts[1])}, length " \
                   f"{_num(float(np.linalg.norm(pts[1] - pts[0])))}"
        return Line(name, pts, raw.get("label"), raw.get("color"), raw.get("style", "helper"),
                    text)

    def _plane(self, name: str, raw: dict[str, Any]) -> Plane:
        path = f"planes.{name}"
        label = raw.get("label", expr.name_tex(name))
        color = raw.get("color")
        if "span" in raw:
            a, b = (self._direction(v, f"{path}.span") for v in raw["span"])
            first = raw["span"][0]
            default = self.vectors[first].start if isinstance(first, str) else np.zeros(3)
            o = self._coords(raw["from"], f"{path}.from", tips=True) if "from" in raw \
                else default
            n = np.cross(a, b)
            if np.linalg.norm(n) < 1e-12:
                raise SpecError("the two vectors are parallel: they span no plane",
                                f"{path}.span")
            corners = [o, o + a, o + a + b, o + b]
            return Plane(name, corners, n, o, label, color,
                         f"parallelogram, area {_num(float(np.linalg.norm(n)))}; "
                         f"plane {_coordinate_form(n, o)}", bounded=True)
        if "corners" in raw:
            corners = [self._coords(p, f"{path}.corners", tips=True) for p in raw["corners"]]
            n = np.cross(corners[1] - corners[0], corners[2] - corners[0])
            if np.linalg.norm(n) < 1e-12:
                raise SpecError("the first three corners are on one line", f"{path}.corners")
            return Plane(name, corners, n, corners[0], label, color,
                         f"polygon in the plane {_coordinate_form(n, corners[0])}", bounded=True)
        if "through" in raw:
            pts = [self._coords(p, f"{path}.through", tips=True) for p in raw["through"]]
            n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
            if np.linalg.norm(n) < 1e-12:
                raise SpecError("the three points are on one line: no single plane",
                                f"{path}.through")
            centre = np.mean(pts, axis=0)
        else:
            centre = self._coords(raw["point"], f"{path}.point", tips=True)
            n = self._direction(raw["normal"], f"{path}.normal")
            if np.linalg.norm(n) < 1e-12:
                raise SpecError("the normal is the zero vector", f"{path}.normal")
            pts = [centre]
        u, v = _plane_basis(n)
        if "size" in raw:
            size = raw["size"] if isinstance(raw["size"], list) else [raw["size"]] * 2
            su, sv = (self._value(s, f"{path}.size") / 2 for s in size)
        else:  # around the given points, or 2 × 2 around a lone point
            su = max([abs(float((p - centre) @ u)) for p in pts] + [0.5]) * 1.4 + 0.3
            sv = max([abs(float((p - centre) @ v)) for p in pts] + [0.5]) * 1.4 + 0.3
        corners = [centre + a * su * u + b * sv * v for a, b in ((-1, -1), (1, -1), (1, 1),
                                                               (-1, 1))]
        return Plane(name, corners, n, centre, label, color,
                     f"plane {_coordinate_form(n, centre)}, n = {_vec_text(n)}", bounded=False)

    def _angle(self, name: str, raw: Any) -> Angle:
        path = f"angles.{name}"
        obj = raw if isinstance(raw, dict) else {"between": raw}
        a, b = obj["between"]
        for v in (a, b):
            if v not in self.vectors:
                raise SpecError(f"unknown vector `{v}`", path)
        va, vb = self.vectors[a], self.vectors[b]
        if np.linalg.norm(np.cross(va.value, vb.value)) < 1e-12:
            raise SpecError(f"`{a}` and `{b}` are parallel: no angle to draw", path)
        return Angle(name, va.start, va.value, vb.value,
                     obj.get("label", expr.name_tex(name)))

    def _solid(self, name: str, raw: dict[str, Any]) -> Solid:
        path = f"solids.{name}"
        label, color = raw.get("label"), raw.get("color")
        if "box" in raw:
            a, b = (self._coords(c, f"{path}.box") for c in raw["box"])
            return Solid(name, "box", np.minimum(a, b), np.maximum(a, b), label, color)
        kind = "cylinder" if "cylinder" in raw else "sphere"
        body = raw[kind]
        r = self._value(body["radius"], f"{path}.{kind}.radius")
        h = self._value(body.get("height", 0), f"{path}.{kind}.height")
        if r <= 0 or (kind == "cylinder" and h <= 0):
            raise SpecError("radius and height are positive", f"{path}.{kind}")
        centre = self._coords(body.get("center", [0, 0, 0]), f"{path}.{kind}.center", tips=True)
        return Solid(name, kind, centre, np.array([r, h, 0.0]), label, color)

    def _axes(self, raw: Any) -> Axes | None:
        if raw is False:
            return None
        obj = raw if isinstance(raw, dict) else {}
        pts = np.array(self._extent_points(with_frames=True))
        lo = np.minimum(pts.min(axis=0), 0) * 1.15
        hi = np.maximum(pts.max(axis=0), 0) * 1.2
        hi = np.maximum(hi, 0.4 * max(float(hi.max()), 1.0))
        if "length" in obj:
            length = obj["length"]
            length = length if isinstance(length, list) else [length] * 3
            hi = np.array([self._value(v, "axes.length") for v in length])
        return Axes(lo, hi, obj.get("labels", ["x", "y", "z"]))

    # -- layout ------------------------------------------------------------------------

    def _extent_points(self, with_frames: bool = False) -> list[np.ndarray]:
        pts: list[np.ndarray] = [np.zeros(3)]
        pts += [p.at for p in self.points.values()]
        for v in self.vectors.values():
            pts += [v.start, v.tip]
        for ln in self.lines.values():
            pts += ln.points
        for pl in self.planes.values():
            pts += pl.corners
        for s in self.solids.values():
            if s.kind == "box":
                pts += [s.a, s.b]
            else:
                r, h = s.b[0], s.b[1]
                lo = s.a - np.array([r, r, r if s.kind == "sphere" else 0])
                hi = s.a + np.array([r, r, r if s.kind == "sphere" else h])
                pts += [lo, hi]
        return pts

    @property
    def size(self) -> float:
        """The scene's extent in units, for sizes relative to it."""
        pts = np.array(self._extent_points())
        return max(float(np.max(pts.max(axis=0) - pts.min(axis=0))), 1.0)

    def _fit(self) -> None:
        pts = self._extent_points()
        if self.axes:
            pts += [np.diag(self.axes.hi)[k] for k in range(3)]
            pts += [np.diag(self.axes.lo)[k] for k in range(3)]
        paper = self.projection(np.array(pts))
        span = paper.max(axis=0) - paper.min(axis=0)
        self.projection.scale = min(FIT[0] / max(span[0], 1e-9), FIT[1] / max(span[1], 1e-9),
                                    MAX_SCALE)

    def frame_vectors(self, p: Point) -> list[tuple[str, np.ndarray]]:
        """A point's local unit vectors and their labels."""
        x, y, z = p.at
        phi = math.atan2(y, x)
        e_phi = np.array([-math.sin(phi), math.cos(phi), 0.0])
        if p.frame == "cylindrical":
            return [("\\rho", np.array([math.cos(phi), math.sin(phi), 0.0])),
                    ("\\varphi", e_phi), ("z", np.array([0.0, 0.0, 1.0]))]
        r = float(np.linalg.norm(p.at))
        theta = math.acos(z / r) if r else 0.0
        e_r = p.at / r if r else np.array([0.0, 0.0, 1.0])
        e_theta = np.array([math.cos(theta) * math.cos(phi), math.cos(theta) * math.sin(phi),
                            -math.sin(theta)])
        return [("r", e_r), ("\\vartheta", e_theta), ("\\varphi", e_phi)]


# -- info ------------------------------------------------------------------------------

def _info(scene: Scene) -> dict[str, Info]:
    info: dict[str, Info] = {}
    for p in scene.points.values():
        text = f"point {p.name} = {_vec_text(p.at)}"
        x, y, z = p.at
        phi = math.degrees(math.atan2(y, x))
        if p.frame == "cylindrical":
            text += f"; ρ = {_num(math.hypot(x, y))}, φ = {_num(phi)}°, z = {_num(z)}"
        elif p.frame == "spherical":
            r = float(np.linalg.norm(p.at))
            theta = math.degrees(math.acos(z / r)) if r else 0.0
            text += f"; r = {_num(r)}, θ = {_num(theta)}°, φ = {_num(phi)}°"
        info[p.name] = Info(p.name, text)
    for v in scene.vectors.values():
        given = f"{v.how} = " if v.how else ""
        text = f"vector {v.name} = {given}{_vec_text(v.value)}, " \
               f"|{v.name}| = {_num(float(np.linalg.norm(v.value)))}"
        if np.any(v.start):
            text += f", from {_vec_text(v.start)}"
        info[v.name] = Info(v.name, text)
    for ln in scene.lines.values():
        info[ln.name] = Info(ln.name, ln.text)
    for pl in scene.planes.values():
        info[pl.name] = Info(pl.name, pl.text)
    for a in scene.angles.values():
        info[a.name] = Info(a.name, f"angle {_num(a.degrees)}°")
    for s in scene.solids.values():
        if s.kind == "box":
            d = s.b - s.a
            text = f"box {_num(d[0])} × {_num(d[1])} × {_num(d[2])} from {_vec_text(s.a)}"
        elif s.kind == "cylinder":
            text = f"cylinder r = {_num(s.b[0])}, h = {_num(s.b[1])}, base at {_vec_text(s.a)}"
        else:
            text = f"sphere r = {_num(s.b[0])} at {_vec_text(s.a)}"
        info[s.name] = Info(s.name, text)
    if scene.axes:
        info["axes"] = Info("axes", "right-handed " + ", ".join(scene.axes.labels))
    return info


# -- TeX -------------------------------------------------------------------------------

class Drawing:
    """The TikZ for a scene, element by element."""

    def __init__(self, scene: Scene):
        self.scene = scene
        self.proj = scene.projection
        theme = scene.theme
        self.colors: dict[str, str] = {"napkinink": INK, "napkinhelper": theme.helper,
                                       "napkinaccent": theme.accent}
        self.centre = self.proj(np.mean(scene._extent_points(), axis=0))
        self.attached = self._attachments()
        self.lines: list[np.ndarray] = []  # on paper, all that's drawn (see `tex`)
        self.labels: placement.Scene | None = None

    def _attachments(self) -> dict[tuple[float, ...], list[np.ndarray]]:
        """Per point in space, the paper directions drawn things leave it in,
        so that a label there can go between them."""
        s = self.scene
        out: dict[tuple[float, ...], list[np.ndarray]] = {}

        def add(at: np.ndarray, direction: np.ndarray) -> None:
            if np.linalg.norm(direction) > 1e-9:
                out.setdefault(_key(at), []).append(direction)

        for v in s.vectors.values():
            d = self.proj(v.value)
            add(v.start, d)
            add(v.tip, -d)
            add(v.tip, d)  # its label
        for ln in s.lines.values():
            for a, b in itertools.pairwise(ln.points):
                add(a, self.proj(b - a))
                add(b, self.proj(a - b))
        for p in s.points.values():
            if p.frame:
                add(p.at, self.proj(np.array([0.0, 0.0, -p.at[2]])))  # down to its foot
                if p.frame == "spherical":
                    add(p.at, self.proj(-p.at))  # back to the origin
                for _, e in s.frame_vectors(p):
                    add(p.at, self.proj(e))
        return out

    def color(self, value: int | str | None, default: str = "napkinink") -> str:
        if value is None:
            return default
        name = f"napkinc{value}"
        self.colors[name] = palette_color(value, self.scene.theme, INK)
        return name

    def pt(self, p: np.ndarray) -> str:
        x, y = self.proj(p)
        return f"({x:.3f},{y:.3f})"

    def path(self, *points: np.ndarray) -> str:
        """A drawn polyline through points in space, which labels keep clear of."""
        if self.labels is None:
            self.lines.append(np.array([self.proj(p) for p in points]))
        return " -- ".join(self.pt(p) for p in points)

    def label(self, at: np.ndarray, text: str | None, direction: np.ndarray,
              color: str = "napkinink") -> str:
        """A label beside `at` (3D): towards the paper direction `direction`, or
        the next side round that keeps it off the lines and earlier labels."""
        if not text or self.labels is None:
            return ""
        prefer = complex(*direction) if np.any(direction) else complex(1, 1)
        _, anchor = self.labels.place([(tuple(self.proj(at)), a)
                                       for a in placement.around(prefer)],
                                      placement.text_size(text))
        return (f"\\node[anchor={anchor}, font=\\small, text={color}, "
                f"inner sep=1.5pt] at {self.pt(at)} {{${text}$}};")

    def centred(self, at: np.ndarray, text: str) -> str:
        """A label centred on `at` (3D), which later labels keep clear of."""
        if self.labels is not None:
            self.labels.labels.append(placement.label_box(
                tuple(self.proj(at)), placement.text_size(text), "center"))
        return f"\\node[font=\\small] at {self.pt(at)} {{${text}$}};"

    def outward(self, p: np.ndarray) -> np.ndarray:
        """Paper direction from the scene's centre to p."""
        return self.proj(p) - self.centre

    def tex(self) -> str:
        # Labels go where nothing else is: a first pass records the lines drawn.
        self.body()
        self.labels = placement.Scene(lines=self.lines)
        body = self.body()
        lines = [tex_color(n, c) for n, c in self.colors.items()]
        lines.append("\\begin{tikzpicture}")
        if self.scene.title:
            x, top = self._title_at()
            lines.append(f"\\node[anchor=south] at ({x:.3f},{top:.3f}) {{{self.scene.title}}};")
        lines += body
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def body(self) -> list[str]:
        s = self.scene
        body: list[str] = []
        for pl in s.planes.values():
            body += self.plane(pl)
        for so in s.solids.values():
            body += self.solid(so)
        if s.axes:
            body += self.axes(s.axes)
        for ln in s.lines.values():
            body += self.line(ln)
        for v in s.vectors.values():
            if v.components:
                body += self.components(v)
        for a in s.angles.values():
            body += self.angle(a)
        for p in s.points.values():
            if p.frame:
                body += self.frame(p)
        for v in s.vectors.values():
            body += self.vector(v)
        for p in s.points.values():
            body += self.point(p)
        return body

    def _title_at(self) -> tuple[float, float]:
        """Centred above everything drawn, axis labels included."""
        s = self.scene
        paper = [self.proj(q) for q in s._extent_points()]
        if s.axes:
            for k in range(3):
                paper.append(self.proj(np.eye(3)[k] * s.axes.lo[k]))
                paper.append(self.proj(np.eye(3)[k] * s.axes.hi[k]) + np.array([0.0, 0.45]))
        pts = np.array(paper)
        return float(pts[:, 0].min() + pts[:, 0].max()) / 2, float(pts[:, 1].max()) + 0.35

    def scope(self, name: str, inner: list[str]) -> list[str]:
        return [f"\\begin{{scope}}[napkin id={name}]", *[i for i in inner if i],
                "\\end{scope}"]

    def axes(self, ax: Axes) -> list[str]:
        out = []
        for k, label in enumerate(ax.labels):
            e = np.eye(3)[k]
            tip = e * ax.hi[k]
            out.append(f"\\draw[-{{Stealth[length=2mm]}}, line width=0.5pt] "
                       f"{self.path(e * ax.lo[k], tip)};")
            out.append(self.label(tip, label, self.proj(e)))
        return self.scope("axes", out)

    def vector(self, v: Vector) -> list[str]:
        color = self.color(v.color)
        direction = self.proj(v.value)
        return self.scope(v.name, [
            f"\\draw[{HEAD}, {VECTOR_STYLES[v.style]}, draw={color}] "
            f"{self.path(v.start, v.tip)};",
            self.label(v.tip, v.label, direction, color)])

    def components(self, v: Vector) -> list[str]:
        """Dashed lines from the tip down to the xy plane and over to the axes,
        with the components named on the axes (a_x, a_y, a_z)."""
        o, (x, y, z) = v.start, v.value
        corner = o + np.array([x, y, 0])
        pts = [(o + np.array([x, 0, 0]), corner), (o + np.array([0, y, 0]), corner),
               (corner, v.tip), (o + np.array([0, 0, z]), v.tip)]
        out = [f"\\draw[{LINE_STYLES['helper']}, draw=napkinhelper] {self.path(a, b)};"
               for a, b in pts if np.linalg.norm(b - a) > 1e-9]
        base = expr.name_tex(v.name, euler=False).split("_")[0]
        for k, axis in enumerate("xyz"):
            if abs(v.value[k]) < 1e-9:
                continue
            at = o + np.eye(3)[k] * v.value[k]
            d = self.proj(np.eye(3)[k])
            side = np.array([-d[1], d[0]])  # across the axis, away from the dashed line
            if side @ self.proj((corner if k < 2 else v.tip) - at) > 0:
                side = -side
            out.append(self.label(at, f"{base}_{axis}", side))
        return self.scope(v.name, out)

    def line(self, ln: Line) -> list[str]:
        color = self.color(ln.color, "napkinhelper" if ln.style == "helper" else "napkinink")
        out = [f"\\draw[{LINE_STYLES[ln.style]}, draw={color}] {self.path(*ln.points)};"]
        if ln.label:
            a, b = ln.points[len(ln.points) // 2 - 1], ln.points[len(ln.points) // 2]
            mid = (a + b) / 2
            d = self.proj(b) - self.proj(a)
            normal = np.array([-d[1], d[0]])
            if normal @ self.outward(mid) < 0:
                normal = -normal
            text = "napkinink" if ln.style == "helper" else color
            out.append(self.label(mid, ln.label, normal, text))
        return self.scope(ln.name, out)

    def plane(self, pl: Plane) -> list[str]:
        color = self.color(pl.color, "napkinaccent")
        outline = self.path(*pl.corners, pl.corners[0])
        out = [f"\\fill[{color}, opacity=0.13] {outline} -- cycle;",
               f"\\draw[napkinhelper, line width=0.5pt] {outline} -- cycle;"]
        if pl.label:
            out.append(self.centred(pl.label_at, pl.label))
        return self.scope(pl.name, out)

    def angle(self, a: Angle) -> list[str]:
        r = ARC * min(np.linalg.norm(a.u), np.linalg.norm(a.v))
        u = a.u / np.linalg.norm(a.u)
        w = a.v - (a.v @ u) * u
        w /= np.linalg.norm(w)
        total = math.radians(a.degrees)
        steps = np.linspace(0, total, 24)
        arc = [a.at + r * (math.cos(t) * u + math.sin(t) * w) for t in steps]
        mid = a.at + 1.45 * r * (math.cos(total / 2) * u + math.sin(total / 2) * w)
        return self.scope(a.name, [f"\\draw[line width=0.5pt] {self.path(*arc)};",
                                   self.centred(mid, a.label) if a.label else ""])

    def point(self, p: Point) -> list[str]:
        outward = self.outward(p.at)
        prefer = outward if np.linalg.norm(outward) > 1e-9 else np.array([1.0, 1.0])
        return self.scope(p.name, [
            f"\\fill[napkinink] {self.pt(p.at)} circle (1.6pt);",
            self.label(p.at, p.label, _free(self.attached.get(_key(p.at), []), prefer))])

    def frame(self, p: Point) -> list[str]:
        """The construction of a point's coordinates and its local unit vectors."""
        s = self.scene
        x, y, z = p.at
        foot = np.array([x, y, 0.0])
        o = np.zeros(3)
        phi = math.atan2(y, x)
        helper = f"{LINE_STYLES['helper']}, draw=napkinhelper"
        rho = math.hypot(x, y)
        out = [f"\\draw[{helper}] {self.path(p.at, foot)};",
               f"\\draw[{helper}] {self.path(o, foot)};"]
        arc_r = 0.35 * max(rho, 1e-9)
        arc = [arc_r * np.array([math.cos(t), math.sin(t), 0]) for t in np.linspace(0, phi, 20)]
        out.append(f"\\draw[line width=0.5pt] {self.path(*arc)};")
        mid = 1.45 * arc_r * np.array([math.cos(phi / 2), math.sin(phi / 2), 0])
        out.append(self.centred(mid, "\\varphi"))
        if p.frame == "spherical":
            r = float(np.linalg.norm(p.at))
            out.append(f"\\draw[{helper}] {self.path(o, p.at)};")
            theta = math.acos(z / r) if r else 0.0
            tr = 0.3 * r
            radial = np.array([math.cos(phi), math.sin(phi), 0])
            arc = [tr * (math.cos(t) * np.array([0, 0, 1.0]) + math.sin(t) * radial)
                   for t in np.linspace(0, theta, 20)]
            out.append(f"\\draw[line width=0.5pt] {self.path(*arc)};")
            mid = 1.45 * tr * (math.cos(theta / 2) * np.array([0, 0, 1.0])
                               + math.sin(theta / 2) * radial)
            out.append(self.centred(mid, "\\vartheta"))
        length = FRAME * s.size
        for sub, e in s.frame_vectors(p):
            tip = p.at + length * e
            out.append(f"\\draw[{HEAD}, line width=1.1pt, draw=napkinaccent] "
                       f"{self.path(p.at, tip)};")
            out.append(self.label(tip, f"{vector_tex('e', s.theme.vectors)}_{{{sub}}}",
                                  self.proj(e), "napkinaccent"))
        return self.scope(p.name, out)

    def solid(self, so: Solid) -> list[str]:
        color = self.color(so.color, "napkinaccent")
        if so.kind == "box":
            out = self.box(so, color)
        elif so.kind == "cylinder":
            out = self.cylinder(so, color)
        else:
            out = self.sphere(so, color)
        if so.label:
            top = max(self._solid_points(so), key=lambda q: self.proj(q)[1] + self.proj(q)[0])
            out.append(self.label(top, so.label, np.array([1.0, 1.0])))
        return self.scope(so.name, out)

    def _solid_points(self, so: Solid) -> list[np.ndarray]:
        if so.kind == "box":
            return [np.array([so.a[0] if i & 1 == 0 else so.b[0],
                              so.a[1] if i & 2 == 0 else so.b[1],
                              so.a[2] if i & 4 == 0 else so.b[2]]) for i in range(8)]
        r, h = so.b[0], so.b[1]
        ring = [so.a + r * np.array([math.cos(t), math.sin(t), 0])
                for t in np.linspace(0, 2 * math.pi, 16)]
        if so.kind == "cylinder":
            up = np.array([0, 0, h])
            return ring + [q + up for q in ring]
        up = np.array([0, 0, r])
        return [*ring, so.a + up, so.a - up]

    def box(self, so: Solid, color: str) -> list[str]:
        corners = self._solid_points(so)
        toward = self.proj.toward
        faces = []  # (outward normal, corner indices in order)
        for axis in range(3):
            bit = 1 << axis
            others = [b for b in (1, 2, 4) if b != bit]
            for side in (0, bit):
                quad = [side, side | others[0], side | others[0] | others[1], side | others[1]]
                n = np.eye(3)[axis] * (1 if side else -1)
                faces.append((n, quad))
        visible = {i: n @ toward > 1e-9 for i, (n, _) in enumerate(faces)}
        out = []
        for i, (_, quad) in enumerate(faces):
            if visible[i]:
                path = " -- ".join(self.pt(corners[k]) for k in quad)
                out.append(f"\\fill[{color}, opacity=0.08] {path} -- cycle;")
        edges = {}
        for i, (_, quad) in enumerate(faces):
            for a, b in zip(quad, quad[1:] + quad[:1]):
                edges.setdefault(frozenset((a, b)), []).append(i)
        for edge, fs in edges.items():
            a, b = sorted(edge)
            hidden = not any(visible[f] for f in fs)
            style = "dashed, line width=0.4pt, draw=napkinhelper" if hidden else \
                "line width=0.6pt, draw=napkinink"
            out.append(f"\\draw[{style}] {self.path(corners[a], corners[b])};")
        return out

    def _ellipse(self, centre: np.ndarray, r: float, start: float, end: float) -> str:
        ts = np.linspace(start, end, max(8, int(abs(end - start) / (2 * math.pi) * 64)))
        return self.path(*(centre + r * np.array([math.cos(t), math.sin(t), 0]) for t in ts))

    def _front(self) -> float:
        """The angle (in the xy plane) of the circle point nearest the viewer."""
        t = self.proj.toward
        return math.atan2(t[1], t[0])

    def cylinder(self, so: Solid, color: str) -> list[str]:
        r, h = so.b[0], so.b[1]
        bottom, top = so.a, so.a + np.array([0, 0, h])
        front = self._front()
        a, b = front - math.pi / 2, front + math.pi / 2  # the silhouette generators
        seen, unseen = (top, bottom) if self.proj.toward[2] >= 0 else (bottom, top)
        out = [f"\\fill[{color}, opacity=0.08] {self._ellipse(bottom, r, a, b)} -- "
               f"{self._ellipse(top, r, b, a)} -- cycle;",
               f"\\draw[line width=0.6pt] {self._ellipse(seen, r, 0, 2 * math.pi)} -- cycle;",
               f"\\draw[line width=0.6pt] {self._ellipse(unseen, r, a, b)};",
               f"\\draw[dashed, line width=0.4pt, draw=napkinhelper] "
               f"{self._ellipse(unseen, r, b, a + 2 * math.pi)};"]
        for t in (a, b):
            rim = np.array([math.cos(t), math.sin(t), 0]) * r
            out.append(f"\\draw[line width=0.6pt] {self.path(bottom + rim, top + rim)};")
        return out

    def sphere(self, so: Solid, color: str) -> list[str]:
        r = so.b[0]
        cx, cy = self.proj(so.a)
        radius = r * self.proj.scale
        front = self._front()
        a, b = front - math.pi / 2, front + math.pi / 2
        return [f"\\fill[{color}, opacity=0.08] ({cx:.3f},{cy:.3f}) circle ({radius:.3f});",
                f"\\draw[line width=0.6pt] ({cx:.3f},{cy:.3f}) circle ({radius:.3f});",
                f"\\draw[line width=0.5pt] {self._ellipse(so.a, r, a, b)};",
                f"\\draw[dashed, line width=0.4pt, draw=napkinhelper] "
                f"{self._ellipse(so.a, r, b, a + 2 * math.pi)};"]


class Geo3d(Component):
    kind = "geo3d"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Scene(spec, Theme())
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=_info(Scene(spec, theme)), svg=await self.viewer_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Drawing(Scene(spec, theme)).tex()
