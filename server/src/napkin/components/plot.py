"""plot: functions of one variable with slider params.

A plot is one or more panels stacked over a shared x axis and shared params.
A panel holds curves (continuous, or stems for sequences), points, helper
lines and arrows, angle arcs and Dirac impulses. Either axis may be
logarithmic; `aspect: equal` draws both linear axes to one scale.

The server computes the layout (ranges, SI axis scaling, ticks, labels) once;
the browser draws with JSXGraph and re-evaluates expressions as sliders move.
The static figure is pgfplots with coordinates sampled here, so curves are
computed from the formula, never by pgfplots' own math.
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
from ..units import choose_prefix, format_number_tex, format_si, unit_tex
from .base import Component, Info, Rendered

SAMPLES = 800  # enough for ~40 periods of a carrier in view
MAX_STEMS = 400
ARC_SAMPLES = 48
ARC_LABEL = 1.35  # an arc's label sits at this many radii (as in the browser)
PANEL_KEYS = ("y", "f", "points", "lines", "arcs", "impulses", "bars")
WIDTH = 9.0  # cm, the figure; pgfplots keeps 45 pt of it for the tick labels
LABEL_ROOM = 1.581  # cm: those 45 pt

STYLES_TEX = {
    "solid": "line width=1pt", "dashed": "dashed, line width=1pt",
    "dotted": "dotted, line width=1pt", "thin": "line width=0.5pt", "bold": "line width=1.8pt",
    "dashdot": "dash dot, line width=1pt",
}
# Tick labels on a white ground above the plots (pgfplots' standard layers with the
# tick labels moved up), for axes that curves cross: a curve passing under a tick
# label doesn't run through its digits.
TICK_LABELS_ON_TOP = [
    "tick label style={fill=white, inner sep=1pt}",
    "layers/napkin/.define layer set={axis background, axis grid, axis ticks, axis lines,"
    " pre main, main, axis tick labels, axis descriptions, axis foreground}"
    "{/pgfplots/layers/standard}", "set layers=napkin"]
# Axes through the origin with arrows and their labels at the ends.
MIDDLE_AXES = ["axis lines=middle", "axis line style={-{Stealth[length=2mm]}}",
               "xlabel style={at={(ticklabel* cs:1)},anchor=north west}",
               "ylabel style={at={(ticklabel* cs:1)},anchor=south east}", *TICK_LABELS_ON_TOP]
LINES_TEX = {
    "helper": "line width=0.5pt, dashed",
    "dim": "<->, >={Stealth[length=2mm]}, line width=0.5pt",
    "solid": "line width=0.5pt",
    "arrow": "-{Stealth[length=2.6mm]}, line width=1pt",
}


def default_label(name: str) -> str:
    """TeX for a bare name: `tau` -> `\\tau`, `omega0` -> `\\omega_{0}`."""
    return expr.name_tex(name)


def axis_label(label: str, prefix: str, unit: str | None, style: str = "slash") -> str:
    """`t / ms` (ISO 80000) or `t in ms` (DIN 461)."""
    return unit_label(label, unit_tex(prefix, unit), style)


def unit_label(label: str, units: str, style: str = "slash") -> str:
    """A label and its units in TeX, in the theme's style."""
    if not units:
        return label
    if not label:
        return units
    return f"{label} \\text{{ in }} {units}" if style == "in" else f"{label} \\;/\\; {units}"


def parse_expr(value: Any, path: str, allowed: set[str]) -> expr.Expr:
    try:
        parsed = expr.parse(value)
        parsed.check(allowed)
    except expr.ExprError as e:
        raise SpecError(str(e), path or None) from None
    return parsed


@dataclass
class Param:
    """A constant expression, or a slider with a range."""

    name: str
    value: expr.Expr
    min: expr.Expr | None = None  # set for sliders
    max: expr.Expr | None = None
    step: expr.Expr | None = None
    label: str | None = None

    @property
    def slider(self) -> bool:
        return self.min is not None

    @property
    def unit(self) -> str | None:
        return self.value.unit or (self.min and self.min.unit) or (self.max and self.max.unit)


@dataclass
class Curve:
    id: str
    expr: expr.Expr
    label: str
    style: str = "solid"
    color: int | str | None = None  # palette index, accent or helper; None: by position
    at: expr.Expr | None = None  # x of an inline label
    domain: tuple[expr.Expr, expr.Expr] | None = None
    stem: expr.Expr | None = None  # spacing of a sequence's samples; None: continuous
    marks: bool = False  # a sequence drawn as dots only (realizations), without stems
    # shaded area: True down to 0, (a, b) down to 0 over a..b, a curve id: between the two
    fill: bool | str | tuple[expr.Expr, expr.Expr] = False


@dataclass
class Bars:
    """A histogram or bar chart: rectangles from 0 to each height, in SI units."""

    id: str
    rects: list[tuple[float, float, float]]  # (x from, x to, height)
    label: str
    color: int | str | None = None


@dataclass
class Point:
    id: str
    x: expr.Expr
    y: expr.Expr
    label: str
    open: bool = False  # a hollow circle: the value a jump leaves (a CDF's step)


@dataclass
class Line:
    """A helper line, dimension arrow or arrow: vertical (x), horizontal (y) or a segment."""

    id: str
    kind: str  # x | y | segment
    coords: tuple[expr.Expr, ...]  # (x,) | (y,) | (x1, y1, x2, y2)
    style: str
    label: str | None
    color: int | str | None = None  # palette index, accent or helper; None: by style
    side: str | None = None  # left | right of a segment, seen along it; None: above or right
    pos: float | None = None  # where along the line its label sits (0 to 1); None: middle


@dataclass
class Arc:
    """An angle mark: a circular arc around `at` from angle `start` to `end`
    (radians) the short way round, with an arrowhead at `end`."""

    id: str
    at: tuple[expr.Expr, expr.Expr]
    r: expr.Expr
    start: expr.Expr
    end: expr.Expr
    label: str | None

    def points(self, env: dict[str, float], samples: int = ARC_SAMPLES) -> np.ndarray:
        """Points along the arc, shape (samples + 1, 2), in SI units."""
        cx, cy, r, a, b = (e.value(env) for e in (*self.at, self.r, self.start, self.end))
        t = a + sweep(a, b) * np.linspace(0, 1, samples + 1)
        return np.column_stack((cx + r * np.cos(t), cy + r * np.sin(t)))


def sweep(a: float, b: float) -> float:
    """The signed angle from direction a to direction b the short way, in (-pi, pi]."""
    return math.atan2(math.sin(b - a), math.cos(b - a))


@dataclass
class Impulse:
    """A Dirac impulse: an arrow at `x` whose height is its weight."""

    id: str
    x: expr.Expr
    weight: expr.Expr
    label: str | None


