"""geo2d: planar sketches drawn to scale: points and charges, wires with arcs,
vectors, dimension lines, regions, angles and coordinate frames.

The figures of field problems and geometry tasks: where the charges sit, how a
conductor runs, which side of an interface is which material, the vector that
crosses it. Everything is given in the problem's own coordinates, so lengths
and angles are true and a click reports them; napkin scales the scene to the
page and places the labels where nothing else is (two passes, as in geo3d).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .. import expr, placement
from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered, tex_text
from .plot import INK, palette_color, params_env, parse_expr

FIT = (9.0, 7.0)  # cm: the scene is scaled into this box ...
MAX_SCALE = 2.0  # ... at no more than this many cm per unit
SECTIONS = ("points", "paths", "vectors", "dims", "regions", "angles", "texts", "frames")
LINE_STYLES = {"solid": "line width=0.6pt", "bold": "line width=1.2pt",
               "thin": "line width=0.4pt", "dashed": "dashed, line width=0.6pt",
               "helper": "dashed, line width=0.5pt, draw=napkinhelper"}
VECTOR_STYLES = {"normal": "line width=0.9pt", "bold": "line width=1.4pt",
                 "thin": "line width=0.6pt"}
HEAD = "Stealth[length=2.4mm, width=1.7mm]"
MARKS = ("dot", "charge", "open", "out", "in", "none")
FRAME_DIRS = {"right": (1, 0), "left": (-1, 0), "up": (0, 1), "down": (0, -1)}
ARC_STEP = 4.0  # degrees between the samples of an arc (extent, labels, length)
HATCH = (0.2, 0.16)  # cm: spacing and length of the ticks that mark a side
MARK_GAP = {"dot": 0.03, "charge": 0.08, "open": 0.05, "out": 0.1, "in": 0.1}  # cm: a mark's size


def _num(v: float) -> str:
    v = 0.0 if abs(v) < 1e-12 else v
    return f"{v:.4g}"


def _pair(p: np.ndarray) -> str:
    return f"({_num(p[0])}, {_num(p[1])})"


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else np.array([1.0, 0.0])


@dataclass
class Point:
    name: str
    at: np.ndarray
    label: str | None
    mark: str
    color: Any


@dataclass
class Path:
    """A polyline with arcs: `pts` are samples (straight runs are exact), `tikz`
    the drawing commands in units, filled in by the scene."""

    name: str
    pts: np.ndarray
    tikz: list[tuple[str, Any]]  # ("move"|"line", point) or ("arc", (centre, r, a0, a1))
    closed: bool
    style: str
    color: Any
    arrow: str | float | None
    label: str | None
    label_at: float
    hatch: str | None

    @property
    def length(self) -> float:
        d = np.diff(self.pts, axis=0)
        return float(np.hypot(d[:, 0], d[:, 1]).sum())

    def at(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        """The point a share t of the length along, and the direction there."""
        d = np.diff(self.pts, axis=0)
        seg = np.hypot(d[:, 0], d[:, 1])
        goal, k = t * seg.sum(), 0
        while k < len(seg) - 1 and goal > seg[k]:
            goal -= seg[k]
            k += 1
        u = d[k] / seg[k] if seg[k] > 0 else np.array([1.0, 0.0])
        return self.pts[k] + u * min(goal, seg[k]), u


@dataclass
class Vector:
    name: str
    start: np.ndarray
    value: np.ndarray
    label: str | None
    color: Any
    style: str
    components: bool

    @property
    def tip(self) -> np.ndarray:
        return self.start + self.value


@dataclass
class Dim:
    name: str
    a: np.ndarray
    b: np.ndarray
    offset: float
    label: str | None
    color: Any


@dataclass
class Region:
    name: str
    corners: np.ndarray | None  # a polygon, or None for a circle
    circle: tuple[np.ndarray, float] | None
    fill: str
    color: Any
    label: str | None
    label_at: np.ndarray

    @property
    def area(self) -> float:
        if self.circle is not None:
            return math.pi * self.circle[1] ** 2
        x, y = self.corners[:, 0], self.corners[:, 1]
        return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


@dataclass
class Angle:
    name: str
    at: np.ndarray
    a0: float  # degrees, counter-clockwise from +x
    a1: float  # a0 < a1, the arc sweeps from a0 to a1
    label: str | None
    right: bool
    radius: float | None  # units; None: a fixed size on paper
    color: Any

    @property
    def degrees(self) -> float:
        return self.a1 - self.a0


@dataclass
class Text:
    name: str
    at: np.ndarray
    text: str
    color: Any


@dataclass
class Frame:
    name: str
    at: np.ndarray
    axes: list[tuple[str, str]]  # (direction, label): right/left/up/down/out/in
    size: float  # cm on paper


@dataclass
class Scene:
    """A spec, checked, with every element in the problem's coordinates."""

    spec: dict[str, Any]
    theme: Theme
    points: dict[str, Point] = field(default_factory=dict)
    paths: dict[str, Path] = field(default_factory=dict)
    vectors: dict[str, Vector] = field(default_factory=dict)
    dims: dict[str, Dim] = field(default_factory=dict)
    regions: dict[str, Region] = field(default_factory=dict)
    angles: dict[str, Angle] = field(default_factory=dict)
    texts: dict[str, Text] = field(default_factory=dict)
    frames: dict[str, Frame] = field(default_factory=dict)

    def __post_init__(self) -> None:
        spec = self.spec
        self.env = params_env(spec)
        self.title = spec.get("title")
        names: dict[str, str] = {}
        for section in SECTIONS:
            for name in spec.get(section, {}):
                if name in names:
                    raise SpecError(f"`{name}` is both in {names[name]} and in {section}; "
                                    "names are ids, rename one", f"{section}.{name}")
                names[name] = section
        for n, raw in spec.get("points", {}).items():
            self.points[n] = self._point(n, raw)
        for n, raw in spec.get("vectors", {}).items():
            self.vectors[n] = self._vector(n, raw)
        for n, raw in spec.get("paths", {}).items():
            self.paths[n] = self._path(n, raw)
        self.dims = {n: self._dim(n, raw) for n, raw in spec.get("dims", {}).items()}
        self.regions = {n: self._region(n, raw) for n, raw in spec.get("regions", {}).items()}
        self.angles = {n: self._angle(n, raw) for n, raw in spec.get("angles", {}).items()}
        self.texts = {n: self._text(n, raw) for n, raw in spec.get("texts", {}).items()}
        self.frames = {n: self._frame(n, raw) for n, raw in spec.get("frames", {}).items()}
        if not any((self.points, self.paths, self.vectors, self.regions)):
            raise SpecError("nothing to draw: give points, paths, vectors or regions")
        self.scale = self._fit(spec.get("scale"))

    # -- parsing -----------------------------------------------------------------------

    def _value(self, raw: Any, path: str) -> float:
        value = parse_expr(raw, path, set(self.env)).value(self.env)
        if not math.isfinite(value):
            raise SpecError("evaluates to a non-finite number", path)
        return value

    def _coords(self, raw: Any, path: str) -> np.ndarray:
        """[x, y], {pol: [r, φ°]} (optionally `from` a point), a point's name or a
        vector's name (its tip)."""
        if isinstance(raw, str):
            if raw in self.points:
                return self.points[raw].at
            if raw in self.vectors:
                return self.vectors[raw].tip
            known = sorted(self.points) + sorted(self.vectors)
            raise SpecError(f"unknown point `{raw}`" + (f" (known: {', '.join(known)})"
                                                         if known else ""), path)
        if isinstance(raw, dict):
            if "pol" not in raw:
                raise SpecError("expected [x, y], {pol: [r, φ°]} or a point's name", path)
            r, phi = (self._value(v, f"{path}.pol") for v in raw["pol"])
            base = self._coords(raw["from"], f"{path}.from") if "from" in raw \
                else np.zeros(2)
            return base + r * np.array([math.cos(math.radians(phi)),
                                        math.sin(math.radians(phi))])
        if not isinstance(raw, list) or len(raw) != 2:
            raise SpecError("expected [x, y], {pol: [r, φ°]} or a point's name", path)
        return np.array([self._value(v, path) for v in raw])

    def _direction(self, raw: Any, path: str) -> np.ndarray:
        """[dx, dy], a vector's name (its value) or an angle in degrees."""
        if isinstance(raw, str) and raw in self.vectors:
            return self.vectors[raw].value
        if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw not in self.points):
            a = math.radians(self._value(raw, path))
            return np.array([math.cos(a), math.sin(a)])
        return self._coords(raw, path)

    def _point(self, name: str, raw: Any) -> Point:
        path = f"points.{name}"
        obj = raw if isinstance(raw, dict) and "at" in raw else {"at": raw}
        mark = obj.get("mark", "dot")
        if mark not in MARKS:
            raise SpecError(f"unknown mark `{mark}` (one of {', '.join(MARKS)})", f"{path}.mark")
        return Point(name, self._coords(obj["at"], path), obj.get("label", expr.name_tex(name)),
                     mark, obj.get("color"))

    def _vector(self, name: str, raw: Any) -> Vector:
        path = f"vectors.{name}"
        obj = raw if isinstance(raw, dict) else {"dir": raw}
        start = self._coords(obj["from"], f"{path}.from") if "from" in obj else np.zeros(2)
        if ("to" in obj) == ("dir" in obj):
            raise SpecError("give `to` (the tip) or `dir` (the vector), one of them", path)
        if "to" in obj:
            value = self._coords(obj["to"], f"{path}.to") - start
        else:
            value = self._coords(obj["dir"], f"{path}.dir")
        if np.linalg.norm(value) < 1e-12:
            raise SpecError("the vector has length 0", path)
        style = obj.get("style", "normal")
        if style not in VECTOR_STYLES:
            raise SpecError(f"unknown style `{style}` ({', '.join(VECTOR_STYLES)})",
                            f"{path}.style")
        label = obj.get("label", f"\\vec {expr.name_tex(name)}")
        return Vector(name, start, value, label, obj.get("color"), style,
                      bool(obj.get("components", False)))

    def _path(self, name: str, raw: dict[str, Any]) -> Path:
        path = f"paths.{name}"
        if "circle" in raw:
            c = raw["circle"]
            centre = self._coords(c["center"], f"{path}.circle.center")
            r = self._value(c["radius"], f"{path}.circle.radius")
            start = centre + np.array([r, 0.0])
            items: list[Any] = [start, {"around": centre, "by": 360.0}]
            closed = True
        elif "path" in raw:
            items, closed = raw["path"], bool(raw.get("closed", False))
        elif "from" in raw and "to" in raw:
            items, closed = [raw["from"], raw["to"]], False
        else:
            raise SpecError("expected {from, to}, {path: [...]} or {circle: {center, radius}}",
                            path)
        pts: list[np.ndarray] = []
        tikz: list[tuple[str, Any]] = []
        for k, item in enumerate(items):
            where = f"{path}.path[{k}]"
            if isinstance(item, dict) and "around" in item:
                if not pts:
                    raise SpecError("an arc continues the path: give a point before it", where)
                centre = item["around"] if isinstance(item["around"], np.ndarray) \
                    else self._coords(item["around"], f"{where}.around")
                by = item["by"] if isinstance(item["by"], float) \
                    else self._value(item["by"], f"{where}.by")
                rel = pts[-1] - centre
                r = float(np.linalg.norm(rel))
                if r < 1e-12:
                    raise SpecError("the arc's centre is the point it starts from", where)
                a0 = math.degrees(math.atan2(rel[1], rel[0]))
                n = max(2, math.ceil(abs(by) / ARC_STEP))
                for a in np.linspace(a0, a0 + by, n + 1)[1:]:
                    pts.append(centre + r * np.array([math.cos(math.radians(a)),
                                                      math.sin(math.radians(a))]))
                tikz.append(("arc", (centre, r, a0, a0 + by)))
            else:
                p = item if isinstance(item, np.ndarray) else self._coords(item, where)
                tikz.append(("line" if pts else "move", p))
                pts.append(p)
        if len(pts) < 2:
            raise SpecError("a path needs at least two points", path)
        if closed:
            pts.append(pts[0])
        style = raw.get("style", "solid")
        if style not in LINE_STYLES:
            raise SpecError(f"unknown style `{style}` ({', '.join(LINE_STYLES)})",
                            f"{path}.style")
        arrow = raw.get("arrow")
        if arrow is not None and not isinstance(arrow, (int, float)) \
                and arrow not in ("end", "start", "both", "mid"):
            raise SpecError("arrow: end, start, both, mid or a share of the length (0.3)",
                            f"{path}.arrow")
        hatch = raw.get("hatch")
        if hatch not in (None, "left", "right"):
            raise SpecError("hatch: left or right (of the direction the path runs)",
                            f"{path}.hatch")
        return Path(name, np.array(pts), tikz, closed, style, raw.get("color"), arrow,
                    raw.get("label"), float(raw.get("label_at", 0.5)), hatch)

    def _dim(self, name: str, raw: dict[str, Any]) -> Dim:
        path = f"dims.{name}"
        a, b = self._coords(raw["from"], f"{path}.from"), self._coords(raw["to"], f"{path}.to")
        if np.linalg.norm(b - a) < 1e-12:
            raise SpecError("a dimension needs two different points", path)
        offset = self._value(raw.get("offset", 0), f"{path}.offset")
        return Dim(name, a, b, offset, raw.get("label"), raw.get("color"))

    def _region(self, name: str, raw: dict[str, Any]) -> Region:
        path = f"regions.{name}"
        corners, circle = None, None
        if "rect" in raw:
            p, q = (self._coords(c, f"{path}.rect") for c in raw["rect"])
            corners = np.array([p, [q[0], p[1]], q, [p[0], q[1]]])
        elif "corners" in raw:
            corners = np.array([self._coords(c, f"{path}.corners") for c in raw["corners"]])
            if len(corners) < 3:
                raise SpecError("a polygon needs at least three corners", f"{path}.corners")
        elif "circle" in raw:
            c = raw["circle"]
            circle = (self._coords(c["center"], f"{path}.circle.center"),
                      self._value(c["radius"], f"{path}.circle.radius"))
        else:
            raise SpecError("expected {rect: [P, Q]}, {corners: [...]} or "
                            "{circle: {center, radius}}", path)
        fill = raw.get("fill", "shade")
        if fill not in ("shade", "hatch", "white", "none"):
            raise SpecError("fill: shade, hatch, white (covers what is below) or none",
                            f"{path}.fill")
        centre = circle[0] if circle else corners.mean(axis=0)
        at = self._coords(raw["label_at"], f"{path}.label_at") if "label_at" in raw else centre
        return Region(name, corners, circle, fill, raw.get("color"), raw.get("label"), at)

    def _angle(self, name: str, raw: dict[str, Any]) -> Angle:
        path = f"angles.{name}"
        at = self._coords(raw["at"], f"{path}.at")

        def side(key: str) -> float:
            """A side: towards a point (by name), along a vector or [dx, dy], or an
            angle in degrees."""
            v = raw[key]
            d = self.points[v].at - at if isinstance(v, str) and v in self.points \
                else self._direction(v, f"{path}.{key}")
            return math.degrees(math.atan2(d[1], d[0]))

        a0, a1 = side("from"), side("to")
        sweep = (a1 - a0) % 360
        if sweep > 180:  # the smaller angle between the two sides
            a0, sweep = a1, 360 - sweep
        radius = self._value(raw["radius"], f"{path}.radius") if "radius" in raw else None
        return Angle(name, at, a0, a0 + sweep, raw.get("label"), bool(raw.get("right")),
                     radius, raw.get("color"))

    def _text(self, name: str, raw: Any) -> Text:
        path = f"texts.{name}"
        return Text(name, self._coords(raw["at"], f"{path}.at"), str(raw["text"]),
                    raw.get("color"))

    def _frame(self, name: str, raw: dict[str, Any]) -> Frame:
        path = f"frames.{name}"
        axes = [(d, str(raw[d])) for d in ("right", "left", "up", "down", "out", "in")
                if d in raw]
        across = sum(d in raw for d in ("right", "left"))
        along = sum(d in raw for d in ("up", "down"))
        if across != 1 or along != 1 or ("out" in raw and "in" in raw):
            raise SpecError("a frame names one of right/left, one of up/down and at most "
                            "one of out/in", path)
        return Frame(name, self._coords(raw.get("at", [0, 0]), f"{path}.at"), axes,
                     float(raw.get("size", 0.7)))

    # -- extent ------------------------------------------------------------------------

    def extent_points(self) -> list[np.ndarray]:
        out: list[np.ndarray] = [p.at for p in self.points.values()]
        for pa in self.paths.values():
            out += list(pa.pts)
        for v in self.vectors.values():
            out += [v.start, v.tip]
        for d in self.dims.values():
            n = self.dim_normal(d) * d.offset
            out += [d.a + n, d.b + n]
        for r in self.regions.values():
            if r.circle is not None:
                c, rad = r.circle
                out += [c - rad, c + rad]
            else:
                out += list(r.corners)
        out += [t.at for t in self.texts.values()]
        out += [f.at for f in self.frames.values()]
        return out

    @staticmethod
    def dim_normal(d: Dim) -> np.ndarray:
        u = _unit(d.b - d.a)
        return np.array([-u[1], u[0]])

    def _fit(self, given: Any) -> float:
        if given is not None:
            return self._value(given, "scale")
        pts = np.array(self.extent_points())
        w, h = np.ptp(pts[:, 0]), np.ptp(pts[:, 1])
        return min(FIT[0] / w if w > 1e-9 else MAX_SCALE,
                   FIT[1] / h if h > 1e-9 else MAX_SCALE, MAX_SCALE)


