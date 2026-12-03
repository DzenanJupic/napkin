"""phasor: a phasor diagram (Zeigerdiagramm) drawn as a plot.

Phasors are given in polar (`mag`, `angle` in degrees) or cartesian form, or
as the sum of others; a sum's parts are drawn head to tail, so Kirchhoff's
laws close as polygons. The diagram compiles to a plot: each phasor's value
and drawn start and end become derived params (expressions over the user's
params), arrows and angle arcs refer to them, and sliders move everything.

Quantities of different kinds share one picture at different scales: the
phasors sharing a first letter (U…, I…) or a sum form a quantity, and one
whose phasors would be drawn below a fifth of the longest is scaled up by a
round factor, like a Maßstab. The info says so.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

from .. import expr
from ..blocks import SpecError
from ..theme import Theme
from ..units import format_si
from .base import Component, Info, Rendered
from .plot import ARC_LABEL, Plot, canonical_params, default_label, params_env, sweep

PAD = 0.14  # of the larger span, around the diagram: room for labels
ASPECT = (0.6, 2.5)  # the view's width / height is kept in here: room for labels
ARC = 0.28  # an angle's radius, of the shorter of its two phasors …
ARC_MIN = 0.09  # … but at least this much of the view
SMALL = 0.2  # a quantity drawn shorter than this, of the longest, is scaled up
SCALED = 0.6  # … to about this
COINCIDE = 0.15  # arrows in one direction whose lengths differ less than this look like one
LABEL_GAP = 0.1  # of the view: labels closer than this overlap


@dataclass
class PhasorDef:
    """One phasor as given: its value as expressions and how it is drawn."""

    name: str
    re: str  # expression of the value's real part (derived params of parts for a sum)
    im: str
    parts: list[str] | None  # set for a sum
    after: str | None  # `from`: starts at this phasor's tip
    scale: float | None  # given; None: from its quantity
    label: str
    color: int | str | None
    unit: str | None


def _expr(value: Any, path: str, names: set[str]) -> expr.Expr:
    try:
        parsed = expr.parse(value)
        parsed.check(names)
    except expr.ExprError as e:
        raise SpecError(str(e), path) from None
    return parsed


def default_phasor_label(name: str) -> str:
    """`UR` -> `\\underline{U}_{R}`: the first letter underlined, the rest a subscript."""
    base, sub = name[0], name[1:].lstrip("_")
    return f"\\underline{{{base}}}" + (f"_{{{sub}}}" if sub else "")


def _round_scales(x: float) -> list[float]:
    """Round factors (1, 2, 5 times a power of ten) not above x, largest first, down to 1."""
    if x < 1:
        return [1.0]
    out = [m * 10.0 ** k for k in range(math.floor(math.log10(x)) + 1) for m in (1, 2, 5)]
    return sorted((v for v in out if v <= x), reverse=True)


def _coincide(a: complex, b: complex) -> bool:
    """Same direction and nearly the same length: drawn from one point they look like one."""
    if not a or not b:
        return False
    turn = abs(math.atan2((b / a).imag, (b / a).real))
    return turn < math.radians(2) and abs(abs(a) - abs(b)) < COINCIDE * max(abs(a), abs(b))


def _p(name: str, part: str) -> str:
    """A derived param's name: `_UR_re` (user params may not start with `_`)."""
    return f"_{name}_{part}"


