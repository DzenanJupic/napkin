"""bode, nyquist, pz: figures of a transfer function H(s) (pz also H(z)).

bode compiles to a two-panel log plot whose curves are SymPy-derived real
expressions in ω, so its sliders work in the browser like any plot. nyquist
and pz are static figures (pgfplots) with clickable loci, poles and zeros;
their params use their current values.
"""

from __future__ import annotations

import cmath
import math
from functools import lru_cache
from typing import Any

import numpy as np

from .. import tf
from ..blocks import SpecError
from ..theme import Theme, tex_color
from ..units import format_si
from .base import Component, Info, Rendered
from .plot import (
    Plot,
    auto_range,
    build_layout,
    build_model,
    canonical_params,
    default_label,
    evaluate,
    params_env,
    unit_label,
)

SAMPLES = 600


# -- shared --------------------------------------------------------------------------

def _sources(spec: dict[str, Any]) -> dict[str, str]:
    """`H: expr` or `H: {name: expr, …}` as name -> source."""
    h = spec["H"]
    return {str(k): str(v) for k, v in h.items()} if isinstance(h, dict) else {"H": str(h)}


def _path(spec: dict[str, Any], name: str) -> str:
    return f"H.{name}" if isinstance(spec["H"], dict) else "H"


@lru_cache(maxsize=256)
def _parse(src: str, params: tuple[str, ...], path: str) -> tf.TransferFunction:
    return tf.parse(src, list(params), path)


def _functions(spec: dict[str, Any], var: str | None = tf.LAPLACE
               ) -> dict[str, tf.TransferFunction]:
    """The transfer functions by name; `var` refuses the other domain."""
    params = tuple(spec.get("params", {}))
    out = {name: _parse(src, params, _path(spec, name)) for name, src in _sources(spec).items()}
    for name, t in out.items():
        if var and t.var != var:
            raise SpecError("needs H(s); a pole-zero map (pz) also takes H(z)", _path(spec, name))
    return out


def _range(spec: dict[str, Any], key: str, env: dict[str, float]) -> tuple[float, float]:
    """The frequency range (rad/s for `w`, Hz for `f`): given, or a decade
    beyond the corner frequencies of every H."""
    if key in spec:
        lo, hi = (evaluate(v, f"{key}[{i}]", env) for i, v in enumerate(spec[key]))
        if not 0 < lo < hi:
            raise SpecError(f"expected 0 < min < max (got {lo:g} … {hi:g})", key)
        return lo, hi
    los, his = zip(*(tf.corner_range(t, env) for t in _functions(spec).values()))
    lo, hi = min(los), max(his)
    if key == "f":
        lo = 10.0 ** math.floor(math.log10(lo / (2 * math.pi)))
        hi = 10.0 ** math.ceil(math.log10(hi / (2 * math.pi)))
    return lo, hi


def _grid_ticks(lo: float, hi: float, steps: tuple[float, ...]) -> list[float]:
    """Round ticks: multiples of the first step that gives ≤ 8 in view (doubling
    the last one if none does), extending past the range for slider moves."""
    step = steps[0]
    for step in steps:
        if (hi - lo) / step <= 8:
            break
    else:
        while (hi - lo) / step > 8:
            step *= 2
    return [k * step for k in range(math.floor(lo / step) - 8, math.ceil(hi / step) + 9)]


# -- bode ----------------------------------------------------------------------------

@lru_cache(maxsize=256)
def _response(src: str, params: tuple[str, ...], axis: str) -> tuple[str, str]:
    return tf.parse(src, list(params)).response(axis, hertz=axis == "f")


