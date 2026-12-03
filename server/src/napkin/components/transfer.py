"""bode, nyquist, pz, rlocus: figures of a transfer function H(s) (pz and
rlocus also H(z)).

bode compiles to a two-panel log plot whose curves are SymPy-derived real
expressions in ω, so its sliders work in the browser like any plot. nyquist,
pz and rlocus are static figures (pgfplots) with clickable loci, poles and
zeros; their params use their current values.
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np

from .. import expr, tf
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
        lines = [tex_color(f"napkinc{i}", theme.color(i)) for i in range(len(loci))]
        lines += ["\\begin{tikzpicture}",
                  _plane(x, y, "$\\mathrm{Re}$", "$\\mathrm{Im}$", spec.get("title"))]
        for i, (name, locus) in enumerate(loci.items()):
            # Cut at the view: clipped plots still widen TikZ's bounding box, and TeX
            # dimensions overflow at ~6 m.
            h = _clip(locus, (x, y))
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
                             f"{{{_coords(_clip(np.conj(locus), (x, y)))}}};")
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


def _named_roots(poles: list[tuple[complex, int]], zeros: list[tuple[complex, int]]
                 ) -> dict[str, tuple[complex, int]]:
    """Poles p1… and zeros z1…, with multiplicity."""
    return ({f"p{i + 1}": rn for i, rn in enumerate(poles)}
            | {f"z{i + 1}": rn for i, rn in enumerate(zeros)})


def _root_marks(marks: dict[str, tuple[complex, int]]) -> list[str]:
    """Poles as crosses, zeros as hollow circles, a multiplicity written beside."""
    lines = []
    for mid, (r, n) in marks.items():
        style = ("mark=x, mark size=4pt, color=napkinpole" if mid[0] == "p"
                 else "mark=o, mark size=3.2pt, color=napkinzero, fill=white")
        count = f" node[above right, font=\\small] {{${n}$}}" if n > 1 else ""
        lines.append(f"\\addplot[napkin id={mid}, only marks, {style}, line width=1.2pt, "
                     f"forget plot] coordinates {{({r.real:.6g},{r.imag:.6g})}}{count};")
    return lines


def _roots_text(roots: np.ndarray, var: str) -> str:
    """Roots for a summary, a conjugate pair once as `a ± bj`."""
    out = []
    for r, n in _distinct(roots):
        if r.imag < 0:
            continue
        text = _root_text(r, var)
        if r.imag:
            text = text.replace(" + ", " ± ", 1)
        out.append(f"{text} ({n}-fold)" if n > 1 else text)
    return ", ".join(out)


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
        return t, _named_roots(_distinct(poles), _distinct(zeros))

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
        lines += _root_marks(marks)
        lines += ["\\end{axis}", "\\end{tikzpicture}"]
        return "\n".join(lines)


# -- rlocus --------------------------------------------------------------------------

@dataclass
class Locus:
    """The root locus of 1 + K·H = 0 for K ≥ 0, with its landmarks."""

    var: str
    poles: list[tuple[complex, int]]
    zeros: list[tuple[complex, int]]
    branches: np.ndarray  # one row per branch, sampled over increasing K
    gains: np.ndarray
    centroid: float | None  # of the asymptotes, if any (n - m >= 2)
    angles: list[float]  # asymptote directions in degrees
    breakaways: list[tuple[complex, float]]  # (point, K)
    crossings: list[tuple[complex, float]]  # onto the stability boundary: (point, K)
    marked: list[tuple[float, np.ndarray]]  # given K values and their closed-loop poles
    view: tuple[tuple[float, float], tuple[float, float]]

    def stable(self, roots: np.ndarray) -> bool:
        return bool(np.all(np.abs(roots) < 1 if self.var == tf.DISCRETE else roots.real < 0))


def _closed_loop(num: np.ndarray, den: np.ndarray, k: float, n: int) -> np.ndarray:
    """The n roots of den + k·num (NaN for any that went to infinity)."""
    roots = np.roots(np.polyadd(den, k * num))
    return np.concatenate([roots, np.full(n - len(roots), np.nan + 0j)])


def _gain(num: np.ndarray, den: np.ndarray, s: complex) -> complex:
    return -np.polyval(den, s) / np.polyval(num, s)


def _real_gain(num: np.ndarray, den: np.ndarray, s: complex) -> float | None:
    """K > 0 that puts a closed-loop pole at s, if one does."""
    with np.errstate(all="ignore"):
        k = _gain(num, den, s)
    if not np.isfinite(k) or abs(k.imag) > 1e-6 * max(1.0, abs(k)) or k.real <= 1e-12:
        return None
    return float(k.real)


def _breakaways(num: np.ndarray, den: np.ndarray) -> list[tuple[complex, float]]:
    """Where branches meet or split: dK/ds = 0, i.e. D'N - DN' = 0, with real K > 0."""
    poly = np.polysub(np.polymul(np.polyder(den), num), np.polymul(den, np.polyder(num)))
    out = []
    for s in np.roots(np.trim_zeros(poly, "f")) if np.any(poly) else []:
        s = complex(s.real, 0.0) if abs(s.imag) < 1e-9 * max(1.0, abs(s)) else complex(s)
        if s.imag >= 0 and (k := _real_gain(num, den, s)) is not None:
            out.append((s, k))
    return sorted(out, key=lambda sk: sk[1])


def _crossings(num: np.ndarray, den: np.ndarray, var: str) -> list[tuple[complex, float]]:
    """Where a branch crosses the stability boundary (jω axis or unit circle), upper half."""
    points: list[complex] = []
    if var == tf.LAPLACE:  # Im(D(jω)·conj N(jω)) = 0 is a real polynomial in ω
        def on_axis(c: np.ndarray) -> np.ndarray:
            return c * (1j ** np.arange(len(c) - 1, -1, -1))
        d, n = on_axis(den.astype(complex)), on_axis(num.astype(complex))
        poly = np.polysub(np.polymul(d.imag, n.real), np.polymul(d.real, n.imag))
        roots = np.roots(np.trim_zeros(poly, "f")) if np.any(poly) else []
        points = [1j * abs(w.real) for w in roots if abs(w.imag) < 1e-9 * max(1.0, abs(w))]
        points.append(0j)
    else:  # sample the unit circle and refine the sign changes
        from scipy.optimize import brentq

        def f(theta: float) -> float:
            z = cmath.exp(1j * theta)
            return float((np.polyval(den, z) * np.conj(np.polyval(num, z))).imag)

        grid = np.linspace(0, math.pi, 2001)
        values = [f(t) for t in grid]
        points = [cmath.exp(1j * brentq(f, a, b)) for a, b, fa, fb
                  in zip(grid, grid[1:], values, values[1:], strict=False) if fa * fb < 0]
        points += [1 + 0j, -1 + 0j]
    out: dict[tuple[float, float], tuple[complex, float]] = {}
    for s in points:
        if (k := _real_gain(num, den, s)) is not None:
            out[(round(s.real, 9), round(s.imag, 9))] = (complex(s), k)
    return sorted(out.values(), key=lambda sk: sk[1])


def _track(num: np.ndarray, den: np.ndarray, n: int, k_ref: float,
           box: tuple[tuple[float, float], tuple[float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """Branches over K from 0 to far beyond k_ref: roots matched step to step, with
    steps halved where a root inside the view moves more than 1/150 of it."""
    from scipy.optimize import linear_sum_assignment

    (x0, x1), (y0, y1) = box
    span = x1 - x0
    center = complex((x0 + x1) / 2, (y0 + y1) / 2)

    def visible(r: np.ndarray) -> np.ndarray:  # far roots only need to be far
        return np.where(np.abs(r - center) > 2 * span, np.nan, r)

    gains = [0.0, *np.geomspace(k_ref * 1e-6, k_ref * 1e8, 300)]
    rows = [_closed_loop(num, den, k, n) for k in gains]
    i = 1
    while i < len(gains):
        a, b = visible(rows[i - 1]), visible(rows[i])
        step = np.nanmax(np.abs(np.sort_complex(a) - np.sort_complex(b)), initial=0.0)
        if step > span / 150 and gains[i] - gains[i - 1] > 1e-12 * k_ref:
            k = math.sqrt(gains[i - 1] * gains[i]) if gains[i - 1] else gains[i] / 2
            gains.insert(i, k)
            rows.insert(i, _closed_loop(num, den, k, n))
            continue
        i += 1
    out = np.empty((n, len(gains)), complex)
    out[:, 0] = rows[0]
    for i in range(1, len(gains)):
        cost = np.abs(out[:, i - 1][:, None] - rows[i][None, :])
        cost[~np.isfinite(cost)] = 1e12
        _, cols = linear_sum_assignment(cost)
        out[:, i] = rows[i][cols]
    return out, np.array(gains)


class Rlocus(Component):
    kind = "rlocus"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        spec = dict(spec)
        canonical_params(spec)
        try:
            names = expr.parse(str(spec["H"])).names
        except expr.ExprError:
            names = set()  # _locus reports it with its column
        if "K" in names:
            raise SpecError("H is the open loop without the gain: the locus sweeps K from 0 to "
                            "∞, so drop K from H", "H")
        self._locus(spec)
        return spec

    @staticmethod
    def _gains(spec: dict[str, Any]) -> list[float]:
        raw = spec.get("K", [])
        raw = raw if isinstance(raw, list) else [raw]
        env = params_env(spec)
        gains = [evaluate(v, f"K[{i}]" if isinstance(spec["K"], list) else "K", env)
                 for i, v in enumerate(raw)]
        for i, k in enumerate(gains):
            if k <= 0:
                raise SpecError(f"a gain must be positive (got {k:g})",
                                f"K[{i}]" if isinstance(spec["K"], list) else "K")
        return gains

    def _locus(self, spec: dict[str, Any]) -> Locus:
        t = _functions(spec, var=None)["H"]
        env = params_env(spec)
        num, den = t.rational(env)
        num, den = np.trim_zeros(num, "f"), np.trim_zeros(den, "f")
        n, m = len(den) - 1, len(num) - 1
        if m > n:
            raise SpecError(f"H has more zeros ({m}) than poles ({n})", "H")
        zeros, poles = t.roots(env)
        breakaways = _breakaways(num, den)
        crossings = _crossings(num, den, t.var)
        marked = [(k, _closed_loop(num, den, k, n)) for k in self._gains(spec)]
        excess = n - m
        centroid, angles = None, []
        if excess >= 2:
            centroid = float((poles.sum() - zeros.sum()).real / excess)
            first = 180.0 if num[0] / den[0] > 0 else 0.0
            angles = [(first + 360.0 * k) / excess % 360 for k in range(excess)]
        points = [*poles, *zeros, *(s for s, _ in breakaways), *(s for s, _ in crossings), 0j]
        points += [s for s, _ in breakaways for s in (s, s.conjugate())]
        points += [s.conjugate() for s, _ in crossings]
        points += [r for _, roots in marked for r in roots if np.isfinite(r)]
        if centroid is not None:
            points.append(complex(centroid))
        if t.var == tf.DISCRETE:
            points += [1, -1, 1j, -1j]
        view = _square(_view([np.array([p.real for p in points])], 0.3),
                       _view([np.array([p.imag for p in points])], 0.3))
        scale = max((abs(p) for p in points if abs(p) > 1e-9), default=1.0)
        k_ref = abs(_gain(num, den, 1j * scale)) or 1.0
        branches, gains = _track(num, den, n, k_ref, view)
        return Locus(t.var, _distinct(poles), _distinct(zeros), branches, gains, centroid,
                     angles, breakaways, crossings, marked, view)

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        locus = self._locus(spec)
        info: dict[str, Info] = {}
        for i, (r, n) in enumerate(locus.poles):
            info[f"p{i + 1}"] = Info(f"p{i + 1}", f"open-loop pole{f' ({n}-fold)' if n > 1 else ''}"
                                     f" at {_root_text(r, locus.var)}: K = 0")
        for i, (r, n) in enumerate(locus.zeros):
            info[f"z{i + 1}"] = Info(f"z{i + 1}", f"open-loop zero{f' ({n}-fold)' if n > 1 else ''}"
                                     f" at {_root_text(r, locus.var)}: K → ∞")
        for i, row in enumerate(locus.branches):
            info[f"b{i + 1}"] = Info(f"b{i + 1}", _branch_text(row, locus))
        if locus.centroid is not None:
            info["asym"] = Info("asym", f"asymptotes from σ = {locus.centroid:.4g} at "
                                        + ", ".join(f"{a:.4g}°" for a in locus.angles))
        for i, (s, k) in enumerate(locus.breakaways):
            info[f"bp{i + 1}"] = Info(f"bp{i + 1}", f"breakaway at {_root_text(s, locus.var)}, "
                                                    f"K = {k:.4g}")
        boundary = "unit circle" if locus.var == tf.DISCRETE else "jω axis"
        for i, (s, k) in enumerate(locus.crossings):
            where = _root_text(s, locus.var) if not s.imag else \
                f"±{abs(s.imag):.4g}j" if locus.var == tf.LAPLACE else \
                f"{s.real:.4g} ± {abs(s.imag):.4g}j"
            info[f"c{i + 1}"] = Info(f"c{i + 1}", f"crosses the {boundary} at {where} for "
                                                  f"K = {k:.4g}")
        for i, (k, roots) in enumerate(locus.marked):
            poles = _roots_text(roots[np.isfinite(roots)], locus.var)
            verdict = "stable" if locus.stable(roots) else "unstable"
            info[f"K{i + 1}"] = Info(f"K{i + 1}", f"K = {k:.4g}: closed-loop poles {poles} "
                                                  f"({verdict})")
        return Rendered(info=info, svg=await _viewer_svg(self, spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        locus = self._locus(spec)
        x, y = locus.view
        discrete = locus.var == tf.DISCRETE
        labels = ("$\\mathrm{Re}\\,z$", "$\\mathrm{Im}\\,z$") if discrete \
            else ("$\\sigma$", "$j\\omega$")
        lines = [tex_color("napkinlocus", theme.color(0)), tex_color("napkinpole", theme.color(1)),
                 tex_color("napkinzero", theme.color(0)), tex_color("napkinhelper", theme.helper),
                 tex_color("napkinaccent", theme.accent), "\\begin{tikzpicture}",
                 _plane(x, y, *labels, spec.get("title"))]
        if discrete:
            lines.append("\\draw[napkinhelper, dashed, line width=0.5pt] (axis cs:0,0) "
                         "circle[radius=1];")
        if locus.centroid is not None:
            c = complex(locus.centroid)
            rays = [np.array([c, _ray_end(c, a, locus.view), np.nan]) for a in locus.angles]
            lines.append(f"\\addplot[napkin id=asym, napkinhelper, dashed, line width=0.5pt, "
                         f"mark=none, forget plot] coordinates "
                         f"{{{_coords(np.concatenate(rays))}}};")
        for i, row in enumerate(locus.branches):
            h = _clip(row, locus.view)  # clipped plots still widen TikZ's bounding box
            lines.append(f"\\addplot[napkin id=b{i + 1}, color=napkinlocus, line width=1pt, "
                         f"mark=none, forget plot] coordinates {{{_coords(h)}}};")
            if (a := _midpoint(h)) is not None and np.isfinite(h[a + 1]):  # increasing K
                lines.append(f"\\pgfplotsextra{{\\napkinbegin{{b{i + 1}}}\\draw[napkinlocus, "
                             f"-{{Stealth[length=2.4mm]}}, line width=1pt] "
                             f"(axis cs:{h[a].real:.6g},{h[a].imag:.6g}) -- "
                             f"(axis cs:{h[a + 1].real:.6g},{h[a + 1].imag:.6g});\\napkinend}}")
        marks = [(f"bp{i + 1}", [s, s.conjugate()], "mark=*, mark size=1.8pt, color=napkinhelper")
                 for i, (s, _) in enumerate(locus.breakaways)]
        marks += [(f"c{i + 1}", [s, s.conjugate()], "mark=diamond*, mark size=2.6pt, "
                   "color=napkinaccent") for i, (s, _) in enumerate(locus.crossings)]
        marks += [(f"K{i + 1}", list(roots[np.isfinite(roots)]), "mark=square*, mark size=2pt, "
                   "color=napkinaccent") for i, (_, roots) in enumerate(locus.marked)]
        for mid, points, style in marks:
            coords = " ".join(f"({p.real:.6g},{p.imag:.6g})" for p in points)
            lines.append(f"\\addplot[napkin id={mid}, only marks, {style}, forget plot] "
                         f"coordinates {{{coords}}};")
        lines += _root_marks(_named_roots(locus.poles, locus.zeros))
        lines += ["\\end{axis}", "\\end{tikzpicture}"]
        return "\n".join(lines)


def _clip(h: np.ndarray, view: tuple[tuple[float, float], tuple[float, float]]) -> np.ndarray:
    """The polyline cut at the view's edges: crossings become end points, the
    parts outside become NaN breaks."""
    (x0, x1), (y0, y1) = view

    def inside(p: complex) -> bool:
        return bool(np.isfinite(p)) and x0 <= p.real <= x1 and y0 <= p.imag <= y1

    def edge(a: complex, b: complex) -> complex:  # from a (inside) towards b (outside)
        t = 1.0
        for lo, hi, pa, pb in ((x0, x1, a.real, b.real), (y0, y1, a.imag, b.imag)):
            if pb < lo:
                t = min(t, (lo - pa) / (pb - pa))
            elif pb > hi:
                t = min(t, (hi - pa) / (pb - pa))
        return a + t * (b - a)

    out: list[complex] = []
    for k, p in enumerate(h):
        if inside(p):
            before = h[k - 1] if k else np.nan
            if np.isfinite(before) and not inside(before) and (e := edge(p, before)) != p:
                out.append(e)
            out.append(p)
        else:
            if k and inside(h[k - 1]) and np.isfinite(p):
                out.append(edge(h[k - 1], p))
            if not out or np.isfinite(out[-1]):
                out.append(complex(np.nan, np.nan))
    return np.array(out, complex)


def _ray_end(c: complex, angle: float, view: tuple[tuple[float, float], tuple[float, float]]
             ) -> complex:
    """Where the ray from c at `angle` degrees leaves the view (c lies inside it)."""
    d = cmath.exp(1j * math.radians(angle))
    (x0, x1), (y0, y1) = view
    ts = [(bound - c.real) / d.real for bound in (x0, x1) if abs(d.real) > 1e-12]
    ts += [(bound - c.imag) / d.imag for bound in (y0, y1) if abs(d.imag) > 1e-12]
    return c + min(t for t in ts if t > 0) * d


def _branch_text(row: np.ndarray, locus: Locus) -> str:
    start = row[0]
    finite = row[np.isfinite(row)]
    end = finite[-1]
    (x0, x1), _ = locus.view
    if abs(end - start) > 0 and abs(end) > 20 * (x1 - x0):
        angle = math.degrees(cmath.phase(end - (locus.centroid or 0)))
        to = f"∞ (direction {angle % 360:.0f}°)"
    else:
        to = _root_text(complex(end), locus.var)
    return f"from the pole at {_root_text(complex(start), locus.var)} to {to}"
