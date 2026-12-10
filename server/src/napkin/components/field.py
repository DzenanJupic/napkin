"""field: vector fields, phase portraits and field lines, computed with NumPy.

One source per block:

- `f: [P, Q]`, a field in the plane (x' = P, y' = Q): arrows, trajectories
  through named points, evenly spaced streamlines. Equilibria are found and
  classified from the Jacobian; streamlines start with each saddle's
  separatrices and each node's straight-line directions.
- `charges`: point charges. Field lines leave the positive charges in numbers
  proportional to q and end on the negative ones; equipotentials in equal
  steps of potential.
- `currents`: straight wires across the plane. B lines are contours of A_z in
  equal steps, so their density is the field strength.

With charges or currents, `region` (a polygon) is the solution region of a
boundary value problem: lines and equipotentials are drawn only inside it, and
sources outside it are images, computed but not drawn. `walls` are the
conductors that bound it, drawn bold on top.

Everything is computed on paper (cm in the figure's box, see `napkin.flow`).
The axis is pgfplots; the content is plain TikZ on top of it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .. import expr, flow
from ..blocks import SpecError
from ..flow import Equilibrium, Path
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered
from .plot import INK, Tick, palette_color, params_env, parse_expr, parse_ticks, unit_label

WIDTH = 8.0  # cm, the longer side of an equal-aspect box
SQUARE = 7.0  # cm, the side of a box whose axes have different scales
SPACING = 0.5  # cm between streamlines at density 1
ARROWS = 16  # grid arrows along the longer side (even: none on middle axes)
LINES = {"charges": 16, "currents": 8}  # default field lines (largest charge, strongest wire)
LEVELS = 6  # default equipotentials per sign
SYMBOL = 0.14  # cm, a charge's or wire's radius
HEAD = 0.08  # cm, half the piece an arrowhead sits on
SIMPLIFY = 0.004  # cm, the polyline tolerance
GRID = 220  # contour grid points along the longer side
RESERVED = {"arrows", "streamlines", "nullclines", "lines", "equipotentials"}
SOURCES = ("f", "charges", "currents")
ONLY = {"through": ("f",), "streamlines": ("f",), "arrows": ("f",), "equilibria": ("f",),
        "nullclines": ("f",), "aspect": ("f",), "equipotentials": ("charges",),
        "lines": ("charges", "currents"), "region": ("charges", "currents"),
        "walls": ("charges", "currents")}  # fields that go with some sources only


@dataclass
class Axis:
    var: str
    lo: float
    hi: float
    label: str
    ticks: list[Tick] | None

    @property
    def span(self) -> float:
        return self.hi - self.lo


@dataclass
class Source:
    """A charge or a wire: a named strength at a point."""

    name: str
    x: float
    y: float
    q: float  # charge, or current (> 0: out of the plane)
    label: str


@dataclass
class Wall:
    """A conductor bounding the region: a bold polyline."""

    name: str
    points: list[tuple[float, float]]
    label: str | None


@dataclass
class Through:
    name: str
    x: float
    y: float
    label: str | None
    color: int | str | None


@dataclass
class Layer:
    """Paths drawn alike under one id."""

    id: str
    paths: list[Path]
    color: str  # a TeX colour name
    style: str  # TikZ options
    heads: str = "middle"  # an arrowhead on each path: middle, end (a vector) or none


@dataclass
class Dot:
    id: str
    at: np.ndarray  # cm
    filled: bool
    color: str
    label: str | None = None


@dataclass
class Picture:
    layers: list[Layer] = field(default_factory=list)  # bottom to top
    dots: list[Dot] = field(default_factory=list)
    labels: list[tuple[np.ndarray, str, str]] = field(default_factory=list)  # at, TeX, colour
    info: dict[str, Info] = field(default_factory=dict)


def _axis(raw: Any, default_var: str, path: str, env: dict[str, float], units: str) -> Axis:
    if isinstance(raw, list):
        raw = dict(zip(("var", "min", "max"), raw)) if len(raw) == 3 else \
            {"min": raw[0], "max": raw[1]}
    var = raw.get("var", default_var)
    lo, hi = (parse_expr(raw[k], f"{path}.{k}", set(env)).value(env) for k in ("min", "max"))
    if not lo < hi:
        raise SpecError(f"min must be below max (got {lo:g} … {hi:g})", path)
    label = raw.get("label", expr.name_tex(var, euler=False))
    if unit := raw.get("unit"):
        label = unit_label(label, f"\\mathrm{{{unit}}}", units)
    return Axis(var, lo, hi, label, parse_ticks(raw.get("ticks"), f"{path}.ticks", set(env)))


def _num(v: float) -> str:
    return f"{v:.4g}" if v else "0"


class Figure:
    """A spec, checked, with its values and the paper box it is drawn in."""

    def __init__(self, spec: dict[str, Any], theme: Theme):
        self.theme = theme
        given = [k for k in SOURCES if k in spec]
        if len(given) != 1:
            raise SpecError("needs exactly one of `f` (a vector field), `charges` or `currents`"
                            + (f"; got {', '.join(given)}" if given else ""))
        self.source = given[0]
        for key, sources in ONLY.items():
            if key in spec and self.source not in sources:
                raise SpecError(f"`{key}` goes with `{'` or `'.join(sources)}`", key)
        self.env = params_env(spec)
        self.title = spec.get("title")
        self.region: list[tuple[float, float]] | None = None
        self.walls: list[Wall] = []
        if self.source == "f":
            self._vector_field(spec)
        else:
            self._sources(spec)
        self.axes = spec.get("axes", theme.axes if self.source == "f" else "none")
        ratio = self.y.span / self.x.span
        default = "equal" if self.source != "f" or 0.5 <= ratio <= 2 else "auto"
        if spec.get("aspect", default) == "equal":
            scale = WIDTH / max(self.x.span, self.y.span)
            self.size = (self.x.span * scale, self.y.span * scale)
        else:
            self.size = (SQUARE, SQUARE)

    def _vector_field(self, spec: dict[str, Any]) -> None:
        if "x" not in spec or "y" not in spec:
            raise SpecError("a vector field needs `x` and `y`: [var, min, max]",
                            "y" if "x" in spec else "x")
        units = self.theme.units
        self.x = _axis(spec["x"], "x", "x", self.env, units)
        self.y = _axis(spec["y"], "y", "y", self.env, units)
        if self.x.var == self.y.var:
            raise SpecError(f"x and y are both `{self.x.var}`; name them apart", "y.var")
        for axis in ("x", "y"):
            if (var := getattr(self, axis).var) in self.env:
                raise SpecError(f"`{var}` is both an axis and a param; rename one", f"{axis}.var")
        names = set(self.env) | {self.x.var, self.y.var}
        self.f = [parse_expr(src, f"f[{i}]", names) for i, src in enumerate(spec["f"])]
        self.through = []
        for name, raw in spec.get("through", {}).items():
            path = f"through.{name}"
            if name in RESERVED or (name.startswith("eq") and name[2:].isdigit()):
                raise SpecError(f"`{name}` is a name napkin uses; rename the point", path)
            obj = raw if isinstance(raw, dict) else {"at": raw}
            x, y = (parse_expr(v, path, set(self.env)).value(self.env) for v in obj["at"])
            self.through.append(Through(name, x, y, obj.get("label"), obj.get("color")))
        density = spec.get("streamlines", False)
        self.density = 0.0 if density is False else 1.0 if density is True else float(density)
        self.arrows = spec.get("arrows", "none" if self.density else
                               "unit" if self.through else "scaled")
        self.show_equilibria = spec.get("equilibria", True)
        self.nullclines = spec.get("nullclines", False)

    def _sources(self, spec: dict[str, Any]) -> None:
        key = "q" if self.source == "charges" else "i"
        self.sources = []
        for name, raw in spec[self.source].items():
            path = f"{self.source}.{name}"
            if name in RESERVED:
                raise SpecError(f"`{name}` is a name napkin uses; rename it", path)
            x, y = (parse_expr(v, f"{path}.at", set(self.env)).value(self.env)
                    for v in raw["at"])
            q = parse_expr(raw[key], f"{path}.{key}", set(self.env)).value(self.env)
            if not q:
                raise SpecError(f"`{key}` is 0: nothing to draw; drop it", f"{path}.{key}")
            self.sources.append(Source(name, x, y, q, raw.get("label", expr.name_tex(name))))
        self._boundary(spec)
        self.lines = spec.get("lines", LINES[self.source])
        levels = spec.get("equipotentials", True)
        self.levels = 0 if levels is False else LEVELS if levels is True else int(levels)
        # Default view: the sources' box, grown by 3/4 of its size on each side.
        xs, ys = [s.x for s in self.sources], [s.y for s in self.sources]
        extent = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        half_x = (max(xs) - min(xs)) / 2 + 0.75 * extent
        half_y = max((max(ys) - min(ys)) / 2 + 0.75 * extent, 0.75 * half_x)
        units = self.theme.units
        self.x = _axis(spec.get("x", [cx - half_x, cx + half_x]), "x", "x", self.env, units)
        self.y = _axis(spec.get("y", [cy - half_y, cy + half_y]), "y", "y", self.env, units)

    def _boundary(self, spec: dict[str, Any]) -> None:
        if "region" in spec:
            if len(spec["region"]) < 3:
                raise SpecError("`region` is a polygon: give at least three corners", "region")
            self.region = [self._point(c, f"region[{k}]") for k, c in enumerate(spec["region"])]
        taken = RESERVED | {s.name for s in self.sources}
        for name, raw in spec.get("walls", {}).items():
            path = f"walls.{name}"
            if name in taken:
                raise SpecError(f"`{name}` is already a source's or napkin's name; rename the "
                                "wall", path)
            corners = raw["path"] if "path" in raw else [raw["from"], raw["to"]]
            self.walls.append(Wall(name, [self._point(c, path) for c in corners],
                                   raw.get("label")))

    def _point(self, raw: Any, path: str) -> tuple[float, float]:
        x, y = (parse_expr(v, path, set(self.env)).value(self.env) for v in raw)
        return x, y

    def inside(self, x: Any, y: Any) -> Any:
        """In the region (everywhere without one); even-odd rule, for numbers or arrays."""
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        hit = np.ones(x.shape, dtype=bool)
        if self.region is not None:
            hit[...] = False
            for (x1, y1), (x2, y2) in zip(self.region, self.region[1:] + self.region[:1]):
                if y1 != y2:  # a level edge is never crossed
                    hit ^= ((y1 > y) != (y2 > y)) & (x < x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        return hit if hit.ndim else bool(hit)

    # -- coordinates -----------------------------------------------------------------

    def paper(self, x: Any, y: Any) -> np.ndarray:
        w, h = self.size
        return np.stack([(np.asarray(x) - self.x.lo) / self.x.span * w,
                         (np.asarray(y) - self.y.lo) / self.y.span * h], axis=-1)

    def data(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        w, h = self.size
        return self.x.lo + p[..., 0] / w * self.x.span, self.y.lo + p[..., 1] / h * self.y.span

    def on_paper(self, vx: Any, vy: Any) -> np.ndarray:
        """A field vector in data units, drawn on paper."""
        w, h = self.size
        return np.stack([np.asarray(vx) * w / self.x.span, np.asarray(vy) * h / self.y.span],
                        axis=-1)

    def grid(self) -> tuple[np.ndarray, np.ndarray]:
        """Paper coordinates of a contour grid with about square cells."""
        w, h = self.size
        cell = max(w, h) / GRID
        return np.linspace(0, w, round(w / cell) + 1), np.linspace(0, h, round(h / cell) + 1)

    # -- the plane field ----------------------------------------------------------------

    def plane(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        env = {**self.env, self.x.var: x, self.y.var: y}
        p, q = (np.broadcast_to(np.asarray(e.evaluate(env), dtype=float), np.shape(x))
                for e in self.f)
        return p, q

    def plane_on_paper(self, p: np.ndarray) -> np.ndarray:
        return self.on_paper(*self.plane(*self.data(p)))


def _near(points: list[np.ndarray], radius: float) -> flow.Stop:
    """A stop for paths that come within `radius` of one of the points."""
    def stop(p: np.ndarray) -> np.ndarray:
        if not points:
            return np.zeros(len(p), dtype=bool)
        return np.min([np.hypot(p[:, 0] - c[0], p[:, 1] - c[1]) for c in points], axis=0) \
            < radius
    return stop


# -- vector fields and phase portraits ---------------------------------------------------

def _vector_picture(fig: Figure) -> Picture:
    """Bottom to top: arrows, streamlines, nullclines, trajectories, equilibria."""
    pic = Picture()
    size = fig.size
    eqs = flow.equilibria(fig.plane, (fig.x.lo, fig.x.hi, fig.y.lo, fig.y.hi))
    eq_at = [fig.paper(e.x, e.y) for e in eqs]
    stop = _near(eq_at, 1.5 * flow.STEP)
    if fig.arrows != "none":
        pic.layers.append(_arrow_grid(fig))
        pic.info["arrows"] = Info("arrows", "direction field (unit arrows)" if
                                  fig.arrows == "unit" else "vectors, lengths to scale")
    trajectories = [flow.trajectory(fig.plane_on_paper, fig.paper(t.x, t.y), size,
                                    max_length=4 * sum(size), stop=stop) for t in fig.through]
    if fig.density:
        first = _separatrix_seeds(fig, eqs, eq_at)
        free = [p for e, p in zip(eqs, eq_at) if e.kind not in ("center", "degenerate")]
        paths = flow.even_streamlines(fig.plane_on_paper, size, SPACING / fig.density,
                                      first=first, taken=trajectories, free=free, stop=stop)
        pic.layers.append(Layer("streamlines", paths, "napkinink", "line width=0.5pt"))
        pic.info["streamlines"] = Info("streamlines", f"{len(paths)} evenly spaced trajectories"
                                       + (", separatrices first" if first else ""))
    if fig.nullclines:
        _nullclines(fig, pic)
    for k, (t, path) in enumerate(zip(fig.through, trajectories)):
        color = f"napkint{k}"
        pic.layers.append(Layer(t.name, [path], color, "line width=0.9pt"))
        pic.dots.append(Dot(t.name, fig.paper(t.x, t.y), True, color, t.label))
        pic.info[t.name] = Info(t.name, f"trajectory through ({_num(t.x)}, {_num(t.y)})"
                                f"{_fate(path, eqs, eq_at)}")
    if fig.show_equilibria:
        for k, (e, at) in enumerate(zip(eqs, eq_at), 1):
            name = f"eq{k}"
            pic.dots.append(Dot(name, at, e.stable, "napkinink"))
            pic.info[name] = Info(name, f"equilibrium ({_num(e.x)}, {_num(e.y)}): {e.kind}, "
                                  f"λ = {_eigen(e)}")
    return pic


def _eigen(e: Equilibrium) -> str:
    a, b = e.eig
    if abs(a.imag) > 1e-12:
        return f"{_num(a.real)} ± {_num(abs(a.imag))}j"
    return f"{_num(a.real)}, {_num(b.real)}"


def _fate(path: Path, eqs: list[Equilibrium], eq_at: list[np.ndarray]) -> str:
    """Where a trajectory comes from and goes to, when that is an equilibrium."""
    if path.closed:
        return ", a closed orbit"
    ends = []
    for which, p in (("from", path.points[0]), ("to", path.points[-1])):
        near = [k for k, c in enumerate(eq_at) if math.hypot(*(p - c)) < 3 * flow.STEP]
        if near:
            ends.append(f"{which} eq{near[0] + 1} ({eqs[near[0]].kind})")
    return "".join(f", {e}" for e in ends)


def _separatrix_seeds(fig: Figure, eqs: list[Equilibrium], eq_at: list[np.ndarray]
                      ) -> list[flow.Seed]:
    """A saddle's four separatrices and a node's straight-line directions,
    each drawn from the equilibrium outwards."""
    seeds = []
    for e, at in zip(eqs, eq_at):
        if e.kind not in ("saddle", "stable node", "unstable node"):
            continue
        for lam, v in zip(e.eig, e.vectors):
            d = fig.on_paper(v[0], v[1])
            d = d / math.hypot(*d)
            for sign in (1, -1):
                seeds.append(flow.Seed(at + sign * 2 * flow.STEP * d, ways=(lam.real < 0,),
                                       anchor=at))
    return seeds


def _arrow_grid(fig: Figure) -> Layer:
    w, h = fig.size
    cell = max(w, h) / ARROWS
    xs, ys = np.arange(cell / 2, w, cell), np.arange(cell / 2, h, cell)
    gx, gy = np.meshgrid(xs + (w - xs[-1] - xs[0]) / 2, ys + (h - ys[-1] - ys[0]) / 2)
    at = np.stack([gx.ravel(), gy.ravel()], axis=1)
    v = fig.plane_on_paper(at)
    norm = np.hypot(v[:, 0], v[:, 1])
    ok = np.isfinite(norm) & (norm > 0)
    if fig.arrows == "unit":
        length = np.where(ok, 0.6 * cell, 0)
    else:  # to scale; the few longest (near a singularity) are capped
        top = float(np.percentile(norm[ok], 95)) if ok.any() else 1.0
        length = np.where(ok, np.minimum(norm / top, 1.0) * 0.85 * cell, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = v / norm[:, None]
    paths = [Path(np.array([p - dk * n / 2, p + dk * n / 2]))
             for p, dk, n in zip(at, d, length) if n > 0.06]
    light = fig.arrows == "unit" and (fig.through or fig.density)
    color, width = ("napkinhelper!70", "0.4pt") if light else ("napkinink", "0.5pt")
    return Layer("arrows", paths, color, f"line width={width}", heads="end")


def _nullclines(fig: Figure, pic: Picture) -> None:
    gx, gy = fig.grid()
    px, py = np.meshgrid(gx, gy)
    p, q = fig.plane(*fig.data(np.stack([px, py], axis=-1)))
    for k, (z, var) in enumerate(((p, fig.x.var), (q, fig.y.var))):
        pieces = flow.contours(gx, gy, z, 0.0)
        color = f"napkinn{k}"
        pic.layers.append(Layer("nullclines", pieces, color, "dashed, line width=0.6pt",
                                heads="none"))
        if pieces:
            longest = max(pieces, key=lambda piece: piece.length)
            pic.labels.append((longest.points[-1],
                               f"\\dot{{{expr.name_tex(var, euler=False)}}} = 0", color))
    pic.info["nullclines"] = Info("nullclines", f"dashed: {fig.x.var}' = 0 (green) and "
                                  f"{fig.y.var}' = 0 (orange)")


# -- charges and currents --------------------------------------------------------------

def _source_picture(fig: Figure) -> Picture:
    pic = Picture()
    at = [fig.paper(s.x, s.y) for s in fig.sources]
    if fig.source == "charges":
        if fig.levels:
            _equipotentials(fig, at, pic)
        if fig.lines:
            _field_lines(fig, at, pic)
    elif fig.lines:
        _b_lines(fig, at, pic)
    for s in fig.sources:
        sign = "+" if s.q > 0 else "−"
        where = f"at ({_num(s.x)}, {_num(s.y)})"
        if fig.source == "charges":
            text = f"point charge q = {sign}{_num(abs(s.q))} {where}"
        else:
            text = f"current {sign}{_num(abs(s.q))} {where}, " + \
                ("out of the plane (⊙)" if s.q > 0 else "into the plane (⊗)")
        if not fig.inside(s.x, s.y):
            text += "; an image outside the region, not drawn"
        pic.info[s.name] = Info(s.name, text)
    for w in fig.walls:
        corners = " – ".join(f"({_num(x)}, {_num(y)})" for x, y in w.points)
        pic.info[w.name] = Info(w.name, f"conductor (wall) {corners}")
    return pic


def _charge_field(fig: Figure, at: list[np.ndarray]) -> flow.Field:
    """Coulomb's field on paper (the view is to scale, so directions agree)."""
    q = np.array([s.q for s in fig.sources])
    c = np.array(at)

    def coulomb(p: np.ndarray) -> np.ndarray:
        d = p[:, None, :] - c[None, :, :]  # (points, charges, 2)
        r3 = np.hypot(d[..., 0], d[..., 1]) ** 3
        with np.errstate(divide="ignore", invalid="ignore"):
            return (q[None, :, None] * d / r3[..., None]).sum(axis=1)
    return coulomb