class Bode(Component):
    kind = "bode"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        spec = dict(spec)
        if "w" in spec and "f" in spec:
            raise SpecError("give the range as `w` (rad/s) or `f` (Hz), not both", "f")
        canonical_params(spec)
        try:
            self.compile(spec, Theme())
        except SpecError as e:  # the plot's paths, as written in this spec
            path = e.path or ""
            raise SpecError(e.message, path.replace("panels[0].", "", 1) or None) from None
        return spec

    def compile(self, spec: dict[str, Any], theme: Theme) -> dict[str, Any]:
        """The plot that draws this Bode diagram."""
        env = params_env(spec)
        funcs = _functions(spec)
        key = "f" if "f" in spec else "w"
        lo, hi = _range(spec, key, env)
        names = tuple(spec.get("params", {}))
        many = len(funcs) > 1
        mag, phase = {}, {}
        for i, (name, t) in enumerate(funcs.items()):
            m, p = _response(t.src, names, "f" if key == "f" else tf.OMEGA)
            h = default_label(name)
            mag[f"{name}_mag" if many else "mag"] = {"expr": m, "label": f"|{h}|", "color": i}
            phase[f"{name}_phase" if many else "phase"] = {"expr": p, "label": f"\\arg {h}",
                                                            "color": i}
        x: dict[str, Any] = {"var": "f", "min": lo, "max": hi, "log": True, "label": "f",
                             "unit": "Hz"} if key == "f" else \
            {"var": tf.OMEGA, "min": lo, "max": hi, "log": True,
             "label": unit_label("\\omega", "\\mathrm{s}^{-1}", theme.units)}
        panels: list[dict[str, Any]] = [{
            "y": {"label": unit_label("|H|", "\\mathrm{dB}", theme.units)},
            "f": mag, "lines": spec.get("lines", {})}]
        if spec.get("phase", True):
            panels.append({"y": {"label": unit_label("\\arg H", "{}^{\\circ}", theme.units)},
                           "f": phase})
        plot: dict[str, Any] = {"x": x, "params": spec.get("params", {}), "legend": many,
                                "panels": panels}
        if "title" in spec:
            plot["title"] = spec["title"]
        # dB in multiples of 10/20/40, degrees in multiples of 45/90/180.
        layout = build_layout(build_model(plot), theme)
        for panel, pl, steps in zip(panels, layout.panels, ((10, 20, 40), (45, 90, 180))):
            panel["y"]["ticks"] = _grid_ticks(pl.ymin, pl.ymax, steps)
        return plot

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        rendered = await Plot(self.env).render(self.compile(spec, theme), theme)
        funcs = _functions(spec)
        for name, t in funcs.items():
            for part, text in (("mag", "magnitude in dB"), ("phase", "phase in degrees")):
                cid = f"{name}_{part}" if len(funcs) > 1 else part
                if cid in rendered.info:
                    rendered.info[cid] = Info(cid, f"{text} of {name}(s) = {t.src}")
        return rendered

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Plot(self.env).tex(self.compile(spec, theme), theme)

    def set_param(self, spec: dict[str, Any], name: str, value: float) -> dict[str, Any]:
        moved = Plot(self.env).set_param(self.compile(spec, Theme()), name, value)
        return {**spec, "params": moved["params"]}

    def param_text(self, spec: dict[str, Any], name: str) -> str:
        return Plot(self.env).param_text(self.compile(spec, Theme()), name)

    def probe(self, spec: dict[str, Any], element: str, x: float) -> str:
        funcs = _functions(spec)
        name = element.rsplit("_", 1)[0] if len(funcs) > 1 else "H"
        if name not in funcs:
            raise ValueError(f"no curve `{element}`")
        hertz = "f" in spec
        h = complex(funcs[name].numeric(params_env(spec))(1j * x * (2 * math.pi if hertz else 1)))
        where = f"f={format_si(x, 'Hz')}" if hertz else f"ω={format_si(x)}/s"
        return (f"{where}: |{name}|={20 * math.log10(abs(h)):.3g}dB, "
                f"arg {name}={math.degrees(cmath.phase(h)):.3g}°")


# -- static figures in the complex plane ----------------------------------------------

def _view(values: list[np.ndarray], margin: float) -> tuple[float, float]:
    lo, hi = auto_range(values)
    pad = margin * (hi - lo)
    return lo - pad, hi + pad


def _square(x: tuple[float, float], y: tuple[float, float]
            ) -> tuple[tuple[float, float], tuple[float, float]]:
    """Widen the shorter side so both axes span the same length (equal scale)."""
    span = max(x[1] - x[0], y[1] - y[0])
    cx, cy = (x[0] + x[1]) / 2, (y[0] + y[1]) / 2
    return (cx - span / 2, cx + span / 2), (cy - span / 2, cy + span / 2)