@dataclass
class Tick:
    at: expr.Expr
    label: str | None  # TeX; None: derived from the position

    def tex(self, at: float, decimal: str) -> str:
        """The label at display position `at`: given, typeset when symbolic
        (pi/2, tau, -sqrt(2)), else the number."""
        if self.label is not None:
            return self.label
        if not self.at.is_literal:
            return expr.to_tex(self.at, decimal)
        return format_number_tex(at, decimal=decimal)


@dataclass
class YAxis:
    min: float | None
    max: float | None
    unit: str | None
    label: str
    ticks: list[Tick] | None
    log: bool
    size: float = 1.0  # the panel's height relative to a plain one


@dataclass
class Panel:
    y: YAxis
    curves: list[Curve]
    points: list[Point] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    arcs: list[Arc] = field(default_factory=list)
    impulses: list[Impulse] = field(default_factory=list)
    bars: list[Bars] = field(default_factory=list)


@dataclass
class Model:
    """A canonical spec, parsed and checked, with its current param values."""

    var: str
    xmin: float
    xmax: float
    xunit: str | None
    xlabel: str
    xticks: list[Tick] | None
    xlog: bool
    params: list[Param]
    env: dict[str, float]
    panels: list[Panel]
    legend: bool | None
    axes: str | None  # overrides the theme
    title: str | None
    aspect: str | None = None  # equal: one scale for both axes

    @property
    def curves(self) -> list[Curve]:
        return [c for p in self.panels for c in p.curves]

    def sample(self, x: np.ndarray, curve: Curve) -> np.ndarray:
        y = curve.expr.evaluate({**self.env, self.var: x})
        y = np.array(np.broadcast_to(y, x.shape), dtype=float)
        if curve.domain:
            lo, hi = (e.value(self.env) for e in curve.domain)
            y[(x < lo) | (x > hi)] = np.nan
        return y

    def fill_area(self, curve: Curve, curves: list[Curve], samples: int = 400
                  ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """The shaded area of a curve with `fill`: runs of (x, upper, lower) where
        both bounds are defined."""
        lo, hi = self.xmin, self.xmax
        other = next((c for c in curves if c.id == curve.fill), None)
        spans = [c.domain for c in (curve, other) if c is not None and c.domain]
        if isinstance(curve.fill, tuple):
            spans.append(curve.fill)
        for a, b in spans:
            lo, hi = max(lo, self.value(a)), min(hi, self.value(b))
        if not lo < hi:
            return []
        x = np.linspace(lo, hi, samples)
        upper = self.sample(x, curve)
        lower = self.sample(x, other) if other else np.zeros_like(x)
        ok = np.isfinite(upper) & np.isfinite(lower)
        runs, start = [], None
        for k, good in enumerate([*ok, False]):
            if good and start is None:
                start = k
            elif not good and start is not None:
                if k - start > 1:
                    runs.append((x[start:k], upper[start:k], lower[start:k]))
                start = None
        return runs

    def stem_positions(self, curve: Curve) -> np.ndarray:
        """Where a sequence has samples: multiples of its spacing in view."""
        assert curve.stem is not None
        step = curve.stem.value(self.env)
        lo, hi = ((e.value(self.env) for e in curve.domain) if curve.domain
                  else (self.xmin, self.xmax))
        first, last = math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9)
        return np.arange(first, last + 1) * step

    def value(self, e: expr.Expr) -> float:
        return e.value(self.env)


def parse_ticks(raw: list[Any] | None, path: str, names: set[str]) -> list[Tick] | None:
    if raw is None:
        return None
    ticks = []
    for i, item in enumerate(raw):
        at, label = (item[0], item[1]) if isinstance(item, list) else (item, None)
        ticks.append(Tick(parse_expr(at, f"{path}[{i}]", names), label))
    return ticks


def _params(spec: dict[str, Any]) -> tuple[list[Param], dict[str, float]]:
    """Parse params in order (each may use the ones before it) and evaluate them."""
    params: list[Param] = []
    env: dict[str, float] = {}
    for name, p in spec.get("params", {}).items():
        path = f"params.{name}"
        known = set(env)
        if isinstance(p, dict):
            param = Param(
                name,
                parse_expr(p["value"], f"{path}.value", known),
                min=parse_expr(p["min"], f"{path}.min", known),
                max=parse_expr(p["max"], f"{path}.max", known),
                step=parse_expr(p["step"], f"{path}.step", known) if "step" in p else None,
                label=p.get("label"),
            )
            value, lo, hi = (e.value(env) for e in (param.value, param.min, param.max))
            if not lo < hi:
                raise SpecError(f"min must be below max (got {lo:g} … {hi:g})", path)
            if not lo <= value <= hi:
                raise SpecError(f"value {format_si(value, param.unit)} is outside "
                                f"[{format_si(lo, param.unit)}, {format_si(hi, param.unit)}]",
                                path)
        else:
            param = Param(name, parse_expr(p, path, known))
            value = param.value.value(env)
        if not math.isfinite(value):
            raise SpecError("evaluates to a non-finite number", path)
        params.append(param)
        env[name] = value
    return params, env


def canonical_params(spec: dict[str, Any]) -> None:
    """Sliders as mappings, in place, so a merge patch can target `params.tau.value`."""
    if "params" in spec:
        spec["params"] = {
            name: {"value": p[0], "min": p[1], "max": p[2]} if isinstance(p, list) else p
            for name, p in spec["params"].items()
        }


def params_env(spec: dict[str, Any]) -> dict[str, float]:
    """The params' current values (a slider's value), checked."""
    return _params(spec)[1]


def evaluate(value: Any, path: str, env: dict[str, float]) -> float:
    """A value (number, SI literal or expression over params) at the params' values."""
    return parse_expr(value, path, set(env)).value(env)


def _curve(fid: str, f: Any, path: str, names: set[str], var: str) -> Curve:
    if isinstance(f, str):
        return Curve(fid, parse_expr(f, path, names | {var}), fid)
    domain = f.get("domain")
    stem = f.get("stem")
    if f.get("marks") and stem in (None, False):
        raise SpecError("`marks` draws a sequence's samples as dots: set `stem` too",
                        f"{path}.marks")
    return Curve(
        fid, parse_expr(f["expr"], path, names | {var}), f.get("label", fid),
        f.get("style", "solid"), f.get("color"),
        parse_expr(f["at"], f"{path}.at", names) if "at" in f else None,
        tuple(parse_expr(v, f"{path}.domain", names) for v in domain) if domain else None,
        parse_expr(1 if stem is True else stem, f"{path}.stem", names)
        if stem not in (None, False) else None,
        bool(f.get("marks", False)),
        _fill(f.get("fill", False), f"{path}.fill", names, stem),
    )