class Diagram:
    """The phasors of a spec, checked, with the plot params that place them."""

    def __init__(self, spec: dict[str, Any]):
        names = set(spec.get("params", {}))
        if reserved := sorted(n for n in names if n.startswith("_")):
            raise SpecError("names starting with `_` are napkin's own; rename the param",
                            f"params.{reserved[0]}")
        self.phasors: dict[str, PhasorDef] = {}
        for name, p in spec["phasors"].items():
            if name in names:
                raise SpecError(f"`{name}` is both a phasor and a param; rename one",
                                f"phasors.{name}")
            self.phasors[name] = self._phasor(name, p, names)
        self.sum_of: dict[str, str] = {}  # part -> its sum
        for p in self.phasors.values():
            for part in p.parts or ():
                self._known(part, f"phasors.{p.name}.sum")
                if part in self.sum_of:
                    raise SpecError(f"`{part}` is in two sums (`{self.sum_of[part]}` and "
                                    f"`{p.name}`); a phasor is drawn once", f"phasors.{p.name}")
                if self.phasors[part].after:
                    raise SpecError(f"`{part}` is placed by the sum `{p.name}`; drop its "
                                    f"`from`", f"phasors.{part}.from")
                self.sum_of[part] = p.name
            if p.after:
                self._known(p.after, f"phasors.{p.name}.from")
        self.angles: dict[str, tuple[str, str]] = {}
        for name, (a, b) in spec.get("angles", {}).items():
            path = f"angles.{name}"
            if name in names or name in self.phasors:
                raise SpecError(f"`{name}` names two things; rename the angle", path)
            for p in (a, b):
                self._known(p, path)
            if a == b:
                raise SpecError("needs two different phasors", path)
            self.angles[name] = (a, b)
        self.order = self._value_order()
        self._check_units()

    def _phasor(self, name: str, p: Any, names: set[str]) -> PhasorDef:
        path = f"phasors.{name}"
        opts = p if isinstance(p, dict) else {}
        label = opts.get("label", default_phasor_label(name))
        common = {"after": opts.get("from"), "scale": opts.get("scale"), "label": label,
                  "color": opts.get("color")}
        if isinstance(p, list) or "re" in opts:
            re_raw, im_raw = p if isinstance(p, list) else (opts["re"], opts["im"])
            re, im = _expr(re_raw, path, names), _expr(im_raw, path, names)
            return PhasorDef(name, f"({re.src})", f"({im.src})", None,
                             unit=re.unit or im.unit, **common)
        if "sum" in opts:
            parts = opts["sum"]
            return PhasorDef(name, " + ".join(_p(q, "re") for q in parts),
                             " + ".join(_p(q, "im") for q in parts), list(parts), unit=None,
                             **common)
        mag = _expr(opts["mag"], f"{path}.mag", names)
        angle = _expr(opts.get("angle", 0), f"{path}.angle", names)
        rad = f"({angle.src})*pi/180"
        return PhasorDef(name, f"({mag.src})*cos({rad})", f"({mag.src})*sin({rad})", None,
                         unit=mag.unit, **common)

    def _known(self, name: str, path: str) -> None:
        if name not in self.phasors:
            raise SpecError(f"`{name}` is not a phasor (phasors: {', '.join(self.phasors)})",
                            path)

    def _value_order(self) -> list[str]:
        """Phasors with every sum after its parts."""
        order: list[str] = []
        state: dict[str, str] = {}

        def visit(name: str) -> None:
            if state.get(name) == "done":
                return
            if state.get(name) == "open":
                raise SpecError(f"`{name}` is a sum of itself", f"phasors.{name}.sum")
            state[name] = "open"
            for part in self.phasors[name].parts or ():
                visit(part)
            state[name] = "done"
            order.append(name)

        for name in self.phasors:
            visit(name)
        return order

    def _check_units(self) -> None:
        """A sum takes its parts' unit; parts of different units cannot add."""
        for name in self.order:
            p = self.phasors[name]
            if p.parts:
                units = {self.phasors[q].unit for q in p.parts} - {None}
                if len(units) > 1:
                    raise SpecError(f"adds {' and '.join(sorted(units))}; a sum's parts need "
                                    f"one unit", f"phasors.{name}.sum")
                p.unit = p.unit or next(iter(units), None)

    # -- quantities and scales -------------------------------------------------------

    def quantities(self) -> list[list[str]]:
        """Phasors grouped by first letter, joined through sums, in spec order."""
        parent = {n: n for n in self.phasors}

        def root(n: str) -> str:
            while parent[n] != n:
                n = parent[n]
            return n

        firsts: dict[str, str] = {}
        for n in self.phasors:
            parent[root(n)] = root(firsts.setdefault(n[0], n))
        for part, s in self.sum_of.items():
            parent[root(part)] = root(s)
        groups: dict[str, list[str]] = {}
        for n in self.phasors:
            groups.setdefault(root(n), []).append(n)
        return list(groups.values())

    def scales(self, values: dict[str, complex]) -> dict[str, float]:
        """Each phasor's drawing scale: given, or 1, or a round factor for a
        quantity that would be drawn too small beside the longest."""
        scale: dict[str, float] = {}
        given: list[tuple[list[str], float | None]] = []
        for group in self.quantities():
            fixed = {self.phasors[n].scale for n in group} - {None}
            if len(fixed) > 1:
                raise SpecError(f"{', '.join(group)} are one quantity (a first letter or a sum) "
                                f"with different scales; give one", "phasors")
            given.append((group, next(iter(fixed), None)))
        longest = max((abs(values[n]) * (s or 1) for g, s in given for n in g), default=0)
        for group, s in given:
            if s is None:
                s = self._scale(group, given, values, longest)
            scale.update(dict.fromkeys(group, s))
        return scale

    @staticmethod
    def _scale(group: list[str], given: list[tuple[list[str], float | None]],
               values: dict[str, complex], longest: float) -> float:
        """1, or for a quantity drawn tiny a round factor bringing it to about
        SCALED of the longest, avoiding one that lays it exactly over a phasor
        of another quantity (I over U_R in a series circuit)."""
        m = max(abs(values[n]) for n in group)
        if not 0 < m < SMALL * longest:
            return 1.0
        others = [values[n] * (s or 1) for g, s in given if g is not group for n in g]
        candidates = _round_scales(SCALED * longest / m)
        return next((c for c in candidates
                     if not any(_coincide(values[n] * c, o) for n in group for o in others)),
                    candidates[0])

    # -- the plot --------------------------------------------------------------------

    def values(self) -> dict[str, str]:
        """Plot params for every phasor's value (`_P_re`, `_P_im`), parts first."""
        out: dict[str, str] = {}
        for n in self.order:
            out[_p(n, "re")], out[_p(n, "im")] = self.phasors[n].re, self.phasors[n].im
        return out

    def positions(self, scale: dict[str, float]) -> dict[str, str]:
        """Plot params for every phasor's drawn start and end (`_P_x0`, `_P_y0`,
        `_P_x1`, `_P_y1`) over its value params, in dependency order."""
        out: dict[str, str] = {}
        placing: set[str] = set()

        def place(n: str) -> None:
            if _p(n, "x1") in out:
                return
            if n in placing:
                raise SpecError(f"`{n}` starts at its own tip (a loop of `from`)",
                                f"phasors.{n}.from")
            placing.add(n)
            p = self.phasors[n]
            if n in self.sum_of:  # head to tail after the previous part
                s = self.sum_of[n]
                parts = self.phasors[s].parts or []
                k = parts.index(n)
                if k == 0:
                    place(s)
                    x0, y0 = _p(s, "x0"), _p(s, "y0")
                else:
                    place(parts[k - 1])
                    x0, y0 = _p(parts[k - 1], "x1"), _p(parts[k - 1], "y1")
            elif p.after:
                place(p.after)
                x0, y0 = _p(p.after, "x1"), _p(p.after, "y1")
            else:
                x0 = y0 = "0"
            out[_p(n, "x0")], out[_p(n, "y0")] = x0, y0
            k = f"{scale[n]:.6g}*"
            out[_p(n, "x1")] = f"{_p(n, 'x0')} + {k}{_p(n, 're')}"
            out[_p(n, "y1")] = f"{_p(n, 'y0')} + {k}{_p(n, 'im')}"
            placing.discard(n)

        for n in self.phasors:
            place(n)
        return out