def _field_lines(fig: Figure, at: list[np.ndarray], pic: Picture) -> None:
    """Lines from the charges of the larger total, in numbers ∝ |q|, to the others."""
    pos = sum(s.q for s in fig.sources if s.q > 0)
    neg = -sum(s.q for s in fig.sources if s.q < 0)
    out = 1 if pos >= neg else -1
    biggest = max(abs(s.q) for s in fig.sources)
    starts, counts = [], {}
    for k, (s, p) in enumerate(zip(fig.sources, at)):
        if s.q * out <= 0:
            continue
        n = max(1, round(fig.lines * abs(s.q) / biggest))
        counts[s.name] = n
        offset = math.pi / n
        others = [(math.hypot(*(o - p)), j) for j, o in enumerate(at) if j != k]
        if others:
            j = min(others)[1]
            toward = math.atan2(at[j][1] - p[1], at[j][0] - p[0])
            # One line straight to an opposite neighbour; between like ones none,
            # since it would stop at the null point between them.
            offset = toward if fig.sources[j].q * s.q < 0 else toward + math.pi / n
        for i in range(n):
            a = offset + 2 * math.pi * i / n
            starts.append(p + 1.1 * SYMBOL * np.array([math.cos(a), math.sin(a)]))
    sinks = [p for s, p in zip(fig.sources, at) if s.q * out < 0]
    paths = flow.integrate(_charge_field(fig, at), np.array(starts), fig.size,
                           backward=out < 0, max_length=4 * sum(fig.size),
                           stop=_near(sinks, 1.1 * SYMBOL), close=False)
    paths = [p for p in paths if p.length > 2 * HEAD]
    pic.layers.append(Layer("lines", paths, "napkinink", "line width=0.5pt"))
    per = ", ".join(f"{n} from {name}" for name, n in counts.items())
    pic.info["lines"] = Info("lines", f"field lines of E: {per} (∝ |q|)")