def _fill(raw: Any, path: str, names: set[str], stem: Any
          ) -> bool | str | tuple[expr.Expr, expr.Expr]:
    if raw is False:
        return False
    if stem not in (None, False):
        raise SpecError("`fill` shades the area under a continuous curve, not a sequence", path)
    if isinstance(raw, list):
        a, b = (parse_expr(v, path, names) for v in raw)
        return a, b
    return raw  # True, or a curve's name (checked with its panel)


def _bars(bid: str, raw: dict[str, Any], path: str, names: set[str],
          env: dict[str, float]) -> Bars:
    """`{edges, heights}` (adjacent bins, a histogram) or `{at, width, heights}` (bars)."""
    heights = [parse_expr(h, f"{path}.heights", names).value(env) for h in raw["heights"]]
    if "edges" in raw:
        edges = [parse_expr(e, f"{path}.edges", names).value(env) for e in raw["edges"]]
        if len(edges) != len(heights) + 1:
            raise SpecError(f"{len(heights)} heights need {len(heights) + 1} edges "
                            f"(got {len(edges)})", f"{path}.edges")
        if any(b <= a for a, b in itertools.pairwise(edges)):
            raise SpecError("edges must increase", f"{path}.edges")
        rects = [(a, b, h) for a, b, h in zip(edges, edges[1:], heights)]
    elif "at" in raw:
        at = [parse_expr(v, f"{path}.at", names).value(env) for v in raw["at"]]
        if len(at) != len(heights):
            raise SpecError(f"{len(heights)} heights need as many positions in `at` "
                            f"(got {len(at)})", f"{path}.at")
        width = parse_expr(raw.get("width", _min_gap(at)), f"{path}.width", names).value(env)
        if not width > 0:
            raise SpecError("width must be above 0", f"{path}.width")
        rects = [(x - width / 2, x + width / 2, h) for x, h in zip(at, heights)]
    else:
        raise SpecError("expected `edges` (a histogram's bins) or `at` (bar positions)", path)
    return Bars(bid, rects, raw.get("label", bid), raw.get("color"))


def _min_gap(at: list[float]) -> float:
    """Default bar width: 80 % of the closest spacing (1 for a single bar)."""
    gaps = [b - a for a, b in itertools.pairwise(sorted(at)) if b > a]
    return 0.8 * min(gaps) if gaps else 1.0


def _line(lid: str, ln: dict[str, Any], path: str, names: set[str]) -> Line:
    if "from" in ln:
        coords = tuple(parse_expr(v, path, names) for v in (*ln["from"], *ln["to"]))
        kind = "segment"
    else:
        kind = "x" if "x" in ln else "y"
        coords = (parse_expr(ln[kind], path, names),)
    return Line(lid, kind, coords, ln.get("style", "helper"), ln.get("label"), ln.get("color"),
                ln.get("side"), ln.get("pos"))


def _arc(aid: str, raw: dict[str, Any], path: str, names: set[str]) -> Arc:
    cx, cy = (parse_expr(v, f"{path}.at", names) for v in raw["at"])
    r, start, end = (parse_expr(raw[k], f"{path}.{k}", names) for k in ("r", "from", "to"))
    return Arc(aid, (cx, cy), r, start, end, raw.get("label"))


def _impulse(iid: str, raw: Any, path: str, names: set[str]) -> Impulse:
    at, weight = raw if isinstance(raw, list) else (raw["at"], raw["weight"])
    label = raw.get("label") if isinstance(raw, dict) else None
    return Impulse(iid, parse_expr(at, path, names), parse_expr(weight, path, names), label)


def _panel(raw: dict[str, Any], prefix: str, names: set[str], env: dict[str, float],
           var: str) -> Panel:
    """One panel; `prefix` is where its fields sit in the spec (`` or `panels[1].`)."""
    points = []
    for pid, pt in raw.get("points", {}).items():
        px, py = pt if isinstance(pt, list) else (pt["x"], pt["y"])
        label = pt.get("label", default_label(pid)) if isinstance(pt, dict) else default_label(pid)
        path = f"{prefix}points.{pid}"
        points.append(Point(pid, parse_expr(px, path, names), parse_expr(py, path, names), label,
                            bool(pt.get("open", False)) if isinstance(pt, dict) else False))
    ys = raw.get("y", {})
    ymin = parse_expr(ys["min"], f"{prefix}y.min", names).value(env) if "min" in ys else None
    ymax = parse_expr(ys["max"], f"{prefix}y.max", names).value(env) if "max" in ys else None
    if ymin is not None and ymax is not None and not ymin < ymax:
        raise SpecError(f"min must be below max (got {ymin:g} … {ymax:g})", f"{prefix}y")
    log = bool(ys.get("log"))
    if log and any(v is not None and v <= 0 for v in (ymin, ymax)):
        raise SpecError("a log axis needs min and max above 0", f"{prefix}y")
    impulses = [_impulse(iid, imp, f"{prefix}impulses.{iid}", names)
                for iid, imp in raw.get("impulses", {}).items()]
    if log and impulses:
        raise SpecError("impulses need a linear y axis (they start at 0)", f"{prefix}impulses")
    curves = [_curve(fid, f, f"{prefix}f.{fid}", names, var)
              for fid, f in raw.get("f", {}).items()]
    for c in curves:
        if isinstance(c.fill, str) and c.fill not in {o.id for o in curves if o is not c}:
            raise SpecError(f"`{c.fill}` is not another curve of this panel "
                            f"(curves: {', '.join(o.id for o in curves)})",
                            f"{prefix}f.{c.id}.fill")
        if c.fill is not False and log:
            raise SpecError("`fill` needs a linear y axis (it shades down to 0)",
                            f"{prefix}f.{c.id}.fill")
    bars = [_bars(bid, b, f"{prefix}bars.{bid}", names, env)
            for bid, b in raw.get("bars", {}).items()]
    if log and bars:
        raise SpecError("bars need a linear y axis (they start at 0)", f"{prefix}bars")
    return Panel(
        YAxis(ymin, ymax, ys.get("unit"), ys.get("label", ""),
              parse_ticks(ys.get("ticks"), f"{prefix}y.ticks", names), log, ys.get("size", 1.0)),
        curves, points,
        [_line(lid, ln, f"{prefix}lines.{lid}", names) for lid, ln in raw.get("lines", {}).items()],
        [_arc(aid, a, f"{prefix}arcs.{aid}", names) for aid, a in raw.get("arcs", {}).items()],
        impulses, bars)