def _parsed(srcs: dict[str, str], known: set[str]) -> list[tuple[str, expr.Expr]]:
    """Derived params parsed in order, each over the params and those before it."""
    out: list[tuple[str, expr.Expr]] = []
    for name, src in srcs.items():
        out.append((name, _expr(src, "phasors", known | {n for n, _ in out})))
    return out


def _evaluate(derived: list[tuple[str, expr.Expr]], env: dict[str, float]) -> dict[str, float]:
    e = dict(env)
    for name, ex in derived:
        e[name] = ex.value(e)
    return e


@dataclass
class Placed:
    """A diagram with its drawing scales, derived params (values, then drawn
    positions) and their values at the current params."""

    diagram: Diagram
    scale: dict[str, float]
    derived: dict[str, str]
    state: dict[str, float]

    @classmethod
    def of(cls, spec: dict[str, Any]) -> Placed:
        d = Diagram(spec)
        env = params_env(spec)
        values = d.values()
        now = _evaluate(_parsed(values, set(env)), env)
        scale = d.scales({n: complex(now[_p(n, "re")], now[_p(n, "im")]) for n in d.phasors})
        derived = {**values, **d.positions(scale)}
        return cls(d, scale, derived, _evaluate(_parsed(derived, set(env)), env))

    def value(self, n: str) -> complex:
        return complex(self.state[_p(n, "re")], self.state[_p(n, "im")])

    def segments(self) -> dict[str, Segment]:
        """Each phasor as drawn: x0, y0, x1, y1."""
        return {n: tuple(self.state[_p(n, k)] for k in ("x0", "y0", "x1", "y1"))  # type: ignore[misc]
                for n in self.diagram.phasors}