def _level_step(fig: Figure, px: np.ndarray, py: np.ndarray, phi: np.ndarray) -> float:
    """Equal steps, so the strongest charge alone has its outermost level at 0.45
    of the box's shorter side. In a region the images pull the potential down
    near the walls: there the levels split what the region holds (all but its
    hottest twentieth, next to the charges)."""
    if fig.region:
        inside = fig.inside(*fig.data(np.stack([px, py], axis=-1)))
        if inside.any():
            return float(np.quantile(np.abs(phi[inside]), 0.95)) / fig.levels
    return max(abs(s.q) for s in fig.sources) / (0.45 * min(fig.size))


def _equipotentials(fig: Figure, at: list[np.ndarray], pic: Picture) -> None:
    gx, gy = fig.grid()
    px, py = np.meshgrid(gx, gy)
    phi = np.zeros_like(px)
    for s, p in zip(fig.sources, at):
        phi += s.q / np.maximum(np.hypot(px - p[0], py - p[1]), 1e-9)
    step = _level_step(fig, px, py, phi)
    signs = {s.q > 0 for s in fig.sources}
    levels = [sign * k * step for sign in (1, -1) if (sign > 0) in signs
              for k in range(1, fig.levels + 1)]
    if len(signs) == 2:
        levels.append(0.0)
    phi = np.clip(phi, -3 * fig.levels * step, 3 * fig.levels * step)
    paths = [p for level in levels for p in flow.contours(gx, gy, phi, level)]
    pic.layers.append(Layer("equipotentials", paths, "napkinhelper", "dashed, line width=0.5pt",
                            heads="none"))
    pic.info["equipotentials"] = Info("equipotentials", f"{len(levels)} equipotentials in "
                                      "equal steps of potential (dashed)")


