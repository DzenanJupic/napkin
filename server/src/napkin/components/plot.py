"""plot: functions of one variable with slider params.

The server computes the layout (ranges, SI axis scaling, ticks, labels) once;
the browser draws with JSXGraph and re-evaluates expressions as sliders move.
The static figure is pgfplots with coordinates sampled here, so curves are
computed from the formula, never by pgfplots' own math.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import expr
from ..blocks import SpecError
from ..theme import Theme, tex_color
from ..units import choose_prefix, format_number_tex, format_si, unit_tex
from .base import Component, Info, Rendered

SAMPLES = 800  # enough for ~40 periods of a carrier in view

STYLES_TEX = {
    "solid": "line width=1pt", "dashed": "dashed, line width=1pt",
    "dotted": "dotted, line width=1pt", "thin": "line width=0.5pt", "bold": "line width=1.8pt",
}
LINES_TEX = {
    "helper": "napkinhelper, line width=0.5pt, dashed",
    "dim": "<->, >={Stealth[length=2mm]}, line width=0.5pt",
    "solid": "line width=0.5pt",
}


def default_label(name: str) -> str:
    """TeX for a bare name: `tau` -> `\\tau`, `omega0` -> `\\omega_{0}`."""
    return expr.name_tex(name)


def axis_label(label: str, prefix: str, unit: str | None, style: str = "slash") -> str:
    """`t / ms` (ISO 80000) or `t in ms` (DIN 461)."""
    units = unit_tex(prefix, unit)
    if not units:
        return label
    if not label:
        return units
    return f"{label} \\text{{ in }} {units}" if style == "in" else f"{label} \\;/\\; {units}"


def _parse(value: Any, path: str, allowed: set[str]) -> expr.Expr:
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


@dataclass
class Point:
    id: str
    x: expr.Expr
    y: expr.Expr
    label: str


@dataclass
class Line:
    """A helper line or dimension arrow: vertical (x), horizontal (y) or a segment."""

    id: str
    kind: str  # x | y | segment
    coords: tuple[expr.Expr, ...]  # (x,) | (y,) | (x1, y1, x2, y2)
    style: str
    label: str | None


@dataclass
class Tick:
    at: expr.Expr
    label: str | None  # TeX; None: derived from the position


@dataclass
class Model:
    """A canonical spec, parsed and checked, with its current param values."""

    var: str
    xmin: float
    xmax: float
    xunit: str | None
    xlabel: str
    xticks: list[Tick] | None
    params: list[Param]
    env: dict[str, float]
    curves: list[Curve]
    points: list[Point]
    lines: list[Line]
    ymin: float | None
    ymax: float | None
    yunit: str | None
    ylabel: str
    yticks: list[Tick] | None
    legend: bool | None
    axes: str | None  # overrides the theme
    title: str | None

    def sample(self, x: np.ndarray, curve: Curve) -> np.ndarray:
        y = curve.expr.evaluate({**self.env, self.var: x})
        y = np.array(np.broadcast_to(y, x.shape), dtype=float)
        if curve.domain:
            lo, hi = (e.value(self.env) for e in curve.domain)
            y[(x < lo) | (x > hi)] = np.nan
        return y

    def value(self, e: expr.Expr) -> float:
        return e.value(self.env)


def _ticks(raw: list[Any] | None, path: str, names: set[str]) -> list[Tick] | None:
    if raw is None:
        return None
    ticks = []
    for i, item in enumerate(raw):
        at, label = (item[0], item[1]) if isinstance(item, list) else (item, None)
        ticks.append(Tick(_parse(at, f"{path}[{i}]", names), label))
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
                _parse(p["value"], f"{path}.value", known),
                min=_parse(p["min"], f"{path}.min", known),
                max=_parse(p["max"], f"{path}.max", known),
                step=_parse(p["step"], f"{path}.step", known) if "step" in p else None,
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
            param = Param(name, _parse(p, path, known))
            value = param.value.value(env)
        if not math.isfinite(value):
            raise SpecError("evaluates to a non-finite number", path)
        params.append(param)
        env[name] = value
    return params, env


def _curve(fid: str, f: Any, names: set[str], var: str) -> Curve:
    path = f"f.{fid}"
    if isinstance(f, str):
        return Curve(fid, _parse(f, path, names | {var}), fid)
    domain = f.get("domain")
    return Curve(
        fid, _parse(f["expr"], path, names | {var}), f.get("label", fid), f.get("style", "solid"),
        f.get("color"), _parse(f["at"], f"{path}.at", names) if "at" in f else None,
        (_parse(domain[0], f"{path}.domain", names), _parse(domain[1], f"{path}.domain", names))
        if domain else None,
    )


def _line(lid: str, ln: dict[str, Any], names: set[str]) -> Line:
    path = f"lines.{lid}"
    if "from" in ln:
        coords = tuple(_parse(v, path, names) for v in (*ln["from"], *ln["to"]))
        kind = "segment"
    else:
        kind = "x" if "x" in ln else "y"
        coords = (_parse(ln[kind], path, names),)
    return Line(lid, kind, coords, ln.get("style", "helper"), ln.get("label"))


def build_model(spec: dict[str, Any]) -> Model:
    xs = spec["x"]
    var = xs["var"]
    if var in spec.get("params", {}):
        raise SpecError(f"`{var}` is both the x variable and a param", f"params.{var}")
    params, env = _params(spec)
    names = set(env)
    lo_e, hi_e = _parse(xs["min"], "x.min", names), _parse(xs["max"], "x.max", names)
    xmin, xmax = lo_e.value(env), hi_e.value(env)
    if not xmin < xmax:
        raise SpecError(f"min must be below max (got {xmin:g} … {xmax:g})", "x")

    points = []
    for pid, pt in spec.get("points", {}).items():
        px, py = pt if isinstance(pt, list) else (pt["x"], pt["y"])
        label = pt.get("label", default_label(pid)) if isinstance(pt, dict) else default_label(pid)
        points.append(Point(pid, _parse(px, f"points.{pid}", names),
                            _parse(py, f"points.{pid}", names), label))

    ys = spec.get("y", {})
    ymin = _parse(ys["min"], "y.min", names).value(env) if "min" in ys else None
    ymax = _parse(ys["max"], "y.max", names).value(env) if "max" in ys else None
    if ymin is not None and ymax is not None and not ymin < ymax:
        raise SpecError(f"min must be below max (got {ymin:g} … {ymax:g})", "y")

    return Model(
        var=var, xmin=xmin, xmax=xmax, xunit=xs.get("unit") or lo_e.unit or hi_e.unit,
        xlabel=xs.get("label") or default_label(var),
        xticks=_ticks(xs.get("ticks"), "x.ticks", names), params=params, env=env,
        curves=[_curve(fid, f, names, var) for fid, f in spec["f"].items()], points=points,
        lines=[_line(lid, ln, names) for lid, ln in spec.get("lines", {}).items()],
        ymin=ymin, ymax=ymax, yunit=ys.get("unit"), ylabel=ys.get("label", ""),
        yticks=_ticks(ys.get("ticks"), "y.ticks", names), legend=spec.get("legend"),
        axes=spec.get("axes"), title=spec.get("title"),
    )


@dataclass
class Layout:
    """What both renderers draw: ranges in SI units, display scales and labels."""

    model: Model
    theme: Theme
    x: np.ndarray
    ys: list[np.ndarray]
    ymin: float
    ymax: float
    xscale: float
    yscale: float
    xlabel: str
    ylabel: str

    @property
    def legend(self) -> bool:
        m = self.model
        if m.legend is not None:
            return m.legend
        return len(m.curves) > 1 and not any(c.at for c in m.curves)

    def ticks(self, axis: str) -> list[tuple[float, str]] | None:
        """(position in display units, TeX label) for explicit ticks."""
        ticks, scale = ((self.model.xticks, self.xscale) if axis == "x"
                        else (self.model.yticks, self.yscale))
        if ticks is None:
            return None
        out = []
        for t in ticks:
            at = self.model.value(t.at) / scale
            if t.label is not None:
                label = t.label
            elif not t.at.is_literal:  # a symbolic position is typeset: pi/2, tau, -sqrt(2)
                label = expr.to_tex(t.at, self.theme.decimal)
            else:
                label = format_number_tex(at, decimal=self.theme.decimal)
            out.append((at, label))
        return out


def _auto_range(ys: list[np.ndarray]) -> tuple[float, float]:
    """A y range for the curves. Poles (tan, 1/x) must not flatten the rest:
    a range spanning many orders beyond the bulk of the values uses percentiles."""
    finite = np.concatenate([y[np.isfinite(y)] for y in ys]) if ys else np.array([])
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


def build_layout(model: Model, theme: Theme) -> Layout:
    x = np.linspace(model.xmin, model.xmax, SAMPLES)
    ys = [model.sample(x, c) for c in model.curves]
    lo, hi = _auto_range(ys)
    pad = 0.05 * (hi - lo)
    ymin = model.ymin if model.ymin is not None else lo - pad
    ymax = model.ymax if model.ymax is not None else hi + pad
    if not ymin < ymax:
        raise SpecError(f"min must be below max (got {ymin:g} … {ymax:g})", "y")
    xscale, xprefix = choose_prefix(max(abs(model.xmin), abs(model.xmax)))
    yscale, yprefix = choose_prefix(max(abs(ymin), abs(ymax)))
    return Layout(model, theme, x, ys, ymin, ymax, xscale, yscale,
                  axis_label(model.xlabel, xprefix, model.xunit, theme.units),
                  axis_label(model.ylabel, yprefix, model.yunit, theme.units))


def curve_color(curve: Curve, index: int, theme: Theme) -> str:
    if curve.color == "accent":
        return theme.accent
    if curve.color == "helper":
        return theme.helper
    return theme.color(index if curve.color is None else int(curve.color))


def break_poles(y: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """NaN between neighbours that leave the view on opposite sides (a pole),
    so no line is drawn straight through it."""
    y = y.copy()
    above, below = y > hi, y < lo
    jump = (above[:-1] & below[1:]) | (below[:-1] & above[1:])
    y[1:][jump] = np.nan
    return y


class Plot(Component):
    kind = "plot"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Canonical form: `x` and sliders as mappings, so merge patches can
        target `x.max` or `params.tau.value`."""
        spec = dict(spec)
        if isinstance(spec["x"], list):
            var, lo, hi = spec["x"]
            spec["x"] = {"var": var, "min": lo, "max": hi}
        if "params" in spec:
            spec["params"] = {
                name: {"value": p[0], "min": p[1], "max": p[2]} if isinstance(p, list) else p
                for name, p in spec["params"].items()
            }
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
        curves = []
        for i, c in enumerate(model.curves):
            curve: dict[str, Any] = {"id": c.id, "expr": c.expr.src, "label": c.label,
                                     "color": curve_color(c, i, theme), "style": c.style}
            if c.at:
                curve["at"] = c.at.src
            if c.domain:
                curve["domain"] = [c.domain[0].src, c.domain[1].src]
            curves.append(curve)
            info[c.id] = Info(c.id, c.expr.src)
        points = []
        for pt in model.points:
            points.append({"id": pt.id, "x": pt.x.src, "y": pt.y.src, "label": pt.label})
            info[pt.id] = Info(pt.id, f"point ({pt.x.src}, {pt.y.src})")
        lines = []
        for ln in model.lines:
            lines.append({"id": ln.id, "kind": ln.kind, "coords": [c.src for c in ln.coords],
                          "style": ln.style, "label": ln.label})
            info[ln.id] = Info(ln.id, f"{ln.style} line" + (f" {ln.label}" if ln.label else ""))
        data = {
            "title": model.title,
            "x": {"var": model.var, "min": model.xmin, "max": model.xmax,
                  "scale": layout.xscale, "unit": model.xunit, "label": layout.xlabel,
                  "ticks": layout.ticks("x")},
            "y": {"min": layout.ymin, "max": layout.ymax, "scale": layout.yscale,
                  "unit": model.yunit, "label": layout.ylabel,
                  "auto": model.ymin is None or model.ymax is None, "ticks": layout.ticks("y")},
            "params": params, "f": curves, "points": points, "lines": lines,
            "legend": layout.legend, "axes": model.axes or theme.axes,
        }
        return Rendered(info=info, data=data)

    # -- static figure ---------------------------------------------------------------

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        layout = build_layout(build_model(spec), theme)
        model, sx, sy = layout.model, layout.xscale, layout.yscale
        view = (model.xmin / sx, model.xmax / sx, layout.ymin / sy, layout.ymax / sy)
        lines = [tex_color(f"napkinc{i}", curve_color(c, i, theme))
                 for i, c in enumerate(model.curves)]
        lines += [tex_color("napkinhelper", theme.helper), "\\begin{tikzpicture}",
                  "\\begin{axis}[" + ",\n  ".join(self._axis_options(layout, view)) + "]"]
        span = layout.ymax - layout.ymin
        for i, (curve, y) in enumerate(zip(model.curves, layout.ys)):
            y = break_poles(y, layout.ymin, layout.ymax)
            # Clip far outside the view so pgfplots never sees huge numbers.
            y = np.clip(y, layout.ymin - span, layout.ymax + span)
            coords = " ".join(
                f"({x / sx:.6g},{v / sy:.6g})" if math.isfinite(v) else f"({x / sx:.6g},nan)"
                for x, v in zip(layout.x, y))
            lines.append(f"\\addplot[napkin id={curve.id}, color=napkinc{i},"
                         f" {STYLES_TEX[curve.style]}, mark=none] coordinates {{{coords}}};")
            if layout.legend:
                lines.append(f"\\addlegendentry{{${curve.label}$}}")
            if curve.at:
                ax = model.value(curve.at)
                ay = float(model.sample(np.array([ax]), curve)[0])
                lines.append(f"\\node[anchor=south west, text=napkinc{i}, font=\\small] at "
                             f"(axis cs:{ax / sx:.6g},{ay / sy:.6g}) {{${curve.label}$}};")
        lines += [self._line_tex(ln, model, sx, sy, view) for ln in model.lines]
        for pt in model.points:
            px, py = model.value(pt.x) / sx, model.value(pt.y) / sy
            label = f" node[above left, font=\\small] {{${pt.label}$}}" if pt.label else ""
            lines.append(f"\\addplot[napkin id={pt.id}, only marks, mark=*, mark size=1.6pt,"
                         f" forget plot] coordinates {{({px:.6g},{py:.6g})}}{label};")
        lines += ["\\end{axis}", "\\end{tikzpicture}"]
        return "\n".join(lines)

    @staticmethod
    def _axis_options(layout: Layout, view: tuple[float, float, float, float]) -> list[str]:
        theme, model = layout.theme, layout.model
        x0, x1, y0, y1 = view
        options = [
            # Each curve is clipped to the axis; labels and annotations are not.
            "width=9cm", "height=5.6cm", "clip mode=individual", "unbounded coords=jump",
            "label style={font=\\small}",
            "tick label style={font=\\small}", "legend style={draw=none,font=\\small}",
            "legend pos=outer north east", "legend cell align=left",
            f"xmin={x0:.6g}", f"xmax={x1:.6g}", f"ymin={y0:.6g}", f"ymax={y1:.6g}",
            f"xlabel={{${layout.xlabel}$}}",
        ]
        if (model.axes or theme.axes) == "middle":
            options += ["axis lines=middle", "axis line style={-{Stealth[length=2mm]}}",
                        "xlabel style={at={(ticklabel* cs:1)},anchor=north west}",
                        "ylabel style={at={(ticklabel* cs:1)},anchor=south east}"]
        else:
            options += ["axis lines=box", "grid=major", "grid style={black!12}"]
        if theme.decimal == "comma":
            options.append("/pgf/number format/use comma, /pgf/number format/1000 sep={\\,}")
        for axis in ("x", "y"):
            ticks = layout.ticks(axis)
            if ticks is not None:
                options.append(f"{axis}tick={{{','.join(f'{t:.6g}' for t, _ in ticks)}}}")
                options.append(f"{axis}ticklabels={{{','.join(f'${lab}$' for _, lab in ticks)}}}")
        if layout.ylabel:
            options.append(f"ylabel={{${layout.ylabel}$}}")
        if model.title:
            options.append(f"title={{{model.title}}}")
        return options

    @staticmethod
    def _line_tex(ln: Line, model: Model, sx: float, sy: float,
                  view: tuple[float, float, float, float]) -> str:
        x0, x1, y0, y1 = view
        if ln.kind == "x":
            x = model.value(ln.coords[0]) / sx
            a, b = (x, y0), (x, y1)
        elif ln.kind == "y":
            y = model.value(ln.coords[0]) / sy
            a, b = (x0, y), (x1, y)
        else:
            v = [model.value(c) for c in ln.coords]
            a, b = (v[0] / sx, v[1] / sy), (v[2] / sx, v[3] / sy)
        label = ""
        if ln.label:
            where = "above" if abs(a[1] - b[1]) * (x1 - x0) < abs(a[0] - b[0]) * (y1 - y0) \
                else "right"
            label = f" node[midway, {where}, font=\\small] {{${ln.label}$}}"
        # pgfplots draws at \end{axis}; \pgfplotsextra makes the id group wrap that.
        return (f"\\pgfplotsextra{{\\napkinbegin{{{ln.id}}}\\draw[{LINES_TEX[ln.style]}] "
                f"(axis cs:{a[0]:.6g},{a[1]:.6g}) -- (axis cs:{b[0]:.6g},{b[1]:.6g}){label};"
                f"\\napkinend}}")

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
        y = float(model.sample(np.array([x]), curve)[0])
        return f"{model.var}={format_si(x, model.xunit)}: {element}={format_si(y, model.yunit)}"