def _plane(x: tuple[float, float], y: tuple[float, float], xlabel: str, ylabel: str,
           title: str | None) -> str:
    """An axis environment for the complex plane: equal scales, axes through 0."""
    options = ["width=7cm", "height=7cm", "axis lines=middle",
               "axis line style={-{Stealth[length=2mm]}}", "clip mode=individual",
               "unbounded coords=jump", "label style={font=\\small}",
               "tick label style={font=\\small}", "legend style={draw=none,font=\\small}",
               "legend pos=outer north east", "legend cell align=left",
               f"xmin={x[0]:.6g}", f"xmax={x[1]:.6g}", f"ymin={y[0]:.6g}", f"ymax={y[1]:.6g}",
               f"xlabel={{{xlabel}}}", f"ylabel={{{ylabel}}}",
               "xlabel style={at={(ticklabel* cs:1)},anchor=north west}",
               "ylabel style={at={(ticklabel* cs:1)},anchor=south east}"]
    if title:  # above the y axis' label
        options += [f"title={{{title}}}", "title style={yshift=1.1em}"]
    return "\\begin{axis}[" + ",\n  ".join(options) + "]"


async def _viewer_svg(component: Component, spec: dict[str, Any], theme: Theme) -> str:
    """The figure for the viewer, whose block header shows the title (exports keep it)."""
    return await component.static_svg({k: v for k, v in spec.items() if k != "title"}, theme)


def _coords(h: np.ndarray) -> str:
    return " ".join(f"({v.real:.6g},{v.imag:.6g})" if np.isfinite(v) else "(nan,nan)" for v in h)