Segment = tuple[float, float, float, float]  # x0, y0, x1, y1 as drawn


def _view(segs: dict[str, Segment]) -> tuple[float, ...]:
    """x0, x1, y0, y1 holding the origin and every phasor, padded."""
    xs = [0.0] + [v for x0, _, x1, _ in segs.values() for v in (x0, x1)]
    ys = [0.0] + [v for _, y0, _, y1 in segs.values() for v in (y0, y1)]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    pad = PAD * max(x1 - x0, y1 - y0) or 1.0
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 - pad, y1 + pad
    w, h = x1 - x0, y1 - y0
    grow_x, grow_y = max(ASPECT[0] * h - w, 0) / 2, max(w / ASPECT[1] - h, 0) / 2
    return x0 - grow_x, x1 + grow_x, y0 - grow_y, y1 + grow_y


def _anchor(seg: Segment, side: str, pos: float, span: float) -> complex:
    """Roughly where a phasor's label sits: beside it at `pos` on `side`."""
    x0, y0, x1, y1 = seg
    d = complex(x1 - x0, y1 - y0)
    normal = d * (1j if side == "left" else -1j) / (abs(d) or 1)
    return complex(x0, y0) + pos * d + normal * LABEL_GAP * span / 2


def _distance(p: complex, seg: Segment) -> float:
    a, b = complex(seg[0], seg[1]), complex(seg[2], seg[3])
    t = 0.0 if a == b else min(max(((p - a) / (b - a)).real, 0.0), 1.0)
    return abs(p - (a + t * (b - a)))


@dataclass
class AngleMark:
    """An angle's arc at the default radius r (scaled by the chosen factor)."""

    centre: complex
    start: float
    end: float
    r: float

    def point(self, k: float, t: float, radius: float = 1.0) -> complex:
        """At factor k, fraction t of the sweep, `radius` radii out."""
        a = self.start + sweep(self.start, self.end) * t
        return self.centre + k * self.r * radius * complex(math.cos(a), math.sin(a))


ARC_FACTORS = (1.0, 1.4, 1.8, 0.7)  # radii an angle may take, preferred first
POSITIONS = (0.5, 0.75, 0.3)  # where along a phasor its label may sit, preferred first


@dataclass
class Labels:
    """Where the labels go: per phasor a side and a position along it, per
    angle a radius factor."""

    sides: dict[str, str]
    pos: dict[str, float]
    ks: dict[str, float]