def _check_stems(model: Model, sliders: set[str]) -> None:
    for i, panel in enumerate(model.panels):
        for c in panel.curves:
            if c.stem is None:
                continue
            path = f"{'' if len(model.panels) == 1 else f'panels[{i}].'}f.{c.id}.stem"
            if c.stem.names & sliders:
                raise SpecError("the spacing may not depend on a slider", path)
            step = c.stem.value(model.env)
            if not step > 0:
                raise SpecError(f"spacing must be above 0 (got {step:g})", path)
            n = len(model.stem_positions(c))
            if n > MAX_STEMS:
                raise SpecError(f"{n} samples in view (at most {MAX_STEMS}); widen the "
                                f"spacing or narrow x", path)


def build_model(spec: dict[str, Any]) -> Model:
    xs = spec["x"]
    var = xs["var"]
    if var in spec.get("params", {}):
        raise SpecError(f"`{var}` is both the x variable and a param", f"params.{var}")
    params, env = _params(spec)
    names = set(env)
    lo_e, hi_e = parse_expr(xs["min"], "x.min", names), parse_expr(xs["max"], "x.max", names)
    xmin, xmax = lo_e.value(env), hi_e.value(env)
    if not xmin < xmax:
        raise SpecError(f"min must be below max (got {xmin:g} … {xmax:g})", "x")
    xlog = bool(xs.get("log"))
    if xlog and xmin <= 0:
        raise SpecError(f"a log axis needs min above 0 (got {xmin:g})", "x.min")
    aspect = spec.get("aspect")
    if aspect == "equal" and (xlog or any(p.get("y", {}).get("log")
                                          for p in spec.get("panels", [spec]))):
        raise SpecError("aspect: equal needs linear axes", "aspect")
    if "panels" in spec:
        panels = [_panel(p, f"panels[{i}].", names, env, var)
                  for i, p in enumerate(spec["panels"])]
    else:
        panels = [_panel(spec, "", names, env, var)]
    seen: set[str] = set()
    for p in panels:
        for el in (*p.curves, *p.points, *p.lines, *p.arcs, *p.impulses, *p.bars):
            if el.id in seen:
                raise SpecError(f"`{el.id}` names two things; ids must be unique in a plot",
                                "panels" if "panels" in spec else None)
            seen.add(el.id)
    model = Model(
        var=var, xmin=xmin, xmax=xmax, xunit=xs.get("unit") or lo_e.unit or hi_e.unit,
        xlabel=xs["label"] if "label" in xs else default_label(var),  # "": none
        xticks=parse_ticks(xs.get("ticks"), "x.ticks", names), xlog=xlog, params=params, env=env,
        panels=panels, legend=spec.get("legend"), axes=spec.get("axes"), title=spec.get("title"),
        aspect=aspect,
    )
    _check_stems(model, {p.name for p in params if p.slider})
    return model


# -- layout ----------------------------------------------------------------------


def decade_ticks(lo: float, hi: float) -> list[tuple[float, str]]:
    """Ticks at powers of ten in [lo, hi], at most about eight of them."""
    first, last = math.ceil(math.log10(lo) - 1e-9), math.floor(math.log10(hi) + 1e-9)
    step = max(1, math.ceil((last - first + 1) / 8))
    return [(10.0 ** k, f"10^{{{k}}}") for k in range(first, last + 1, step)]


@dataclass
class PanelLayout:
    panel: Panel
    ys: list[np.ndarray]  # per curve: samples at Layout.x, or at its stem positions
    ymin: float
    ymax: float
    yscale: float
    ylabel: str