class Nyquist(Component):
    kind = "nyquist"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        spec = dict(spec)
        canonical_params(spec)
        self._loci(spec)
        return spec

    def _loci(self, spec: dict[str, Any]) -> dict[str, np.ndarray]:
        """H(jω) per transfer function over the range, log-sampled."""
        env = params_env(spec)
        funcs = _functions(spec)
        w = np.geomspace(*_range(spec, "w", env), SAMPLES)
        with np.errstate(all="ignore"):
            return {name: np.broadcast_to(np.asarray(t.numeric(env)(1j * w), complex), w.shape)
                    for name, t in funcs.items()}

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        info = {"crit": Info("crit", "critical point −1")}
        for name, t in _functions(spec).items():
            info[name] = Info(name, f"locus of {name}(jω), {name}(s) = {t.src}")
        return Rendered(info=info, svg=await _viewer_svg(self, spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        loci = self._loci(spec)
        mirror = spec.get("negative", True)
        re = [h.real for h in loci.values()] + [np.array([-1.0, 0.0])]
        im = [h.imag for h in loci.values()] + [np.zeros(1)]
        im += [-h.imag for h in loci.values()] if mirror else []
        x, y = _square(_view(re, 0.12), _view(im, 0.12))
        center, span = complex((x[0] + x[1]) / 2, (y[0] + y[1]) / 2), x[1] - x[0]
        lines = [tex_color(f"napkinc{i}", theme.color(i)) for i in range(len(loci))]
        lines += ["\\begin{tikzpicture}",
                  _plane(x, y, "$\\mathrm{Re}$", "$\\mathrm{Im}$", spec.get("title"))]
        for i, (name, h) in enumerate(loci.items()):
            # Far outside the view: break the line (TeX dimensions overflow at ~6 m).
            h = np.where(np.abs(h - center) > 2 * span, np.nan, h)
            lines.append(f"\\addplot[napkin id={name}, color=napkinc{i}, line width=1pt, "
                         f"mark=none] coordinates {{{_coords(h)}}};")
            if (a := _midpoint(h)) is not None:  # the direction of increasing ω
                lines.append(f"\\pgfplotsextra{{\\napkinbegin{{{name}}}\\draw[napkinc{i}, "
                             f"-{{Stealth[length=2.6mm]}}, line width=1pt] "
                             f"(axis cs:{h[a].real:.6g},{h[a].imag:.6g}) -- "
                             f"(axis cs:{h[a + 1].real:.6g},{h[a + 1].imag:.6g});\\napkinend}}")
            if len(loci) > 1:
                lines.append(f"\\addlegendentry{{${default_label(name)}$}}")
            if mirror:
                lines.append(f"\\addplot[napkin id={name}, color=napkinc{i}, line width=0.6pt, "
                             f"dashed, mark=none, forget plot] coordinates "
                             f"{{{_coords(np.conj(h))}}};")
        lines += ["\\addplot[napkin id=crit, only marks, mark=+, mark size=3.5pt, line width=1pt,"
                  " forget plot] coordinates {(-1,0)} node[below left, font=\\small] {$-1$};",
                  "\\end{axis}", "\\end{tikzpicture}"]
        return "\n".join(lines)


def _midpoint(h: np.ndarray) -> int | None:
    """The sample halfway along the drawn locus (by arc length), if any."""
    steps = np.abs(np.diff(h))
    steps[~np.isfinite(steps)] = 0
    if not steps.sum():
        return None
    return int(np.searchsorted(np.cumsum(steps), steps.sum() / 2))


def _distinct(roots: np.ndarray) -> list[tuple[complex, int]]:
    """Roots with their multiplicity, dominant (largest real part) first. Roots
    that agree to 6 digits are one; an imaginary part below that is rounding."""
    groups: list[list[complex]] = []
    for r in map(complex, roots):
        group = next((g for g in groups if abs(r - g[0]) <= 1e-6 * max(1.0, abs(g[0]))), None)
        if group is None:
            groups.append([r])
        else:
            group.append(r)
    out = []
    for g in groups:
        r = sum(g) / len(g)
        if abs(r.imag) <= 1e-6 * max(1.0, abs(r)):
            r = complex(r.real, 0.0)
        out.append((r, len(g)))
    return sorted(out, key=lambda rn: (-round(rn[0].real, 9), -rn[0].imag))


def _root_text(r: complex, var: str) -> str:
    text = f"{r.real:.4g} {'+' if r.imag > 0 else '−'} {abs(r.imag):.4g}j" if r.imag \
        else f"{r.real:.4g}"
    if var == tf.DISCRETE:
        return f"{text} (|z| = {abs(r):.4g})"
    if r.imag:
        return f"{text} (ω0 = {abs(r):.4g}/s, D = {-r.real / abs(r):.3g})"
    return text


class Pz(Component):
    kind = "pz"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        spec = dict(spec)
        canonical_params(spec)
        if not self._marks(spec)[1]:
            raise SpecError("H has neither poles nor zeros", "H")
        return spec

    def _marks(self, spec: dict[str, Any]
               ) -> tuple[tf.TransferFunction, dict[str, tuple[complex, int]]]:
        """H and its poles p1… and zeros z1… with multiplicity."""
        t = _functions(spec, var=None)["H"]
        zeros, poles = t.roots(params_env(spec))
        marks = {f"p{i + 1}": rn for i, rn in enumerate(_distinct(poles))}
        marks |= {f"z{i + 1}": rn for i, rn in enumerate(_distinct(zeros))}
        return t, marks

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        t, marks = self._marks(spec)
        info = {}
        for mid, (r, n) in marks.items():
            what = "pole" if mid[0] == "p" else "zero"
            info[mid] = Info(mid, f"{what}{f' ({n}-fold)' if n > 1 else ''} at "
                                  f"{_root_text(r, t.var)}")
        return Rendered(info=info, svg=await _viewer_svg(self, spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        t, marks = self._marks(spec)
        roots = [r for r, _ in marks.values()]
        re = [np.array([r.real for r in roots] + [0.0])]
        im = [np.array([r.imag for r in roots] + [0.0])]
        discrete = t.var == tf.DISCRETE
        if discrete:  # keep the unit circle in view
            re.append(np.array([-1.0, 1.0]))
            im.append(np.array([-1.0, 1.0]))
        x, y = _square(_view(re, 0.25), _view(im, 0.25))
        labels = ("$\\mathrm{Re}\\,z$", "$\\mathrm{Im}\\,z$") if discrete \
            else ("$\\sigma$", "$j\\omega$")
        lines = [tex_color("napkinpole", theme.color(1)), tex_color("napkinzero", theme.color(0)),
                 tex_color("napkinhelper", theme.helper), "\\begin{tikzpicture}",
                 _plane(x, y, *labels, spec.get("title"))]
        if discrete:
            lines.append("\\draw[napkinhelper, dashed, line width=0.5pt] (axis cs:0,0) "
                         "circle[radius=1];")
        for mid, (r, n) in marks.items():
            style = ("mark=x, mark size=4pt, color=napkinpole" if mid[0] == "p"
                     else "mark=o, mark size=3.2pt, color=napkinzero")
            count = f" node[above right, font=\\small] {{${n}$}}" if n > 1 else ""
            lines.append(f"\\addplot[napkin id={mid}, only marks, {style}, line width=1.2pt, "
                         f"forget plot] coordinates {{({r.real:.6g},{r.imag:.6g})}}{count};")
        lines += ["\\end{axis}", "\\end{tikzpicture}"]
        return "\n".join(lines)
