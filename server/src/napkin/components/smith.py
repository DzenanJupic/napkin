"""smith: the Smith chart of impedances and the steps that match them.

Every point and step is computed in the reflection plane: an impedance Z
normalized to the chart's z0 sits at Γ = (z − 1)/(z + 1). A length of
lossless line rotates Γ relative to the line's own impedance by e^(−j4πl/λ)
(a Möbius map, so a line of another impedance draws its own circle), a
series element adds to z along t ∈ [0, 1], a shunt element or stub adds to
y. pgfplots' smithchart library draws the grid and its labels; the paths
are sampled here and placed with `is smithchart cs` (Γ coordinates).
"""

from __future__ import annotations

import cmath
import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import placement
from ..blocks import SpecError
from ..theme import Theme, tex_color
from ..units import format_number_tex, format_si
from .base import Component, Info, Rendered
from .plot import evaluate

GRID = (0.2, 0.5, 1, 2, 5)  # pgfplots' default ticks; the admittance grid mirrors them
SAMPLES = 64  # per step and per circle
MATCHED = 5e-3  # |Γ| below this is a match
LABEL_IN = 0.12  # a point this close to the centre has its label above right
WIDTH = 7.5  # cm
RADIUS = (WIDTH - 1.581) / 2  # cm: the unit circle; pgfplots keeps 45 pt of the width for labels
AXIS_SHARES = (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8)  # where along a step its label may go
AXIS_CLEAR = 0.1  # how far from the real axis (in Γ) a step label should stay
STEP_KINDS = ("line", "series", "shunt", "stub")
UNITS = {"L": "H", "C": "F", "R": "Ω"}


def _impedance(raw: Any, path: str) -> complex:
    """`100 + 50j`, `25 - j40`, `-j30`, `50`, `inf` (Ω)."""
    if isinstance(raw, bool):
        raise SpecError("an impedance is a number or `100 + 50j`", path)
    if isinstance(raw, int | float):
        return complex(raw)
    text = re.sub(r"\s|Ω|Ohm", "", str(raw)).replace("−", "-")
    if text in ("inf", "∞", "open"):
        return complex(math.inf)
    text = text.replace("i", "j")
    # j in front (`j50`, `-j`) to Python's form (`50j`, `-1j`)
    text = re.sub(r"(^|[+-])j([\d.]+(?:e[+-]?\d+)?)?(?![\d.j])",
                  lambda m: f"{m[1]}{m[2] or '1'}j", text)
    try:
        return complex(text)
    except ValueError:
        raise SpecError(f"`{raw}` is not an impedance: write `100 + 50j` or `25 - j40` (Ω)",
                        path) from None


def _real(raw: Any, path: str) -> float:
    value = evaluate(raw, path, {})
    if not value > 0:
        raise SpecError("must be positive", path)
    return value


def gamma(z: complex) -> complex:
    return 1 + 0j if cmath.isinf(z) else (z - 1) / (z + 1)


def impedance(g: complex) -> complex:
    return complex(math.inf) if abs(g - 1) < 1e-12 else (1 + g) / (1 - g)


def _c(z: complex) -> str:
    """`2 + j1.5`, `−j0.8`, `1`, `∞`, at three digits."""
    if cmath.isinf(z) or not cmath.isfinite(z):
        return "∞"
    size = abs(z)
    re_, im = (v if abs(v) > 5e-4 * size else 0.0 for v in (z.real, z.imag))
    if not im:
        return f"{re_:.3g}"
    j = f"j{abs(im):.3g}"
    if not re_:
        return f"−{j}" if im < 0 else j
    return f"{re_:.3g} {'−' if im < 0 else '+'} {j}".replace("-", "−")


def _polar(g: complex) -> str:
    if abs(g) < 5e-4:
        return "0"
    return f"{abs(g):.3g}∠{math.degrees(cmath.phase(g)):.1f}°".replace("-", "−")


def _vswr(g: complex) -> str:
    m = abs(g)
    return "∞" if m > 1 - 1e-9 else f"{(1 + m) / (1 - m):.3g}"


def _label(name: str) -> str:
    """`ZL` -> `Z_\\mathrm{L}`, `z1` -> `z_{1}`, `d` -> `d`."""
    base, sub = name[0], name[1:].lstrip("_")
    if not sub:
        return base
    return f"{base}_{{\\mathrm{{{sub}}}}}" if sub.isalpha() else f"{base}_{{{sub}}}"


def _circle(centre: complex, radius: float, start: float = 0.0, sweep: float = 2 * math.pi,
            n: int = SAMPLES) -> np.ndarray:
    a = start + np.linspace(0, sweep, n)
    return centre + radius * np.exp(1j * a)