def _b_lines(fig: Figure, at: list[np.ndarray], pic: Picture) -> None:
    """Contours of A_z = -Σ I ln r in equal steps: B lines, as dense as B is strong."""
    gx, gy = fig.grid()
    px, py = np.meshgrid(gx, gy)
    a = np.zeros_like(px)
    near = np.zeros(px.shape, dtype=bool)
    for s, p in zip(fig.sources, at):
        r = np.maximum(np.hypot(px - p[0], py - p[1]), 1e-9)
        a -= s.q * np.log(r)
        near |= r < 2 * SYMBOL
    # The strongest wire alone gets `lines` circles from its rim to half the box.
    biggest = max(abs(s.q) for s in fig.sources)
    step = biggest * math.log(0.5 * min(fig.size) / (2 * SYMBOL)) / fig.lines
    lo, hi = float(a[~near].min()), float(a[~near].max())
    levels = range(math.ceil(lo / step), math.floor(hi / step) + 1)
    paths = [_along_b(path, fig, at) for k in levels
             for path in flow.contours(gx, gy, a, k * step)]
    pic.layers.append(Layer("lines", paths, "napkinink", "line width=0.5pt"))
    pic.info["lines"] = Info("lines", "field lines of B in equal steps of flux: as dense as "
                             "B is strong")