@dataclass
class Layout:
    """What both renderers draw: ranges in SI units, display scales and labels.
    A log axis has scale 1; the renderers draw it logarithmically."""

    model: Model
    theme: Theme
    x: np.ndarray
    xscale: float
    xlabel: str
    panels: list[PanelLayout]

    @property
    def legend(self) -> bool:
        m = self.model
        if m.legend is not None:
            return m.legend
        named = [c for c in m.curves if c.label]  # label "": a piece of another curve
        return len(named) > 1 and not any(c.at for c in m.curves)

    def ticks(self, axis: str, panel: int = 0) -> list[tuple[float, str, str | None]] | None:
        """(position in display units, TeX label, the position's expression if it
        depends on a param) for explicit ticks; decades on a log axis without
        explicit ticks."""
        if axis == "x":
            ticks, scale, log = self.model.xticks, self.xscale, self.model.xlog
            lo, hi = self.model.xmin, self.model.xmax
        else:
            pl = self.panels[panel]
            ticks, scale, log = pl.panel.y.ticks, pl.yscale, pl.panel.y.log
            lo, hi = pl.ymin, pl.ymax
        if ticks is None:
            return [(at, label, None) for at, label in decade_ticks(lo, hi)] if log else None
        params = self.model.env.keys()
        return [(at := self.model.value(t.at) / scale, t.tex(at, self.theme.decimal),
                 t.at.src if t.at.names & params else None)
                for t in ticks]

    def height(self, panel: int) -> float:
        """The panel's height in cm, its tick labels included."""
        return (4.2 if len(self.panels) > 1 else 5.6) * self.panels[panel].panel.y.size

    def page(self, panel: int) -> Page:
        pl = self.panels[panel]
        m = self.model
        x, y = (m.xmin, m.xmax, m.xlog), (pl.ymin, pl.ymax, pl.panel.y.log)
        width, height = WIDTH - LABEL_ROOM, self.height(panel) - LABEL_ROOM
        if m.aspect == "equal":  # one scale: the box shrinks along one side
            unit = min(width / (x[1] - x[0]), height / (y[1] - y[0]))
            width, height = unit * (x[1] - x[0]), unit * (y[1] - y[0])
        return Page(x, y, width, height)

    def labels(self, panel: int, spots: dict[str, list[float]] | None = None
               ) -> dict[str, tuple[float, str]]:
        """Where each curve's and point's label goes: its x (SI units) and the
        TikZ anchor there, the corner of its point clear of the curves, lines,
        axes, earlier labels and the axis box. A curve in `spots` may take
        any of those x for its label instead of its `at`."""
        pl, m = self.panels[panel], self.model
        page = self.page(panel)
        frame = placement.Box(0, 0, page.width, page.height)
        scene = placement.Scene(frame)
        for curve, y in zip(pl.panel.curves, pl.ys):
            if curve.stem:
                for x, v in zip(m.stem_positions(curve), y):
                    scene.add_line(page([x, x], [0, v]))
            else:
                scene.add_line(page(self.x, y))
        for ln in pl.panel.lines:
            scene.add_line(page(*_line_ends(ln, m, (m.xmin, m.xmax, pl.ymin, pl.ymax))))
        for arc in pl.panel.arcs:
            pts = arc.points(m.env)
            scene.add_line(page(pts[:, 0], pts[:, 1]))
        for imp in pl.panel.impulses:
            x = m.value(imp.x)
            scene.add_line(page([x, x], [0, m.value(imp.weight)]))
        if self.middle(panel):
            scene.add_line(page([m.xmin, m.xmax], [0, 0]))
            scene.add_line(page([0, 0], [pl.ymin, pl.ymax]))
        else:
            scene.add_line(np.array([(frame.x0, frame.y0), (frame.x1, frame.y0),
                                     (frame.x1, frame.y1), (frame.x0, frame.y1),
                                     (frame.x0, frame.y0)]))
        labels = {}
        for curve in pl.panel.curves:
            xs = (spots or {}).get(curve.id) or ([m.value(curve.at)] if curve.at else [])
            if xs:
                ys = m.sample(np.array(xs, dtype=float), curve)
                spot, anchor = scene.place(
                    [(tuple(p), a) for p in page(xs, ys) for a in placement.ABOVE],
                    placement.text_size(curve.label))
                labels[curve.id] = (xs[spot // len(placement.ABOVE)], anchor)
        for pt in pl.panel.points:
            if pt.label:
                x = m.value(pt.x)
                at = tuple(page([x], [m.value(pt.y)])[0])
                _, anchor = scene.place([(at, a) for a in placement.ABOVE_LEFT],
                                        placement.text_size(pt.label))
                labels[pt.id] = (x, anchor)
        return labels

    def anchors(self, panel: int) -> dict[str, str]:
        """The TikZ anchor of each curve's and point's label (see `labels`)."""
        return {k: anchor for k, (_, anchor) in self.labels(panel).items()}

    def middle(self, panel: int) -> bool:
        """Axes through the origin rather than a box (never with a log axis)."""
        m = self.model
        return (m.axes or self.theme.axes) == "middle" and not (m.xlog or
                                                                self.panels[panel].panel.y.log)

    def tick_data(self, axis: str, panel: int = 0) -> list[list[Any]] | None:
        """Ticks for the browser: [position, label], plus the expression (SI
        units) for one that follows a slider."""
        ticks = self.ticks(axis, panel)
        if ticks is None:
            return None
        return [[at, label, src] if src else [at, label] for at, label, src in ticks]


@dataclass
class Page:
    """A panel's axis box on the page: data (SI units) to cm from its lower left."""

    x: tuple[float, float, bool]  # min, max, log
    y: tuple[float, float, bool]
    width: float
    height: float

    def __call__(self, x: Any, y: Any) -> np.ndarray:
        def scale(v: Any, axis: tuple[float, float, bool], size: float) -> np.ndarray:
            lo, hi, log = axis
            v = np.asarray(v, dtype=float)
            if log:
                with np.errstate(divide="ignore", invalid="ignore"):
                    v, lo, hi = np.log10(v), math.log10(lo), math.log10(hi)
            return (v - lo) / (hi - lo) * size

        return np.column_stack((scale(x, self.x, self.width), scale(y, self.y, self.height)))


def auto_range(values: list[np.ndarray]) -> tuple[float, float]:
    """A y range for the values. Poles (tan, 1/x) must not flatten the rest:
    a range spanning many orders beyond the bulk of the values uses percentiles."""
    finite = np.concatenate([v[np.isfinite(v)] for v in values]) if values else np.array([])
    if not finite.size:
        return -1.0, 1.0
    lo, hi = float(finite.min()), float(finite.max())
    p_lo, p_hi = (float(v) for v in np.percentile(finite, [2, 98]))
    bulk = max(p_hi - p_lo, 1e-300)
    if hi - lo > 20 * bulk:
        lo, hi = p_lo - 0.5 * bulk, p_hi + 0.5 * bulk
    if hi - lo < 1e-12 * max(1.0, abs(hi)):
        lo, hi = lo - 1, hi + 1
    return lo, hi


def _panel_layout(model: Model, panel: Panel, x: np.ndarray, theme: Theme) -> PanelLayout:
    ys = [model.sample(model.stem_positions(c) if c.stem else x, c) for c in panel.curves]
    values = list(ys)
    if any(c.stem or c.fill is True or isinstance(c.fill, tuple) for c in panel.curves) \
            or panel.impulses or panel.bars:
        values.append(np.zeros(1))  # stems, impulses, bars and fills start at 0
    values += [np.array([model.value(i.weight)]) for i in panel.impulses]
    values += [np.array([h for _, _, h in b.rects]) for b in panel.bars]
    if not values:  # points alone (a distribution's support): their own range
        values = [np.array([model.value(pt.y) for pt in panel.points])]
    y = panel.y
    if y.log:
        positive = [v[v > 0] for v in values]
        logs = [np.log10(v) for v in positive if v.size]
        lo, hi = auto_range(logs) if logs else (0.0, 1.0)
        pad = 0.05 * (hi - lo)
        ymin = y.min if y.min is not None else 10 ** (lo - pad)
        ymax = y.max if y.max is not None else 10 ** (hi + pad)
        scale, prefix = 1.0, ""
    else:
        lo, hi = auto_range(values)
        pad = 0.05 * (hi - lo)
        ymin = y.min if y.min is not None else lo - pad
        ymax = y.max if y.max is not None else hi + pad
        # An SI prefix only makes sense with a unit: `u / mV`, never a bare `m`.
        scale, prefix = choose_prefix(max(abs(ymin), abs(ymax))) if y.unit else (1.0, "")
    if not ymin < ymax:
        raise SpecError(f"min must be below max (got {ymin:g} … {ymax:g})", "y")
    return PanelLayout(panel, ys, ymin, ymax, scale,
                       axis_label(y.label, prefix, y.unit, theme.units))


def build_layout(model: Model, theme: Theme) -> Layout:
    if model.xlog:
        x = np.geomspace(model.xmin, model.xmax, SAMPLES)
        xscale, xprefix = 1.0, ""
    else:
        x = np.linspace(model.xmin, model.xmax, SAMPLES)
        xscale, xprefix = (choose_prefix(max(abs(model.xmin), abs(model.xmax))) if model.xunit
                           else (1.0, ""))
    return Layout(model, theme, x, xscale,
                  axis_label(model.xlabel, xprefix, model.xunit, theme.units),
                  [_panel_layout(model, p, x, theme) for p in model.panels])


INK = "#111111"  # lines without a colour


def palette_color(color: int | str | None, theme: Theme, default: str) -> str:
    """A palette index, `accent` or `helper` as a colour; `default` for None."""
    if color is None:
        return default
    if color == "accent":
        return theme.accent
    if color == "helper":
        return theme.helper
    return theme.color(int(color))


def curve_color(curve: Curve, index: int, theme: Theme) -> str:
    return palette_color(curve.color, theme, theme.color(index))


def bar_color(bars: Bars, index: int, theme: Theme) -> str:
    """Bars take the palette from its end, clear of the curves' first colours."""
    return palette_color(bars.color, theme, theme.palette[-1 - index % len(theme.palette)])


def line_color(line: Line, theme: Theme) -> str:
    return palette_color(line.color, theme, theme.helper if line.style == "helper" else INK)


def break_poles(y: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """NaN between neighbours that leave the view on opposite sides (a pole),
    so no line is drawn straight through it."""
    y = y.copy()
    above, below = y > hi, y < lo
    jump = (above[:-1] & below[1:]) | (below[:-1] & above[1:])
    y[1:][jump] = np.nan
    return y


def _line_ends(ln: Line, model: Model, view: tuple[float, float, float, float]
               ) -> tuple[list[float], list[float]]:
    """A helper line's ends (SI units), xs and ys: across the view for x and y lines."""
    x0, x1, y0, y1 = view
    if ln.kind == "x":
        x = model.value(ln.coords[0])
        return [x, x], [y0, y1]
    if ln.kind == "y":
        y = model.value(ln.coords[0])
        return [x0, x1], [y, y]
    v = [model.value(c) for c in ln.coords]
    return [v[0], v[2]], [v[1], v[3]]


def _num(v: float) -> str:
    return f"{v:.6g}" if math.isfinite(v) else "nan"


class Plot(Component):
    kind = "plot"
    layout_hint = "move a label (`at`, `pos`, `side`) or change the range or `ticks`"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Canonical form: `x` and sliders as mappings, so merge patches can
        target `x.max` or `params.tau.value`."""
        spec = dict(spec)
        if isinstance(spec["x"], list):
            var, lo, hi = spec["x"]
            spec["x"] = {"var": var, "min": lo, "max": hi}
        canonical_params(spec)
        if "panels" in spec and (extra := [k for k in PANEL_KEYS if k in spec]):
            raise SpecError(f"`{extra[0]}` goes into each panel when `panels` is given",
                            extra[0])
        for i, panel in enumerate(spec.get("panels", [spec])):
            if not any(k in panel for k in ("f", "impulses", "bars", "points", "panels")):
                where = f"panels[{i}]" if "panels" in spec else None
                raise SpecError("needs `f` (curves), `impulses`, `bars`, `points` or `panels`",
                                where)
        build_model(spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        layout = build_layout(build_model(spec), theme)
        model = layout.model
        params = []
        info: dict[str, Info] = {}
        for p in model.params:
            if p.slider:
                lo, hi = p.min.value(model.env), p.max.value(model.env)  # type: ignore[union-attr]
                params.append({
                    "name": p.name, "value": model.env[p.name], "min": lo, "max": hi,
                    "step": p.step.value(model.env) if p.step else None, "unit": p.unit,
                    "label": p.label or default_label(p.name)})
                info[p.name] = Info(p.name, f"slider {format_si(lo, p.unit)} … "
                                            f"{format_si(hi, p.unit)}")
            else:
                params.append({"name": p.name, "expr": p.value.src})
                info[p.name] = Info(p.name, f"= {p.value.src}")
        panels = []
        index = 0  # curves are coloured by position across panels
        for i, pl in enumerate(layout.panels):
            panel = pl.panel
            anchors = layout.anchors(i)
            curves = []
            for c in panel.curves:
                curve: dict[str, Any] = {"id": c.id, "expr": c.expr.src, "label": c.label,
                                         "color": curve_color(c, index, theme), "style": c.style}
                index += 1
                if c.at:
                    curve["at"] = c.at.src
                    curve["anchor"] = anchors[c.id]
                if c.domain:
                    curve["domain"] = [c.domain[0].src, c.domain[1].src]
                if c.stem:
                    curve["stem"] = c.stem.src
                if c.marks:
                    curve["marks"] = True
                if c.fill is not False:
                    curve["fill"] = ([e.src for e in c.fill] if isinstance(c.fill, tuple)
                                     else c.fill)
                curves.append(curve)
                info[c.id] = Info(c.id, ("sequence " if c.stem else "") + c.expr.src)
            for pt in panel.points:
                info[pt.id] = Info(pt.id, f"point ({pt.x.src}, {pt.y.src})")
            for ln in panel.lines:
                info[ln.id] = Info(ln.id, f"{ln.style} line" + (f" {ln.label}" if ln.label else ""))
            for arc in panel.arcs:
                deg = math.degrees(sweep(*(model.value(e) for e in (arc.start, arc.end))))
                info[arc.id] = Info(arc.id, f"angle {deg:.3g}°")
            for imp in panel.impulses:
                info[imp.id] = Info(imp.id, f"Dirac impulse at {imp.x.src}, "
                                            f"weight {imp.weight.src}")
            for b in panel.bars:
                info[b.id] = Info(b.id, f"{len(b.rects)} bars, heights "
                                        + ", ".join(f"{h:.4g}" for _, _, h in b.rects))
            panels.append({
                "y": {"min": pl.ymin, "max": pl.ymax, "scale": pl.yscale, "unit": panel.y.unit,
                      "label": pl.ylabel, "log": panel.y.log, "size": panel.y.size,
                      # An equal-aspect view keeps its range: growing y would distort it.
                      "auto": (panel.y.min is None or panel.y.max is None)
                      and model.aspect != "equal",
                      "ticks": layout.tick_data("y", i)},
                "f": curves,
                "points": [{"id": pt.id, "x": pt.x.src, "y": pt.y.src, "label": pt.label,
                            "anchor": anchors.get(pt.id), **({"open": True} if pt.open else {})}
                           for pt in panel.points],
                "lines": [{"id": ln.id, "kind": ln.kind, "coords": [c.src for c in ln.coords],
                           "style": ln.style, "label": ln.label, "side": ln.side,
                           "pos": ln.pos, "color": line_color(ln, theme)}
                          for ln in panel.lines],
                "arcs": [{"id": a.id, "at": [a.at[0].src, a.at[1].src], "r": a.r.src,
                          "from": a.start.src, "to": a.end.src, "label": a.label}
                         for a in panel.arcs],
                "impulses": [{"id": imp.id, "at": imp.x.src, "weight": imp.weight.src,
                              "label": self._impulse_label(imp, theme)} for imp in panel.impulses],
                "bars": [{"id": b.id, "label": b.label, "color": bar_color(b, k, theme),
                          "rects": [list(r) for r in b.rects]}
                         for k, b in enumerate(panel.bars)],
            })
        data = {
            "title": model.title,
            "x": {"var": model.var, "min": model.xmin, "max": model.xmax,
                  "scale": layout.xscale, "unit": model.xunit, "label": layout.xlabel,
                  "log": model.xlog, "ticks": layout.tick_data("x")},
            "params": params, "panels": panels,
            "legend": layout.legend, "axes": model.axes or theme.axes, "aspect": model.aspect,
        }
        return Rendered(info=info, data=data)

    @staticmethod
    def _impulse_label(imp: Impulse, theme: Theme) -> str:
        """The weight in parentheses beside the arrow, unless labelled."""
        return imp.label if imp.label is not None else \
            f"({expr.to_tex(imp.weight, theme.decimal)})"

    # -- static figure ---------------------------------------------------------------

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        layout = build_layout(build_model(spec), theme)
        model = layout.model
        lines = [tex_color(f"napkinc{i}", curve_color(c, i, theme))
                 for i, c in enumerate(model.curves)]
        lines += [tex_color(f"napkinl{i}", line_color(ln, theme))
                  for i, ln in enumerate(ln for p in model.panels for ln in p.lines)]
        lines += [tex_color("napkinhelper", theme.helper), "\\begin{tikzpicture}"]
        first_line = 0
        index = 0
        for i, pl in enumerate(layout.panels):
            lines.append("\\begin{axis}[" + ",\n  ".join(self._axis_options(layout, i)) + "]")
            lines += self._panel_tex(layout, pl, layout.anchors(i), index, first_line)
            lines.append("\\end{axis}")
            index += len(pl.panel.curves)
            first_line += len(pl.panel.lines)
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def _panel_tex(self, layout: Layout, pl: PanelLayout, anchors: dict[str, str], first: int,
                   first_line: int) -> list[str]:
        model, sx, sy = layout.model, layout.xscale, pl.yscale
        lines = []
        span = pl.ymax - pl.ymin
        for k, b in enumerate(pl.panel.bars):  # first: under the curves
            lines += self._bars_tex(b, k, layout, sx, sy)
        for n, curve in enumerate(pl.panel.curves):
            if curve.fill is not False:
                lines += self._fill_tex(curve, f"napkinc{first + n}", pl, model, sx, sy)
        for n, (curve, y) in enumerate(zip(pl.panel.curves, pl.ys)):
            i = first + n
            if curve.stem:
                xs = model.stem_positions(curve)
                coords = " ".join(f"({_num(x / sx)},{_num(v / sy)})" for x, v in zip(xs, y))
                how = "only marks" if curve.marks else f"ycomb, {STYLES_TEX['solid']}"
                lines.append(f"\\addplot[napkin id={curve.id}, color=napkinc{i}, {how},"
                             f" mark=*, mark size={1.1 if curve.marks else 1.5}pt]"
                             f" coordinates {{{coords}}};")
            else:
                y = break_poles(y, pl.ymin, pl.ymax)
                if not pl.panel.y.log:  # clip far outside the view: pgfplots overflows
                    y = np.clip(y, pl.ymin - span, pl.ymax + span)
                coords = " ".join(f"({_num(x / sx)},{_num(v / sy)})"
                                  for x, v in zip(layout.x, y))
                unlisted = ", forget plot" if not curve.label else ""
                lines.append(f"\\addplot[napkin id={curve.id}, color=napkinc{i},"
                             f" {STYLES_TEX[curve.style]}, mark=none{unlisted}]"
                             f" coordinates {{{coords}}};")
            if layout.legend and curve.label:
                lines.append(f"\\addlegendentry{{${curve.label}$}}")
            if curve.at:
                ax = model.value(curve.at)
                ay = float(model.sample(np.array([ax]), curve)[0])
                lines.append(f"\\node[anchor={anchors[curve.id]}, text=napkinc{i}, "
                             f"font=\\small] at (axis cs:{_num(ax / sx)},{_num(ay / sy)}) "
                             f"{{${curve.label}$}};")
        view = (model.xmin / sx, model.xmax / sx, pl.ymin / sy, pl.ymax / sy)
        lines += [self._line_tex(ln, f"napkinl{first_line + k}", model, sx, sy, view)
                  for k, ln in enumerate(pl.panel.lines)]
        lines += [self._arc_tex(arc, model, sx, sy) for arc in pl.panel.arcs]
        for imp in pl.panel.impulses:
            x, w = model.value(imp.x) / sx, model.value(imp.weight) / sy
            where = "above" if w >= 0 else "below"
            lines.append(
                f"\\pgfplotsextra{{\\napkinbegin{{{imp.id}}}\\draw[-{{Stealth[length=2.2mm]}},"
                f" line width=1pt] (axis cs:{_num(x)},0) -- (axis cs:{_num(x)},{_num(w)})"
                f" node[{where}, font=\\small] {{${self._impulse_label(imp, layout.theme)}$}};"
                f"\\napkinend}}")
        for pt in pl.panel.points:
            px, py = model.value(pt.x) / sx, model.value(pt.y) / sy
            label = (f" node[anchor={anchors[pt.id]}, font=\\small] {{${pt.label}$}}"
                     if pt.label else "")
            hollow = ", mark options={fill=white}" if pt.open else ""
            lines.append(f"\\addplot[napkin id={pt.id}, only marks, mark=*, mark size=1.6pt"
                         f"{hollow}, forget plot] coordinates {{({_num(px)},{_num(py)})}}{label};")
        return lines

    @staticmethod
    def _fill_tex(curve: Curve, color: str, pl: PanelLayout, model: Model, sx: float,
                  sy: float) -> list[str]:
        """A hatched, lightly tinted area under the curve (or between two)."""
        span = pl.ymax - pl.ymin
        out = []
        for x, upper, lower in model.fill_area(curve, pl.panel.curves):
            upper, lower = (np.clip(v, pl.ymin - span, pl.ymax + span) for v in (upper, lower))
            ring = [*zip(x, upper), *zip(x[::-1], lower[::-1])]
            path = " -- ".join(f"(axis cs:{_num(a / sx)},{_num(b / sy)})" for a, b in ring)
            out.append(f"\\pgfplotsextra{{\\fill[{color}, fill opacity=0.15] {path} -- cycle;"
                       f"\\fill[pattern=north east lines, pattern color={color}] {path}"
                       " -- cycle;}")
        return out

    @staticmethod
    def _bars_tex(b: Bars, k: int, layout: Layout, sx: float, sy: float) -> list[str]:
        """Filled rectangles from 0 under the curves, one id for the whole set."""
        # pgfplots draws later, so a named colour would hold the last set's value by then
        hex_ = bar_color(b, k, layout.theme)[1:]
        r, g, b_ = (int(hex_[i:i + 2], 16) for i in (0, 2, 4))
        color = f"{{rgb,255:red,{r};green,{g};blue,{b_}}}"
        style = f"fill={color}, fill opacity=0.35, draw={color}"
        rects = " ".join(f"(axis cs:{_num(x0 / sx)},0) rectangle (axis cs:{_num(x1 / sx)},"
                         f"{_num(h / sy)})" for x0, x1, h in b.rects)
        out = [f"\\pgfplotsextra{{\\napkinbegin{{{b.id}}}\\filldraw[{style}, "
               f"line width=0.6pt] {rects};\\napkinend}}"]
        if layout.legend and b.label:
            out.append(f"\\addlegendimage{{area legend, {style}}}"
                       f"\\addlegendentry{{${b.label}$}}")
        return out

    @staticmethod
    def _axis_options(layout: Layout, index: int) -> list[str]:
        theme, model = layout.theme, layout.model
        pl = layout.panels[index]
        last = index == len(layout.panels) - 1
        x0, x1 = model.xmin / layout.xscale, model.xmax / layout.xscale
        y0, y1 = pl.ymin / pl.yscale, pl.ymax / pl.yscale
        options = [
            # Each curve is clipped to the axis; labels and annotations are not.
            f"width={WIDTH:g}cm", f"height={layout.height(index):.3g}cm",
            "clip mode=individual",
            "scaled ticks=false",  # SI prefixes come from napkin, not a ·10^4 on the label
            "unbounded coords=jump", "label style={font=\\small}",
            "tick label style={font=\\small}", "legend style={draw=none,font=\\small}",
            "legend pos=outer north east", "legend cell align=left",
            f"xmin={_num(x0)}", f"xmax={_num(x1)}", f"ymin={_num(y0)}", f"ymax={_num(y1)}",
            f"name=napkinpanel{index}",
        ]
        if index:
            options += [f"at={{(napkinpanel{index - 1}.below south west)}}",
                        "anchor=above north west", "yshift=-0.35cm"]
        if last:
            if layout.xlabel:
                options.append(f"xlabel={{${layout.xlabel}$}}")
        else:
            options.append("xticklabels={}")
        if model.aspect == "equal":
            options.append("axis equal image")
        if model.xlog:
            options.append("xmode=log")
        if pl.panel.y.log:
            options.append("ymode=log")
        middle = layout.middle(index)
        if middle:
            options += MIDDLE_AXES
        else:
            options += ["axis lines=box", "grid=major", "grid style={black!12}"]
        if theme.decimal == "comma":
            options.append("/pgf/number format/use comma, /pgf/number format/1000 sep={\\,}")
        for axis in ("x", "y"):
            ticks = layout.ticks(axis, index)
            if ticks is None:
                continue
            if not ticks:  # pgfplots reads an empty list as the default ticks
                options.append(f"{axis}tick=\\empty")
                continue
            at, labels, _ = zip(*ticks, strict=True)
            options.append(f"{axis}tick={{{','.join(map(_num, at))}}}")
            if axis == "y" or last:
                options.append(f"{axis}ticklabels={{{','.join(f'${lab}$' for lab in labels)}}}")
        if pl.ylabel:
            options.append(f"ylabel={{${pl.ylabel}$}}")
        if model.title and index == 0:
            options.append(f"title={{{model.title}}}")
            if middle and pl.ylabel:  # the y label sits above the axis: clear it
                options.append("title style={yshift=1.1em}")
        return options

    @staticmethod
    def _line_tex(ln: Line, color: str, model: Model, sx: float, sy: float,
                  view: tuple[float, float, float, float]) -> str:
        x0, x1, y0, y1 = view
        xs, ys = _line_ends(ln, model, (x0 * sx, x1 * sx, y0 * sy, y1 * sy))
        a, b = (xs[0] / sx, ys[0] / sy), (xs[1] / sx, ys[1] / sy)
        label = ""
        if ln.label:
            if ln.side:  # TikZ's auto is the left side seen along the path
                where = "auto" if ln.side == "left" else "auto, swap"
            elif abs(a[1] - b[1]) * (x1 - x0) < abs(a[0] - b[0]) * (y1 - y0):
                where = "above"
            else:
                where = "right"
            at = "midway" if ln.pos is None else f"pos={ln.pos:.3g}"
            label = f" node[{at}, {where}, font=\\small] {{${ln.label}$}}"
        # pgfplots draws at \end{axis}; \pgfplotsextra makes the id group wrap that.
        return (f"\\pgfplotsextra{{\\napkinbegin{{{ln.id}}}\\draw[{LINES_TEX[ln.style]}, "
                f"color={color}] "
                f"(axis cs:{_num(a[0])},{_num(a[1])}) -- (axis cs:{_num(b[0])},{_num(b[1])})"
                f"{label};\\napkinend}}")

    @staticmethod
    def _arc_tex(arc: Arc, model: Model, sx: float, sy: float) -> str:
        """The arc as a polyline (pgfplots would draw arcs in screen units) with
        its label just outside the middle of the arc."""
        a, b = (model.value(e) for e in (arc.start, arc.end))
        if abs(sweep(a, b)) < math.radians(0.5):  # in phase: nothing to mark
            return ""
        pts = arc.points(model.env)
        coords = " -- ".join(f"(axis cs:{_num(x / sx)},{_num(y / sy)})" for x, y in pts)
        label = ""
        if arc.label:
            cx, cy, r = (model.value(e) for e in (*arc.at, arc.r))
            mid = a + sweep(a, b) / 2
            lx, ly = cx + ARC_LABEL * r * math.cos(mid), cy + ARC_LABEL * r * math.sin(mid)
            label = (f" \\node[font=\\small] at (axis cs:{_num(lx / sx)},{_num(ly / sy)})"
                     f" {{${arc.label}$}};")
        return (f"\\pgfplotsextra{{\\napkinbegin{{{arc.id}}}\\draw[-{{Stealth[length=1.8mm]}},"
                f" line width=0.6pt] {coords};{label}\\napkinend}}")

    # -- interaction -----------------------------------------------------------------

    def set_param(self, spec: dict[str, Any], name: str, value: float) -> dict[str, Any]:
        model = build_model(spec)
        param = next((p for p in model.params if p.name == name and p.slider), None)
        if param is None:
            raise ValueError(f"`{name}` is not a slider")
        lo, hi = param.min.value(model.env), param.max.value(model.env)  # type: ignore[union-attr]
        value = min(max(value, lo), hi)
        params = dict(spec["params"])
        params[name] = {**params[name], "value": format_si(value, param.unit, ascii=True)}
        return {**spec, "params": params}

    def param_text(self, spec: dict[str, Any], name: str) -> str:
        model = build_model(spec)
        param = next(p for p in model.params if p.name == name)
        return format_si(model.env[name], param.unit)

    def probe(self, spec: dict[str, Any], element: str, x: float) -> str:
        model = build_model(spec)
        curve = next((c for c in model.curves if c.id == element), None)
        if curve is None:
            raise ValueError(f"no curve `{element}`")
        panel = next(p for p in model.panels if curve in p.curves)
        if curve.stem:  # the nearest sample
            xs = model.stem_positions(curve)
            x = float(xs[np.argmin(np.abs(xs - x))]) if len(xs) else x
        y = float(model.sample(np.array([x]), curve)[0])
        return (f"{model.var}={format_si(x, model.xunit)}: "
                f"{element}={format_si(y, panel.y.unit)}")