def constant_circle(kind: str, v: float) -> np.ndarray:
    """The r (impedance) or g (admittance) circle through Γ = ±1."""
    c = v / (1 + v)
    return _circle(c if kind == "r" else -c, 1 / (1 + v))


def admittance_arc(b: float) -> np.ndarray:
    """The b arc from Γ = −1 to the rim, inside the chart."""
    centre, radius = complex(-1, -1 / b), 1 / abs(b)
    rim = (1 - 1j * b) / (1 + 1j * b)
    a1, a2 = cmath.phase(-1 - centre), cmath.phase(rim - centre)
    sweep = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    if abs(centre + radius * cmath.exp(1j * (a1 + sweep / 2))) > 1:
        sweep -= math.copysign(2 * math.pi, sweep)
    return _circle(centre, radius, a1, sweep, SAMPLES // 2)


@dataclass
class Step:
    name: str
    start: str
    path: np.ndarray  # Γ from the start to the end
    text: str  # what it is, for its click text
    label: str
    chain: int  # steps that continue each other share a colour


class Chart:
    """The points, steps and circles of a spec, in the Γ plane."""

    def __init__(self, spec: dict[str, Any]):
        self.spec = spec
        self.z0 = _real(spec.get("z0", 50), "z0")
        self.f = _real(spec["f"], "f") if "f" in spec else None
        self.points: dict[str, complex] = {}
        for name, raw in spec["points"].items():
            z = _impedance(raw, f"points.{name}")
            if z.real < 0:
                raise SpecError("a negative resistance lies outside the chart (|Γ| > 1)",
                                f"points.{name}")
            self.points[name] = gamma(z / self.z0)
        self.at = dict(self.points)  # Γ at every point and step end
        self.steps: list[Step] = []
        previous, chain = next(iter(self.points)), 0
        for name, raw in spec.get("steps", {}).items():
            path = f"steps.{name}"
            if name in self.at:
                raise SpecError(f"`{name}` names a point already", path)
            start = raw.get("from", previous)
            if start not in self.at:
                raise SpecError(f"`{start}` is neither a point nor an earlier step "
                                f"(those are {', '.join(self.at)})", f"{path}.from")
            if start != previous:
                chain += 1
            curve, text = self._move(raw, self.at[start], path)
            self.steps.append(Step(name, start, curve, text, raw.get("label", _label(name)),
                                   chain))
            self.at[name] = complex(curve[-1])
            previous = name
        self.circles = list(spec.get("circles", []))
        for name in self.circles:
            if name in self.at:
                raise SpecError(f"`{name}` names a point or step already", "circles")

    # -- moves ------------------------------------------------------------------------

    def _move(self, raw: dict[str, Any], g0: complex, path: str) -> tuple[np.ndarray, str]:
        kinds = [k for k in STEP_KINDS if k in raw]
        if len(kinds) != 1:
            raise SpecError("give one move: `line`, `series`, `shunt` or `stub`", path)
        kind = kinds[0]
        if "length" in raw and kind != "stub":
            raise SpecError("`length` is a stub's; a line is `line: 0.1` (λ)", f"{path}.length")
        if "z0" in raw and kind not in ("line", "stub"):
            raise SpecError("`z0` is a line's or stub's impedance", f"{path}.z0")
        zl = _real(raw["z0"], f"{path}.z0") / self.z0 if "z0" in raw else 1.0
        line = f"{zl * self.z0:.3g} Ω " if "z0" in raw else ""
        t = np.linspace(0, 1, SAMPLES)
        if kind == "line":
            length = raw["line"]
            # Γ' relative to the line's impedance turns; map it back to the chart's
            a, b = zl - 1, zl + 1
            turned = (b * g0 - a) / (b - a * g0) * np.exp(-4j * math.pi * length * t)
            return ((a + b * turned) / (b + a * turned),
                    f"{length:g}λ of {line}line toward the generator")
        if kind == "stub":
            if "length" not in raw:
                raise SpecError("a stub needs its `length` (λ)", path)
            bl = 2 * math.pi * raw["length"]
            ys = 1j * math.tan(bl) / zl if raw["stub"] == "open" else -1j / (math.tan(bl) * zl)
            return _shunt(g0, ys, t), (f"{raw['stub']} {line}stub {raw['length']:g}λ: "
                                       f"Δy = {_c(ys)}")
        zs, what = self._element(raw[kind], f"{path}.{kind}")
        if kind == "series":
            return _series(g0, zs, t), f"series {what}: Δz = {_c(zs)}"
        if zs == 0:
            raise SpecError("a shunt short shorts everything after it", f"{path}.shunt")
        return _shunt(g0, 1 / zs, t), f"shunt {what}: Δy = {_c(1 / zs)}"

    def _element(self, raw: Any, path: str) -> tuple[complex, str]:
        """An element's normalized impedance, and how it reads."""
        if not isinstance(raw, dict):
            z = _impedance(raw, path)
            return z / self.z0, f"{_c(z)} Ω"
        (part, value), = raw.items()
        v = _real(value, f"{path}.{part}")
        what = f"{part} = {format_si(v, UNITS[part])}"
        if part == "R":
            return v / self.z0 + 0j, what
        if self.f is None:
            raise SpecError(f"`{part}` needs the frequency: give `f`", path)
        w = 2 * math.pi * self.f
        return (1j * w * v if part == "L" else 1 / (1j * w * v)) / self.z0, what

    # -- what a click says ------------------------------------------------------------

    def state(self, g: complex) -> str:
        z = impedance(g)
        y = complex(math.inf) if abs(g + 1) < 1e-12 else (1 - g) / (1 + g)
        text = (f"z = {_c(z)} (Z = {_c(z * self.z0)} Ω), y = {_c(y)}, Γ = {_polar(g)}, "
                f"VSWR {_vswr(g)}")
        return text + (": matched" if abs(g) < MATCHED else "")

    def info(self) -> dict[str, Info]:
        out = {}
        for name, g in self.points.items():
            loss = "∞" if abs(g) < 1e-9 else f"{-20 * math.log10(abs(g)):.3g}"
            out[name] = Info(name, f"{self.state(g)}, return loss {loss} dB")
        for s in self.steps:
            out[s.name] = Info(s.name, f"{s.text} from {s.start} → "
                                       f"{self.state(complex(s.path[-1]))}")
        for name in self.circles:
            if name == "vswr":
                first = next(iter(self.points))
                g = abs(self.points[first])
                out[name] = Info(name, f"|Γ| = {g:.3g} circle of {first} (VSWR {_vswr(g)}): "
                                       "where a lossless line of z0 takes it")
            else:
                kind, v = name[0], float(name[1:])
                move = "series reactance" if kind == "r" else "shunt susceptance"
                var = "z = " if kind == "r" else "y = "
                out[name] = Info(name, f"circle {kind} = {v:g}: {var}{v:g} + j…, "
                                       f"where a {move} moves")
        return out

    # -- the figure -------------------------------------------------------------------

    def tex(self, theme: Theme) -> str:
        chains = max((s.chain for s in self.steps), default=-1) + 1
        lines = [tex_color(f"napkinc{i}", theme.color(i)) for i in range(chains + 1)]
        lines += [tex_color("napkinhelper", theme.helper), "\\begin{tikzpicture}"]
        # The real axis' labels are drawn last, over the paths (see below).
        options = [f"width={WIDTH:g}cm", "tick label style={font=\\footnotesize}", "xticklabels={}"]
        if theme.decimal == "comma":
            options.append("/pgf/number format/use comma")
        if title := self.spec.get("title"):
            options.append(f"title={{{title}}}")
        lines.append("\\begin{smithchart}[" + ", ".join(options) + "]")
        if self.spec.get("admittance"):
            grid = [constant_circle("g", g) for g in GRID]
            grid += [admittance_arc(s * b) for b in GRID for s in (1, -1)]
            lines += [_plot("napkinhelper!70, dashed, line width=0.3pt, forget plot", g)
                      for g in grid]
        circles = self._circles()
        for name, curve in circles.items():
            style = ("napkinhelper, densely dashed, line width=0.8pt" if name == "vswr"
                     else "napkinhelper, line width=1pt")  # grey: steps take the palette
            lines.append(_plot(f"napkin id={name}, {style}, forget plot", curve))
        spots = self._label_spots(circles)
        for s in self.steps:
            color = f"napkinc{s.chain + 1}"
            lines.append(_plot(f"napkin id={s.name}, {color}, line width=1.1pt, "
                               "-{Stealth[length=2.4mm]}, forget plot", s.path))
            end = s.path[-1:]
            lines.append(_plot(f"napkin id={s.name}, {color}, only marks, mark=*, "
                               "mark size=1.5pt, forget plot", end))
            mid, anchor = spots[s.name]
            lines.append(_plot("draw=none, forget plot", s.path[mid:mid + 1],
                               _node(s.label, color, anchor)))
        for name, g in self.points.items():
            label = _node(_label(name), "napkinc0", spots[name][1])
            lines.append(_plot(f"napkin id={name}, napkinc0, only marks, mark=*, mark size=2pt, "
                               "forget plot", np.array([g]), label))
        # On a white ground over the paths, where pgfplots puts them: a path crossing
        # the axis doesn't run through their digits. (pgfplots' layers, which could
        # lift its own labels, break the chart's grid.)
        lines += [f"\\node[font=\\footnotesize, fill=white, inner sep=1pt, anchor=south, "
                  f"yshift=1pt] at (axis cs:{r:g},0) "
                  f"{{${format_number_tex(r, decimal=theme.decimal)}$}};" for r in GRID]
        lines += ["\\end{smithchart}", "\\end{tikzpicture}"]
        return "\n".join(lines)


    def _circles(self) -> dict[str, np.ndarray]:
        """The circles asked for: the VSWR circle through the first point, constant
        r or g circles."""
        return {name: _circle(0, abs(next(iter(self.points.values())))) if name == "vswr"
                else constant_circle(name[0], float(name[1:])) for name in self.circles}

    def _label_spots(self, circles: dict[str, np.ndarray]) -> dict[str, tuple[int, str]]:
        """Where each step's label goes, as the sample along its path and the anchor
        there, and each point's anchor: beside it, on the side a step bulges to
        (a point: away from the centre) or the next side round, at the first
        spot clear of the rim, the axis, the circles, the paths and the labels
        placed before it. A step's label prefers its middle, off the real axis
        where the chart's labels are."""
        def page(points: np.ndarray) -> np.ndarray:
            return np.column_stack((points.real, points.imag)) * RADIUS

        scene = placement.Scene()
        for line in (_circle(0, 1), np.array([-1, 1]), *circles.values(),
                     *(s.path for s in self.steps)):
            scene.add_line(page(np.asarray(line, dtype=complex)))
        spots: dict[str, tuple[int, str]] = {}
        for s in self.steps:
            samples = _label_samples(s.path)
            candidates = [(tuple(page(s.path[i:i + 1])[0]), a)
                          for i in samples for a in placement.around(_outward(s.path, i))]
            best, anchor = scene.place(candidates, placement.text_size(s.label))
            spots[s.name] = (samples[best * len(samples) // len(candidates)], anchor)
        for name, g in self.points.items():
            out = g / abs(g) if abs(g) > LABEL_IN else complex(1, 1) / math.sqrt(2)
            at = tuple(page(np.array([g]))[0])
            _, anchor = scene.place([(at, a) for a in placement.around(out)],
                                    placement.text_size(_label(name)))
            spots[name] = (0, anchor)
        return spots


def _series(g0: complex, zs: complex, t: np.ndarray) -> np.ndarray:
    if abs(g0 - 1) < 1e-12:  # an open stays open
        return np.full(t.shape, g0)
    z = impedance(g0) + t * zs
    return (z - 1) / (z + 1)


def _shunt(g0: complex, ys: complex, t: np.ndarray) -> np.ndarray:
    if abs(g0 + 1) < 1e-12:  # a short stays a short
        return np.full(t.shape, g0)
    y = (1 - g0) / (1 + g0) + t * ys
    return (1 - y) / (1 + y)


def _label_samples(path: np.ndarray) -> list[int]:
    """Samples along a path its label may sit at, best first: halfway along, then
    further out, those near the real axis (where the chart's labels are) last."""
    steps = np.abs(np.diff(path))
    if not steps.sum():
        return [0]
    along = np.cumsum(steps) / steps.sum()
    samples = list(dict.fromkeys(int(np.searchsorted(along, share)) for share in AXIS_SHARES))
    return sorted(samples, key=lambda i: abs(path[i].imag) <= AXIS_CLEAR)


def _outward(path: np.ndarray, i: int) -> complex:
    """The side a path bulges to at sample i (away from its chord); a straight path's
    side away from the chart's centre."""
    p = complex(path[i])
    bulge = p - complex(path[0] + path[-1]) / 2
    if abs(bulge) > 0.02:
        return bulge / abs(bulge)
    d = complex(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)])
    normal = 1j * d / abs(d) if abs(d) else 1j
    return -normal if (normal.conjugate() * p).real < 0 else normal


def _node(label: str, color: str, anchor: str) -> str:
    return f" node[anchor={anchor}, inner sep=2pt, font=\\small, text={color}] {{${label}$}}"


def _plot(style: str, points: np.ndarray, node: str = "") -> str:
    coords = " ".join(f"({p.real:.5f},{p.imag:.5f})" for p in points)
    return f"\\addplot[is smithchart cs, mark=none, {style}] coordinates {{{coords}}}{node};"


class Smith(Component):
    kind = "smith"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Chart(spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=Chart(spec).info(), svg=await self.viewer_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Chart(spec).tex(theme)