def _place_labels(segs: dict[str, Segment], marks: dict[str, AngleMark], span: float
                  ) -> Labels:
    """Start with every label beside the middle of its phasor, away from the
    diagram's middle, and every arc at its default radius; then change one
    choice at a time while that lowers the overlap of labels with each other,
    with arrows and with arcs."""
    gap = LABEL_GAP * span
    pts = [p for x0, y0, x1, y1 in segs.values() for p in ((x0, y0), (x1, y1))]
    cx, cy = (sum(c) / len(pts) for c in zip(*pts))
    sides: dict[str, str] = {}
    for n, (x0, y0, x1, y1) in segs.items():
        cross = (x1 - x0) * (cy - (y0 + y1) / 2) - (y1 - y0) * (cx - (x0 + x1) / 2)
        sides[n] = "right" if cross > 1e-9 * max(1.0, abs(x1 - x0) + abs(y1 - y0)) ** 2 \
            else "left"
    preferred = dict(sides)
    pos = dict.fromkeys(segs, POSITIONS[0])
    ks = dict.fromkeys(marks, ARC_FACTORS[0])

    def cost() -> float:
        labels = {n: _anchor(segs[n], sides[n], pos[n], span) for n in segs}
        labels |= {a: m.point(ks[a], 0.5, ARC_LABEL) for a, m in marks.items()}
        arcs = [m.point(ks[a], t / 8) for a, m in marks.items() for t in range(9)]
        total = 0.0
        items = list(labels.items())
        for i, (n, p) in enumerate(items):
            total += sum(max(0.0, gap - abs(p - q)) for _, q in items[:i])
            total += sum(max(0.0, gap / 2 - _distance(p, s)) for m, s in segs.items() if m != n)
            if n in segs:
                total += sum(max(0.0, gap / 2 - abs(p - q)) for q in arcs)
        total += 0.05 * gap * sum(sides[n] != preferred[n] for n in segs)
        total += 0.05 * gap * sum(POSITIONS.index(p) for p in pos.values())
        return total + 0.05 * gap * sum(ARC_FACTORS.index(k) for k in ks.values())

    best = cost()
    for _ in range(10):
        improved = False
        choices = [(sides, n, ("left", "right")) for n in segs]
        choices += [(pos, n, POSITIONS) for n in segs]
        choices += [(ks, a, ARC_FACTORS) for a in marks]
        for table, key, options in choices:
            for option in options:
                old, table[key] = table[key], option
                if (c := cost()) < best - 1e-9:
                    best, improved = c, True
                else:
                    table[key] = old
        if not improved:
            break
    return Labels(sides, pos, ks)


def _free(base: str, taken: set[str]) -> str:
    names = itertools.chain([base], (f"{base}{k}" for k in itertools.count(1)))
    return next(n for n in names if n not in taken)


def _deg(rad: float) -> str:
    return f"{math.degrees(rad):.3g}°"