def _along_b(path: Path, fig: Figure, at: list[np.ndarray]) -> Path:
    """The contour turned to run along B = curl(A_z ẑ). A closed one starts
    opposite its lowest point, so its arrowhead (at the middle) sits at the
    bottom, away from the wire's label."""
    pts = path.points
    closed = bool(np.allclose(pts[0], pts[-1]))
    if closed:
        ring = pts[:-1]
        ring = np.roll(ring, len(ring) // 2 - int(np.argmin(ring[:, 1])), axis=0)
        pts = np.vstack([ring, ring[:1]])
    mid = len(pts) // 2
    tangent = pts[min(mid + 1, len(pts) - 1)] - pts[max(mid - 1, 0)]
    b = np.zeros(2)
    for s, c in zip(fig.sources, at):
        d = pts[mid] - c
        b += s.q * np.array([-d[1], d[0]]) / max(float(d @ d), 1e-12)
    path = Path(pts, closed)
    return path if tangent @ b >= 0 else path.reversed()


# -- TeX -------------------------------------------------------------------------------

def _pt(p: np.ndarray) -> str:
    return f"({p[0]:.3f},{p[1]:.3f})"


def _layer_tex(layer: Layer) -> list[str]:
    out = [f"\\begin{{scope}}[napkin id={layer.id}, draw={layer.color}, {layer.style}]"]
    for path in layer.paths:
        pts = flow.simplify(path.points, SIMPLIFY)
        if len(pts) < 2:
            continue
        line = " -- ".join(_pt(p) for p in pts)
        if layer.heads == "end":  # a vector: short ones get small heads
            tip = min(1.5, 4.5 * math.hypot(*(pts[-1] - pts[0])))
            out.append(f"\\draw[-{{Stealth[length={tip:.2f}mm]}}] {line};")
            continue
        out.append(f"\\draw {line}{' -- cycle' if path.closed else ''};")
        if layer.heads == "middle" and (piece := path.arrow(HEAD)):
            out.append(f"\\draw[-{{Stealth[length=1.7mm, width=1.3mm]}}] {_pt(piece[0])} -- "
                       f"{_pt(piece[1])};")
    out.append("\\end{scope}")
    return out


def _axis_tex(fig: Figure) -> list[str]:
    w, h = fig.size
    opts = ["scale only axis", f"width={w:.3f}cm", f"height={h:.3f}cm", "at={(0,0)}",
            "anchor=south west", f"xmin={fig.x.lo:.6g}", f"xmax={fig.x.hi:.6g}",
            f"ymin={fig.y.lo:.6g}", f"ymax={fig.y.hi:.6g}", "label style={font=\\small}",
            "tick label style={font=\\small}"]
    if fig.axes == "none":
        opts.append("hide axis")
    elif fig.axes == "middle":
        opts += ["axis lines=middle", "axis line style={-{Stealth[length=2mm]}}",
                 f"xlabel={{${fig.x.label}$}}", f"ylabel={{${fig.y.label}$}}",
                 "xlabel style={at={(ticklabel* cs:1)},anchor=north west}",
                 "ylabel style={at={(ticklabel* cs:1)},anchor=south east}",
                 "tick label style={fill=white, inner sep=1pt}"]
    else:
        opts += ["axis lines=box", f"xlabel={{${fig.x.label}$}}", f"ylabel={{${fig.y.label}$}}"]
    if fig.theme.decimal == "comma":
        opts.append("/pgf/number format/use comma")
    for name, axis in (("x", fig.x), ("y", fig.y)):
        if axis.ticks is not None:
            ticks = [(t.at.value(fig.env), t) for t in axis.ticks]
            opts.append(f"{name}tick={{{','.join(f'{v:.6g}' for v, _ in ticks)}}}")
            labels = ",".join(f"${t.tex(v, fig.theme.decimal)}$" for v, t in ticks)
            opts.append(f"{name}ticklabels={{{labels}}}")
    if fig.title:
        opts.append(f"title={{{fig.title}}}")
    return ["\\begin{axis}[" + ", ".join(opts) + "]", "\\end{axis}"]


def _source_tex(fig: Figure, s: Source, centre: np.ndarray) -> list[str]:
    """A charge (filled, + or −) or a wire (⊙ out of the plane, ⊗ into it),
    labelled on the side away from the others (their centre)."""
    p, r = fig.paper(s.x, s.y), SYMBOL
    x, y = p
    out = [f"\\begin{{scope}}[napkin id={s.name}]"]
    if fig.source == "charges":
        out.append(f"\\fill[{'napkinpos' if s.q > 0 else 'napkinneg'}] {_pt(p)} circle ({r}cm);")
        bar = 0.6 * r
        out.append(f"\\draw[white, line width=0.8pt] ({x - bar:.3f},{y:.3f}) -- "
                   f"({x + bar:.3f},{y:.3f});")
        if s.q > 0:
            out.append(f"\\draw[white, line width=0.8pt] ({x:.3f},{y - bar:.3f}) -- "
                       f"({x:.3f},{y + bar:.3f});")
    else:
        out.append(f"\\filldraw[fill=white, draw=napkinink, line width=0.6pt] {_pt(p)} "
                   f"circle ({r}cm);")
        if s.q > 0:
            out.append(f"\\fill[napkinink] {_pt(p)} circle ({0.3 * r:.3f}cm);")
        else:
            d = 0.62 * r
            out.append(f"\\draw[napkinink, line width=0.6pt] ({x - d:.3f},{y - d:.3f}) -- "
                       f"({x + d:.3f},{y + d:.3f}) ({x - d:.3f},{y + d:.3f}) -- "
                       f"({x + d:.3f},{y - d:.3f});")
    if s.label:
        right, up = x >= centre[0] - 1e-9, y >= centre[1] - 1e-9
        anchor = f"{'south' if up else 'north'} {'west' if right else 'east'}"
        lx, ly = x + (0.7 if right else -0.7) * r, y + (0.7 if up else -0.7) * r
        out.append(f"\\node[anchor={anchor}, font=\\small, fill=white, inner sep=1pt] "
                   f"at ({lx:.3f},{ly:.3f}) {{${s.label}$}};")
    out.append("\\end{scope}")
    return out


def _dot_tex(dot: Dot) -> list[str]:
    fill = dot.color if dot.filled else "white"
    out = [f"\\begin{{scope}}[napkin id={dot.id}]",
           f"\\filldraw[fill={fill}, draw={dot.color}, line width=0.6pt] {_pt(dot.at)} "
           "circle (1.8pt);"]
    if dot.label:
        out.append(f"\\node[anchor=south west, font=\\small, text={dot.color}, inner sep=2pt] "
                   f"at {_pt(dot.at)} {{${dot.label}$}};")
    out.append("\\end{scope}")
    return out


def _label_tex(at: np.ndarray, text: str, color: str, size: tuple[float, float]) -> str:
    """A label at a curve's end, on the side away from the box's edge."""
    horizontal = "east" if at[0] > size[0] / 2 else "west"
    vertical = "north" if at[1] > size[1] / 2 else "south"
    return (f"\\node[anchor={vertical} {horizontal}, font=\\small, text={color}, "
            f"fill=white, inner sep=1pt] at {_pt(at)} {{${text}$}};")


class Field(Component):
    kind = "field"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Canonical form: axes as mappings, so a merge patch can target `x.max`."""
        spec = dict(spec)
        for axis in ("x", "y"):
            raw = spec.get(axis)
            if isinstance(raw, list):
                spec[axis] = dict(zip(("var", "min", "max"), raw)) if len(raw) == 3 else \
                    {"min": raw[0], "max": raw[1]}
        Figure(spec, Theme())
        return spec

    @staticmethod
    def picture(spec: dict[str, Any], theme: Theme) -> tuple[Figure, Picture]:
        fig = Figure(spec, theme)
        return fig, (_vector_picture(fig) if fig.source == "f" else _source_picture(fig))

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=self.picture(spec, theme)[1].info,
                        svg=await self.viewer_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        fig, pic = self.picture(spec, theme)
        colors = {"napkinink": INK, "napkinhelper": theme.helper,
                  "napkinpos": theme.color(1), "napkinneg": theme.color(0),
                  "napkinn0": theme.color(2), "napkinn1": theme.color(4)}
        for k, t in enumerate(fig.through if fig.source == "f" else []):
            colors[f"napkint{k}"] = palette_color(t.color, theme, theme.color(k))
        lines = [tex_color(name, value) for name, value in colors.items()]
        # Lines ending on the box's edge stay inside it; marks may overhang.
        w, h = fig.size
        lines += ["\\begin{tikzpicture}",
                  f"\\begin{{scope}}\\clip (0,0) rectangle ({w:.3f},{h:.3f});"]
        if fig.region:
            corners = " -- ".join(_pt(fig.paper(x, y)) for x, y in fig.region)
            lines.append(f"\\begin{{scope}}\\clip {corners} -- cycle;")
        for layer in pic.layers:
            lines += _layer_tex(layer)
        if fig.region:
            lines.append("\\end{scope}")
        for wall in fig.walls:
            line = " -- ".join(_pt(fig.paper(x, y)) for x, y in wall.points)
            lines.append(f"\\draw[napkin id={wall.name}, napkinink, line width=1.6pt, "
                         f"line cap=round] {line};")
        lines.append("\\end{scope}")
        lines += _axis_tex(fig)  # on top, so tick labels stay readable on middle axes
        lines += [_label_tex(at, text, color, fig.size) for at, text, color in pic.labels]
        lines += [_label_tex(fig.paper(*wall.points[-1]), wall.label, "napkinink", fig.size)
                  for wall in fig.walls if wall.label]
        if fig.source != "f":
            shown = [s for s in fig.sources if fig.inside(s.x, s.y)]
            centre = np.mean([fig.paper(s.x, s.y) for s in shown or fig.sources], axis=0)
            for s in shown:
                lines += _source_tex(fig, s, centre)
        for dot in pic.dots:
            lines += _dot_tex(dot)
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)
