"""plot: functions of one variable with slider params.

The server computes the layout (ranges, SI axis scaling, labels) once; the
browser draws the curves with JSXGraph and re-evaluates them as sliders move.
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
from ..units import choose_prefix, format_si, unit_tex
from .base import Component, Info, Rendered

SAMPLES = 400

GREEK = {
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa",
    "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi",
    "omega", "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Phi", "Psi", "Omega",
}


def default_label(name: str) -> str:
    """TeX for a bare name: `tau` -> `\\tau`, `omega0` -> `\\omega_{0}`."""
    head = name.rstrip("0123456789")
    tail = name[len(head):]
    if head in GREEK:
        head = "\\" + head
    return f"{head}_{{{tail}}}" if tail and head else head or name


def axis_label(label: str, prefix: str, unit: str | None) -> str:
    units = unit_tex(prefix, unit)
    if not units:
        return label
    return f"{label} \\;/\\; {units}" if label else units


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


@dataclass
class Point:
    id: str
    x: expr.Expr
    y: expr.Expr
    label: str


@dataclass
class Model:
    """A canonical spec, parsed and checked, with its current param values."""

    var: str
    xmin: float
    xmax: float
    xunit: str | None
    xlabel: str
    params: list[Param]
    env: dict[str, float]
    curves: list[Curve]
    points: list[Point]
    ymin: float | None
    ymax: float | None
    yunit: str | None
    ylabel: str
    title: str | None

    def sample(self, x: np.ndarray, curve: Curve) -> np.ndarray:
        y = curve.expr.evaluate({**self.env, self.var: x})
        return np.asarray(np.broadcast_to(y, x.shape), dtype=float)


def build_model(spec: dict[str, Any]) -> Model:
    xs = spec["x"]
    var = xs["var"]
    if var in spec.get("params", {}):
        raise SpecError(f"`{var}` is both the x variable and a param", f"params.{var}")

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
                                f"[{format_si(lo, param.unit)}, {format_si(hi, param.unit)}]", path)
        else:
            param = Param(name, _parse(p, path, known))
            value = param.value.value(env)
        if not math.isfinite(value):
            raise SpecError("evaluates to a non-finite number", path)
        params.append(param)
        env[name] = value

    names = set(env)
    lo_e, hi_e = _parse(xs["min"], "x.min", names), _parse(xs["max"], "x.max", names)
    xmin, xmax = lo_e.value(env), hi_e.value(env)
    if not xmin < xmax:
        raise SpecError(f"min must be below max (got {xmin:g} … {xmax:g})", "x")

    curves = []
    for fid, f in spec["f"].items():
        source, label = (f, None) if isinstance(f, str) else (f["expr"], f.get("label"))
        curves.append(Curve(fid, _parse(source, f"f.{fid}", names | {var}), label or fid))

    points = []
    for pid, pt in spec.get("points", {}).items():
        px, py, label = (*pt, None) if isinstance(pt, list) else (pt["x"], pt["y"], pt.get("label"))
        points.append(Point(pid, _parse(px, f"points.{pid}", names),
                            _parse(py, f"points.{pid}", names), label or default_label(pid)))

    ys = spec.get("y", {})
    ymin = _parse(ys["min"], "y.min", names).value(env) if "min" in ys else None
    ymax = _parse(ys["max"], "y.max", names).value(env) if "max" in ys else None
    if ymin is not None and ymax is not None and not ymin < ymax:
        raise SpecError(f"min must be below max (got {ymin:g} … {ymax:g})", "y")

    return Model(
        var=var, xmin=xmin, xmax=xmax, xunit=xs.get("unit") or lo_e.unit or hi_e.unit,
        xlabel=xs.get("label") or default_label(var), params=params, env=env, curves=curves,
        points=points, ymin=ymin, ymax=ymax, yunit=ys.get("unit"), ylabel=ys.get("label", ""),
        title=spec.get("title"),
    )


@dataclass
class Layout:
    """What both renderers draw: ranges in SI units, display scales and labels."""

    model: Model
    x: np.ndarray
    ys: list[np.ndarray]
    ymin: float
    ymax: float
    xscale: float
    yscale: float
    xlabel: str
    ylabel: str


def build_layout(model: Model) -> Layout:
    x = np.linspace(model.xmin, model.xmax, SAMPLES)
    ys = [model.sample(x, c) for c in model.curves]
    finite = np.concatenate([y[np.isfinite(y)] for y in ys]) if ys else np.array([])
    lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (-1.0, 1.0)
    if hi - lo < 1e-12 * max(1.0, abs(hi)):
        lo, hi = lo - 1, hi + 1
    pad = 0.05 * (hi - lo)
    ymin = model.ymin if model.ymin is not None else lo - pad
    ymax = model.ymax if model.ymax is not None else hi + pad
    if not ymin < ymax:
        raise SpecError(f"min must be below max (got {ymin:g} … {ymax:g})", "y")
    xscale, xprefix = choose_prefix(max(abs(model.xmin), abs(model.xmax)))
    yscale, yprefix = choose_prefix(max(abs(ymin), abs(ymax)))
    return Layout(model, x, ys, ymin, ymax, xscale, yscale,
                  axis_label(model.xlabel, xprefix, model.xunit),
                  axis_label(model.ylabel, yprefix, model.yunit))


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
        layout = build_layout(build_model(spec))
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
            curves.append({"id": c.id, "expr": c.expr.src, "label": c.label,
                           "color": theme.color(i)})
            info[c.id] = Info(c.id, c.expr.src)
        points = []
        for pt in model.points:
            points.append({"id": pt.id, "x": pt.x.src, "y": pt.y.src, "label": pt.label})
            info[pt.id] = Info(pt.id, f"point ({pt.x.src}, {pt.y.src})")
        data = {
            "title": model.title,
            "x": {"var": model.var, "min": model.xmin, "max": model.xmax,
                  "scale": layout.xscale, "unit": model.xunit, "label": layout.xlabel},
            "y": {"min": layout.ymin, "max": layout.ymax, "scale": layout.yscale,
                  "unit": model.yunit, "label": layout.ylabel,
                  "auto": model.ymin is None or model.ymax is None},
            "params": params, "f": curves, "points": points,
        }
        return Rendered(info=info, data=data)

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        layout = build_layout(build_model(spec))
        model, sx, sy = layout.model, layout.xscale, layout.yscale
        span = layout.ymax - layout.ymin
        options = [
            "width=9cm", "height=5.6cm", "axis lines=left", "grid=major",
            "grid style={black!12}", "unbounded coords=jump", "label style={font=\\small}",
            "tick label style={font=\\small}", "legend style={draw=none,font=\\small}",
            "legend pos=outer north east", "legend cell align=left",
            f"xmin={model.xmin / sx:.6g}", f"xmax={model.xmax / sx:.6g}",
            f"ymin={layout.ymin / sy:.6g}", f"ymax={layout.ymax / sy:.6g}",
            f"xlabel={{${layout.xlabel}$}}",
        ]
        if layout.ylabel:
            options.append(f"ylabel={{${layout.ylabel}$}}")
        if model.title:
            options.append(f"title={{{model.title}}}")
        lines = [tex_color(f"napkinc{i}", theme.color(i)) for i in range(len(model.curves))]
        lines += ["\\begin{tikzpicture}", "\\begin{axis}[" + ",\n  ".join(options) + "]"]
        for i, (curve, y) in enumerate(zip(model.curves, layout.ys)):
            # Clip far outside the view so pgfplots never sees huge numbers.
            y = np.clip(y, layout.ymin - span, layout.ymax + span)
            coords = " ".join(
                f"({x / sx:.6g},{v / sy:.6g})" if math.isfinite(v) else f"({x / sx:.6g},nan)"
                for x, v in zip(layout.x, y))
            lines.append(f"\\addplot[napkin id={curve.id}, color=napkinc{i}, line width=1pt,"
                         f" mark=none] coordinates {{{coords}}};")
            if len(model.curves) > 1:
                lines.append(f"\\addlegendentry{{${curve.label}$}}")
        for pt in model.points:
            px, py = pt.x.value(model.env) / sx, pt.y.value(model.env) / sy
            lines.append(f"\\addplot[napkin id={pt.id}, only marks, mark=*, mark size=1.6pt,"
                         f" forget plot] coordinates {{({px:.6g},{py:.6g})}}"
                         f" node[above left, font=\\small] {{${pt.label}$}};")
        lines += ["\\end{axis}", "\\end{tikzpicture}"]
        return "\n".join(lines)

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