# -- info ------------------------------------------------------------------------------

def _info(s: Scene) -> dict[str, Info]:
    info: dict[str, Info] = {}
    for p in s.points.values():
        r, phi = math.hypot(*p.at), math.degrees(math.atan2(p.at[1], p.at[0]))
        info[p.name] = Info(p.name, f"point {p.name} = {_pair(p.at)}; r = {_num(r)}, "
                                    f"φ = {_num(phi)}°")
    for pa in s.paths.values():
        what = "closed path" if pa.closed else "path"
        info[pa.name] = Info(pa.name, f"{what} {pa.name}, length {_num(pa.length)}, "
                                      f"from {_pair(pa.pts[0])} to {_pair(pa.pts[-1])}")
    for v in s.vectors.values():
        angle = math.degrees(math.atan2(v.value[1], v.value[0]))
        info[v.name] = Info(v.name, f"vector {v.name} = {_pair(v.value)}, |{v.name}| = "
                                    f"{_num(float(np.linalg.norm(v.value)))}, at "
                                    f"{_num(angle)}°, from {_pair(v.start)}")
    for d in s.dims.values():
        info[d.name] = Info(d.name, f"distance {_num(float(np.linalg.norm(d.b - d.a)))} "
                                    f"from {_pair(d.a)} to {_pair(d.b)}")
    for r in s.regions.values():
        info[r.name] = Info(r.name, f"region {r.name}, area {_num(r.area)}")
    for a in s.angles.values():
        info[a.name] = Info(a.name, f"angle {_num(a.degrees)}° at {_pair(a.at)}")
    for t in s.texts.values():
        info[t.name] = Info(t.name, f"text at {_pair(t.at)}")
    for f in s.frames.values():
        info[f.name] = Info(f.name, "frame: " + ", ".join(f"{lab} {d}" for d, lab in f.axes))
    return info