class Phasor(Component):
    kind = "phasor"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        spec = dict(spec)
        canonical_params(spec)
        self.compile(spec, Theme())
        return spec

    def compile(self, spec: dict[str, Any], theme: Theme) -> dict[str, Any]:
        return self._plot(Placed.of(spec), spec)

    @staticmethod
    def _plot(placed: Placed, spec: dict[str, Any]) -> dict[str, Any]:
        """The plot that draws this diagram. The view fits the current params;
        the browser grows it when a slider moves a phasor out."""
        d, scale = placed.diagram, placed.scale
        names = list(d.phasors)
        segs = placed.segments()
        x0, x1, y0, y1 = _view(segs)
        span = max(x1 - x0, y1 - y0)
        marks = {}
        for name, (a, b) in d.angles.items():
            ends = [complex(segs[q][2] - segs[q][0], segs[q][3] - segs[q][1]) for q in (a, b)]
            marks[name] = AngleMark(complex(segs[a][0], segs[a][1]),
                                    *(math.atan2(e.imag, e.real) for e in ends),
                                    max(ARC_MIN * span, ARC * min(abs(e) for e in ends)))
        labels = _place_labels(segs, marks, span)
        letters = list(dict.fromkeys(n[0] for n in names))  # one colour per quantity letter
        lines = {}
        # Longest first: a short arrow over a long one stays visible (I over U_R).
        for n in sorted(names, key=lambda n: -abs(complex(segs[n][2] - segs[n][0],
                                                          segs[n][3] - segs[n][1]))):
            p = d.phasors[n]
            lines[n] = {"from": [_p(n, "x0"), _p(n, "y0")], "to": [_p(n, "x1"), _p(n, "y1")],
                        "style": "arrow", "label": p.label, "side": labels.sides[n],
                        "pos": labels.pos[n],
                        "color": letters.index(n[0]) if p.color is None else p.color}
        arcs = {}
        for name, (a, b) in d.angles.items():
            length = [f"hypot({_p(q, 're')}, {_p(q, 'im')})*{scale[q]:.6g}" for q in (a, b)]
            r = f"max({ARC_MIN * span:.6g}, {ARC}*min({', '.join(length)}))"
            arcs[name] = {"at": [_p(a, "x0"), _p(a, "y0")],
                          "r": r if labels.ks[name] == 1 else f"{labels.ks[name]:g}*{r}",
                          "from": f"atan2({_p(a, 'im')}, {_p(a, 're')})",
                          "to": f"atan2({_p(b, 'im')}, {_p(b, 're')})",
                          "label": default_label(name)}
        plot: dict[str, Any] = {
            "x": {"var": _free("x", set(placed.state)), "min": x0, "max": x1,
                  "label": "\\mathrm{Re}", "ticks": []},
            "y": {"min": y0, "max": y1, "label": "\\mathrm{Im}", "ticks": []},
            "params": {**spec.get("params", {}), **placed.derived},
            "lines": lines, "arcs": arcs, "aspect": "equal", "axes": "middle", "legend": False,
        }
        if "title" in spec:
            plot["title"] = spec["title"]
        return plot

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        placed = Placed.of(spec)
        rendered = await Plot(self.env).render(self._plot(placed, spec), theme)
        info = {k: v for k, v in rendered.info.items() if not k.startswith("_")}
        info.update(self._info(placed))
        return Rendered(info=info, data=rendered.data)

    @staticmethod
    def _info(placed: Placed) -> dict[str, Info]:
        """What each phasor and angle is, at the current param values."""
        d = placed.diagram
        info: dict[str, Info] = {}
        for n, p in d.phasors.items():
            v = placed.value(n)
            # cos(90°) is not quite 0: drop parts below the rounding noise
            v = complex(*(c if abs(c) > 1e-12 * abs(v) else 0.0 for c in (v.real, v.imag)))
            text = f"{n} = " + (" + ".join(p.parts) + " = " if p.parts else "")
            text += f"{format_si(abs(v), p.unit)}∠{_deg(math.atan2(v.imag, v.real))}"
            text += f" ({v.real:.4g} {'-' if v.imag < 0 else '+'} {abs(v.imag):.4g}j)"
            if placed.scale[n] != 1:
                text += f", drawn ×{placed.scale[n]:g}"
            info[n] = Info(n, text)
        for name, (a, b) in d.angles.items():
            va, vb = placed.value(a), placed.value(b)
            phi = math.atan2((vb / va).imag, (vb / va).real) if va and vb else 0.0
            info[name] = Info(name, f"{name} = {_deg(phi)}: from {a} to {b}")
        return info

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Plot(self.env).tex(self.compile(spec, theme), theme)

    def set_param(self, spec: dict[str, Any], name: str, value: float) -> dict[str, Any]:
        moved = Plot(self.env).set_param(self.compile(spec, Theme()), name, value)
        return {**spec, "params": {**spec["params"], name: moved["params"][name]}}

    def param_text(self, spec: dict[str, Any], name: str) -> str:
        return Plot(self.env).param_text(self.compile(spec, Theme()), name)