# -- TeX -------------------------------------------------------------------------------

class Drawing:
    """The TikZ for a scene; coordinates in cm on the page."""

    def __init__(self, scene: Scene):
        self.s = scene
        self.k = scene.scale
        theme = scene.theme
        self.colors: dict[str, str] = {"napkinink": INK, "napkinhelper": theme.helper,
                                       "napkinaccent": theme.accent}
        self.lines: list[np.ndarray] = []
        self.labels: placement.Scene | None = None

    def color(self, value: Any, default: str = "napkinink") -> str:
        if value is None:
            return default
        name = f"napkinc{value}"
        self.colors[name] = palette_color(value, self.s.theme, INK)
        return name

    def pt(self, p: np.ndarray) -> str:
        return f"({p[0] * self.k:.3f},{p[1] * self.k:.3f})"

    def record(self, pts: np.ndarray) -> None:
        """A drawn polyline (units) that labels keep clear of."""
        if self.labels is None and len(pts) > 1:
            self.lines.append(np.asarray(pts) * self.k)

    def label(self, at: np.ndarray, text: str | None, direction: np.ndarray,
              color: str = "napkinink", gap: float = 0.0) -> str:
        """A label beside `at`: towards `direction` if that is free, else the next
        side round that keeps it off the lines and earlier labels; `gap` (cm)
        keeps it off a mark drawn at `at`."""
        if not text or self.labels is None:
            return ""
        prefer = complex(*direction) if np.any(direction) else complex(1, 1)
        candidates = []
        for anchor in placement.around(prefer):
            fx, fy = placement.CORNERS[anchor]
            shift = _unit(np.array([fx + 0.5, fy + 0.5])) * gap
            candidates.append(((float(at[0] * self.k + shift[0]),
                                float(at[1] * self.k + shift[1])), anchor))
        k, anchor = self.labels.place(candidates, placement.text_size(text))
        x, y = candidates[k][0]
        return (f"\\node[anchor={anchor}, font=\\small, text={color}, inner sep=1.5pt] "
                f"at ({x:.3f},{y:.3f}) {{${text}$}};")

    def centred(self, at: np.ndarray, text: str, color: str = "napkinink") -> str:
        if self.labels is not None:
            self.labels.labels.append(placement.label_box(
                (float(at[0] * self.k), float(at[1] * self.k)), placement.text_size(text),
                "center"))
        return f"\\node[font=\\small, text={color}] at {self.pt(at)} {{${text}$}};"

    def outward(self, p: np.ndarray) -> np.ndarray:
        centre = np.mean(np.array(self.s.extent_points()), axis=0)
        return p - centre

    def scope(self, name: str, inner: list[str]) -> list[str]:
        return [f"\\begin{{scope}}[napkin id={name}]", *[i for i in inner if i],
                "\\end{scope}"]

    def tex(self) -> str:
        self.body()
        self.labels = placement.Scene(lines=self.lines)
        body = self.body()
        out = [tex_color(n, c) for n, c in self.colors.items()]
        out.append("\\begin{tikzpicture}")
        if self.s.title:
            pts = np.array(self.s.extent_points()) * self.k
            x = float(pts[:, 0].min() + pts[:, 0].max()) / 2
            out.append(f"\\node[anchor=south] at ({x:.3f},{float(pts[:, 1].max()) + 0.4:.3f})"
                       f" {{{tex_text(self.s.title)}}};")
        out += body
        out.append("\\end{tikzpicture}")
        return "\n".join(out)

    def body(self) -> list[str]:
        s, out = self.s, []
        for r in s.regions.values():
            out += self.region(r)
        for pa in s.paths.values():
            out += self.path(pa)
        for d in s.dims.values():
            out += self.dim(d)
        for a in s.angles.values():
            out += self.angle(a)
        for v in s.vectors.values():
            out += self.vector(v)
        for f in s.frames.values():
            out += self.frame(f)
        for p in s.points.values():
            out += self.point(p)
        for r in s.regions.values():
            if r.label:
                out += self.scope(r.name, [self.centred(r.label_at, r.label)])
        for t in s.texts.values():
            out += self.scope(t.name, [self.centred(t.at, t.text, self.color(t.color))])
        return out

    # -- elements --------------------------------------------------------------------

    def region(self, r: Region) -> list[str]:
        color = self.color(r.color, "napkinhelper")
        if r.circle is not None:
            shape = f"{self.pt(r.circle[0])} circle ({r.circle[1] * self.k:.3f})"
        else:
            shape = " -- ".join(self.pt(c) for c in r.corners) + " -- cycle"
        if r.fill == "shade":
            body = [f"\\fill[{color}, opacity=0.14] {shape};"]
        elif r.fill == "white":
            body = [f"\\fill[white] {shape};"]
        elif r.fill == "hatch":
            body = [f"\\fill[{color}, opacity=0.08] {shape};",
                    f"\\fill[pattern=north east lines, pattern color={color}] {shape};"]
        else:
            body = []
        return self.scope(r.name, body)

    def path(self, pa: Path) -> list[str]:
        self.record(pa.pts)
        color = self.color(pa.color)
        style = [LINE_STYLES[pa.style], f"draw={color}"] if pa.style != "helper" \
            else [LINE_STYLES[pa.style]]
        tips = {"end": f"-{{{HEAD}}}", "start": f"{{{HEAD}}}-",
                "both": f"{{{HEAD}}}-{{{HEAD}}}"}
        if pa.arrow in tips:
            style.insert(0, tips[pa.arrow])
        elif pa.arrow is not None:
            at = 0.5 if pa.arrow == "mid" else float(pa.arrow)
            style.append("postaction={decorate}, decoration={markings, mark=at position "
                         f"{at:.3f} with {{\\arrow{{{HEAD}}}}}}}")
        cmd = []
        for kind, value in pa.tikz:
            if kind == "move":
                cmd.append(self.pt(value))
            elif kind == "line":
                cmd.append(f"-- {self.pt(value)}")
            else:
                _, r, a0, a1 = value
                cmd.append(f"arc[start angle={a0:.3f}, end angle={a1:.3f}, "
                           f"radius={r * self.k:.3f}]")
        if pa.closed:
            cmd.append("-- cycle")
        inner = [f"\\draw[{', '.join(style)}] {' '.join(cmd)};"]
        if pa.hatch:
            inner += self.hatch(pa.pts, pa.hatch, color)
        if pa.label:
            at, u = pa.at(pa.label_at)
            normal = np.array([-u[1], u[0]]) * (1 if pa.hatch != "left" else -1)
            if pa.hatch is None and np.dot(normal, self.outward(at)) < 0:
                normal = -normal
            inner.append(self.label(at, pa.label, normal, color))
        return self.scope(pa.name, inner)

    def hatch(self, pts: np.ndarray, side: str, color: str) -> list[str]:
        """Short slanted ticks along one side of a polyline (a wall, ground, a
        material's edge)."""
        step, length = HATCH[0] / self.k, HATCH[1] / self.k
        out = []
        for a, b in itertools.pairwise(pts):
            seg = float(np.linalg.norm(b - a))
            if seg < 1e-12:
                continue
            u = (b - a) / seg
            n = np.array([-u[1], u[0]]) * (1 if side == "left" else -1)
            tick = (n - u) / math.sqrt(2) * length
            for t in np.arange(step / 2, seg, step):
                p = a + u * t
                out.append(f"\\draw[line width=0.4pt, draw={color}] {self.pt(p)} -- "
                           f"{self.pt(p + tick)};")
        return out

    def dim(self, d: Dim) -> list[str]:
        color = self.color(d.color)
        n = self.s.dim_normal(d)
        a, b = d.a + n * d.offset, d.b + n * d.offset
        self.record(np.array([a, b]))
        bar = "Bar[width=2mm]"
        inner = [f"\\draw[{{{bar}{HEAD}}}-{{{HEAD}{bar}}}, line width=0.45pt, draw={color}] "
                 f"{self.pt(a)} -- {self.pt(b)};"]
        if abs(d.offset) > 1e-12:  # extension lines from the measured points
            for p, q in ((d.a, a), (d.b, b)):
                inner.append(f"\\draw[densely dotted, line width=0.35pt, draw={color}] "
                             f"{self.pt(p)} -- {self.pt(q)};")
        side = n if d.offset >= 0 else -n
        inner.append(self.label((a + b) / 2, d.label, side, color))
        return self.scope(d.name, inner)

    def angle(self, a: Angle) -> list[str]:
        color = self.color(a.color)
        r = a.radius * self.k if a.radius is not None else 0.55
        mid = math.radians((a.a0 + a.a1) / 2)
        direction = np.array([math.cos(mid), math.sin(mid)])
        if a.right:
            e0 = np.array([math.cos(math.radians(a.a0)), math.sin(math.radians(a.a0))])
            e1 = np.array([math.cos(math.radians(a.a1)), math.sin(math.radians(a.a1))])
            q = 0.3 / self.k
            p0, p1, p2 = a.at + e0 * q, a.at + (e0 + e1) * q, a.at + e1 * q
            inner = [f"\\draw[line width=0.45pt, draw={color}] {self.pt(p0)} -- {self.pt(p1)}"
                     f" -- {self.pt(p2)};",
                     f"\\fill[{color}] {self.pt(a.at + (e0 + e1) * q / 2)} circle (0.6pt);"]
            tip = p1
        else:
            start = a.at * self.k + r * np.array([math.cos(math.radians(a.a0)),
                                                  math.sin(math.radians(a.a0))])
            inner = [f"\\draw[line width=0.45pt, draw={color}] ({start[0]:.3f},{start[1]:.3f})"
                     f" arc[start angle={a.a0:.3f}, end angle={a.a1:.3f}, radius={r:.3f}];"]
            tip = a.at + direction * r / self.k
        inner.append(self.label(tip, a.label, direction, color))
        return self.scope(a.name, inner)

    def vector(self, v: Vector) -> list[str]:
        color = self.color(v.color)
        self.record(np.array([v.start, v.tip]))
        inner = []
        if v.components:
            corner = v.start + np.array([v.value[0], 0.0])
            inner.append(f"\\draw[dashed, line width=0.45pt, draw={color}] {self.pt(v.start)}"
                         f" -- {self.pt(corner)} -- {self.pt(v.tip)};")
        inner.append(f"\\draw[-{{{HEAD}}}, {VECTOR_STYLES[v.style]}, draw={color}] "
                     f"{self.pt(v.start)} -- {self.pt(v.tip)};")
        inner.append(self.label(v.tip, v.label, v.value, color))
        return self.scope(v.name, inner)

    def frame(self, f: Frame) -> list[str]:
        o = f.at * self.k
        inner = []
        for d, label in f.axes:
            if d in FRAME_DIRS:
                e = np.array(FRAME_DIRS[d], dtype=float)
                tip = o + e * f.size
                if self.labels is None:
                    self.lines.append(np.array([o, tip]))
                inner.append(f"\\draw[-{{Stealth[length=1.8mm]}}, line width=0.5pt] "
                             f"({o[0]:.3f},{o[1]:.3f}) -- ({tip[0]:.3f},{tip[1]:.3f});")
                inner.append(self.label(tip / self.k, label, e))
            else:
                inner += self._normal_mark(f.at, d, "napkinink")
                inner.append(self.label(f.at, label, np.array([-1.0, -1.0]),
                                        gap=MARK_GAP["in"]))
        return self.scope(f.name, inner)

    def _normal_mark(self, at: np.ndarray, kind: str, color: str) -> list[str]:
        """⊙ (out of the page) or ⊗ (into it)."""
        out = [f"\\draw[line width=0.5pt, draw={color}, fill=white] {self.pt(at)} "
               "circle (1.1mm);"]
        if kind == "out":
            out.append(f"\\fill[{color}] {self.pt(at)} circle (0.35mm);")
        else:
            out.append(f"\\draw[line width=0.5pt, draw={color}] {self.pt(at)} "
                       "++(-0.78mm,-0.78mm) -- ++(1.56mm,1.56mm) ++(0,-1.56mm) "
                       "-- ++(-1.56mm,1.56mm);")
        if self.labels is not None:
            p = (float(at[0] * self.k), float(at[1] * self.k))
            self.labels.labels.append(placement.label_box(p, (0.22, 0.22), "center"))
        return out

    def point(self, p: Point) -> list[str]:
        color = self.color(p.color)
        inner: list[str] = []
        if p.mark == "dot":
            inner.append(f"\\fill[{color}] {self.pt(p.at)} circle (1.4pt);")
        elif p.mark == "charge":
            inner.append(f"\\fill[{color}] {self.pt(p.at)} circle (2.6pt);")
        elif p.mark == "open":
            inner.append(f"\\draw[line width=0.5pt, draw={color}, fill=white] "
                         f"{self.pt(p.at)} circle (1.6pt);")
        elif p.mark in ("out", "in"):
            inner += self._normal_mark(p.at, p.mark, color)
        if p.mark == "none":
            inner.append(self.centred(p.at, p.label, color) if p.label else "")
        else:
            inner.append(self.label(p.at, p.label, self.outward(p.at), color,
                                    MARK_GAP.get(p.mark, 0.0)))
        return self.scope(p.name, inner)


class Geo2d(Component):
    kind = "geo2d"
    layout_hint = "move a label with `label_at`, or give the point a `label` placed elsewhere"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Scene(spec, Theme())
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=_info(Scene(spec, theme)), svg=await self.viewer_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Drawing(Scene(spec, theme)).tex()
