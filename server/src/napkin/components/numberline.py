"""numberline: number lines with intervals, unions and points.

Sets are written in interval notation, as the agent writes them in text:
`(-1, 3]`, `[0, inf)`, the German `]a, b[`, unions with `∪`, finite sets
`{1, 2}`. Bounds are expressions (`-sqrt(2)`, `pi/2`), placed exactly and
labelled in their exact form where no tick label says it already. One set
is drawn on the axis; several get a row each above it, with guides down to
the axis, as for intersections and unions.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .. import expr
from ..blocks import SpecError
from ..tf import to_sympy
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

WIDTH = 10.0  # cm, from the range's start to its end
ROW = 0.6  # cm between set rows
CROWD = 0.5  # cm: a tick label this close to a bound's label gives way
CLASH = 0.75  # cm: a bound's label this close to a bound on a tick drops a line
INFINITY = {"inf", "oo", "∞", "infinity"}
OPENERS, CLOSERS = "[(]", "])["
SEPARATORS = ("or", "∪", "u", "U", ",")  # between the pieces of a union


@dataclass
class Bound:
    value: float  # ±inf when unbounded
    tex: str
    closed: bool

    @property
    def finite(self) -> bool:
        return math.isfinite(self.value)


@dataclass
class Piece:
    lo: Bound
    hi: Bound  # the same as lo for a single point

    @property
    def empty(self) -> bool:
        if self.lo.value == self.hi.value:
            return not (self.lo.closed and self.hi.closed)
        return self.lo.value > self.hi.value

    def text(self) -> str:
        if self.lo is self.hi:
            return f"{{{self.lo.tex}}}"
        return f"{'[' if self.lo.closed else '('}{self.lo.tex}, {self.hi.tex}" \
               f"{']' if self.hi.closed else ')'}"


@dataclass
class NumberSet:
    name: str
    label: str | None
    pieces: list[Piece]
    color: str

    def text(self) -> str:
        return " ∪ ".join(p.text() for p in self.pieces)


def _bound(src: str, closed: bool, where: str) -> Bound:
    src = src.strip()
    sign = -1 if src.startswith("-") else 1
    if src.lstrip("+-").strip().lower() in INFINITY:
        if closed:
            raise SpecError(f"`{src}` is not a number, so it can't be included; use ( or )",
                            where)
        return Bound(sign * math.inf, "-\\infty" if sign < 0 else "\\infty", False)
    try:
        e = expr.parse(src)
        return Bound(e.value(), expr.to_tex(e), closed)
    except expr.ExprError as err:
        raise SpecError(f"`{src}`: {err}", where) from None


def _split(text: str, i: int, stops: str, where: str) -> tuple[str, int]:
    """Text from i up to the first of `stops` outside parentheses."""
    depth, start = 0, i
    while i < len(text):
        c = text[i]
        if c == "(":
            depth += 1
        elif c == ")" and depth:
            depth -= 1
        elif c in stops and depth == 0:
            return text[start:i], i
        i += 1
    raise SpecError(f"expected interval notation like (-1, 3], [0, inf) or {{2}} "
                    f"(got `{text}`)", where)


def parse_set(text: str, where: str) -> list[Piece]:
    """Interval notation -> pieces: `(-inf, -1) ∪ [2, sqrt(5)]`, `]0, 1[`, `{1, 2}`."""
    pieces: list[Piece] = []
    i, text = 0, str(text)
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        if pieces and (sep := next((s for s in SEPARATORS if text.startswith(s, i)), None)):
            i += len(sep)
            continue
        if text[i] == "{":
            body, i = _split(text, i + 1, "}", where)
            for item in body.split(","):
                b = _bound(item, True, where)
                pieces.append(Piece(b, b))
            i += 1
            continue
        if text[i] not in OPENERS:
            raise SpecError(f"expected interval notation like (-1, 3], [0, inf) or {{2}} "
                            f"(got `{text}`)", where)
        lo_closed = text[i] == "["
        lo, i = _split(text, i + 1, ",", where)
        hi, i = _split(text, i + 1, CLOSERS, where)
        piece = Piece(_bound(lo, lo_closed, where), _bound(hi, text[i] == "]", where))
        if piece.empty:
            raise SpecError(f"`{piece.text()}` is empty", where)
        pieces.append(piece)
        i += 1
    if not pieces:
        raise SpecError("expected interval notation like (-1, 3], [0, inf) or {2}", where)
    return pieces


class Line:
    """The checked spec: sets, points, range and ticks."""

    def __init__(self, spec: dict[str, Any], theme: Theme):
        self.var = str(spec.get("var", "x"))
        self.sets: list[NumberSet] = []
        for k, (name, value) in enumerate(spec.get("sets", {}).items()):
            where = f"sets.{name}"
            label = None
            if isinstance(value, dict):
                label, value = value.get("label"), value["set"]
            if isinstance(value, list) and len(value) == 2 and not any(
                    isinstance(v, str) and v.strip()[:1] in OPENERS + "{" for v in value):
                value = f"[{value[0]}, {value[1]}]"  # YAML read [0, 1] as a list
            pieces = [p for item in (value if isinstance(value, list) else [value])
                      for p in parse_set(str(item), where)]
            color = theme.palette[k % len(theme.palette)]
            self.sets.append(NumberSet(str(name), label, pieces, color))
        self.points: list[tuple[str, Bound, str]] = []  # name, value, label
        for name, value in spec.get("points", {}).items():
            if not isinstance(value, dict):
                value = {"at": value}
            b = _bound(str(value["at"]), False, f"points.{name}")
            if not b.finite:
                raise SpecError("a point needs a finite value", f"points.{name}")
            b.closed = not value.get("open", False)
            self.points.append((str(name), b, value.get("label", expr.name_tex(str(name)))))
        if not self.sets and not self.points:
            raise SpecError("nothing to draw; add `sets` or `points`", "sets")
        if both := {s.name for s in self.sets} & {n for n, _, _ in self.points}:
            name = sorted(both)[0]
            raise SpecError(f"`{name}` is both a set and a point", f"points.{name}")
        self.lo, self.hi = self._range(spec)
        self.ticks = self._ticks(spec.get("ticks"))

    def bounds(self) -> list[Bound]:
        """Every finite bound and point, which the figure labels."""
        out = [b for s in self.sets for p in s.pieces
               for b in ([p.lo] if p.lo is p.hi else [p.lo, p.hi])]
        return [b for b in out if b.finite] + [b for _, b, _ in self.points]

    def _range(self, spec: dict[str, Any]) -> tuple[float, float]:
        if "range" in spec:
            lo, hi = (_bound(str(v), False, "range").value for v in spec["range"])
            if not lo < hi:
                raise SpecError("expected [from, to] with from < to", "range")
            if out := [b for b in self.bounds() if not lo <= b.value <= hi]:
                raise SpecError(f"{out[0].tex} is outside the range", "range")
            return lo, hi
        values = [b.value for b in self.bounds()]
        if not values:
            return -5.0, 5.0
        lo, hi = min(values), max(values)
        margin = max(0.25 * (hi - lo), 1.0)
        return lo - margin, hi + margin

    def _ticks(self, ticks: Any) -> list[tuple[float, str]]:
        if isinstance(ticks, list):
            out = [_bound(str(t), True, "ticks") for t in ticks]
            return [(b.value, b.tex) for b in out if self.lo <= b.value <= self.hi]
        src = None if ticks is None else str(ticks)
        step = _bound(src, True, "ticks").value if src else _nice((self.hi - self.lo) / 8)
        if step <= 0:
            raise SpecError("a tick spacing is positive", "ticks")
        label = (_multiples(src) if src else None) or (lambda k: _number(k * step))
        first, last = math.ceil(self.lo / step - 1e-9), math.floor(self.hi / step + 1e-9)
        return [(k * step, label(k)) for k in range(first, last + 1)]

    def x(self, value: float) -> float:
        value = min(max(value, self.lo), self.hi)
        return (value - self.lo) / (self.hi - self.lo) * WIDTH


def _nice(raw: float) -> float:
    """The 1-2-5 step nearest above `raw`."""
    exp = 10 ** math.floor(math.log10(raw))
    return next(m * exp for m in (1, 2, 5, 10) if m * exp >= raw)


def _multiples(src: str) -> Callable[[int], str] | None:
    """k -> TeX of k times a symbolic spacing (pi/2, pi, 3pi/2); None for a plain number."""
    e = expr.parse(src)
    if e.is_literal:
        return None
    try:
        unit = to_sympy(e.root, {}, "ticks")
    except SpecError:  # a function to_sympy doesn't take: decimal labels
        return None
    from sympy import latex

    return lambda k: latex(k * unit)


def _number(v: float) -> str:
    text = f"{v:.6g}"
    return "0" if text == "-0" else text


class NumberLine(Component):
    kind = "numberline"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Line(spec, Theme())
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        line = Line(spec, theme)
        info = {s.name: Info(s.name, f"set {s.name} = {s.text()}") for s in line.sets}
        for name, b, _ in line.points:
            info[name] = Info(name, f"point {name} = {b.tex}" + ("" if b.closed else ", open"))
        return Rendered(info=info, svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        line = Line(spec, theme)
        out = [tex_color("napkinhelper", theme.helper),
               "\\begin{tikzpicture}[>={Stealth[length=2.2mm]}, font=\\small]",
               f"\\draw[->, line width=0.6pt] (-0.15, 0) -- ({WIDTH + 0.4:.3f}, 0) "
               f"node[right] {{${expr.name_tex(line.var)}$}};"]
        # Bounds off the ticks are labelled exactly. Plain tick labels next to them
        # give way; next to a bound on a tick (whose label stays), they drop a line.
        ticks = {round(line.x(v), 6) for v, _ in line.ticks}
        bounds = {round(line.x(b.value), 6) for b in line.bounds()}
        own = {round(line.x(b.value), 6): b.tex for b in line.bounds()
               if round(line.x(b.value), 6) not in ticks}
        for v, tex in line.ticks:
            x = round(line.x(v), 6)
            hidden = x not in bounds and any(abs(x - o) < CROWD for o in own)
            text = "" if hidden else f"${tex}$"
            out.append(f"\\draw ({x:.3f}, 0.08) -- ({x:.3f}, -0.08) node[below] {{{text}}};")
        for x, tex in own.items():
            y = -0.08
            if any(abs(x - t) < CLASH for t in ticks & bounds):
                y = -0.55
                out.append(f"\\draw[napkinhelper, dotted] ({x:.3f}, -0.08) -- ({x:.3f}, {y});")
            out.append(f"\\node[below, text depth=0.25ex] at ({x:.3f}, {y}) {{${tex}$}};")
        rows = len(line.sets) > 1
        for k, s in enumerate(line.sets):
            y = (len(line.sets) - k) * ROW if rows else 0
            out += self._set(line, s, y, rows)
        for name, b, label in line.points:
            x = line.x(b.value)
            dot = "\\fill" if b.closed else "\\filldraw[fill=white, line width=0.8pt]"
            out += [f"\\begin{{scope}}[napkin id={name}]",
                    f"{dot} ({x:.3f}, 0) circle (1.8pt) node[above=1pt] {{${label}$}};",
                    "\\end{scope}"]
        out.append("\\end{tikzpicture}")
        return "\n".join(out)

    @staticmethod
    def _set(line: Line, s: NumberSet, y: float, rows: bool) -> list[str]:
        color = s.color[1:].upper()
        out = [f"\\begin{{scope}}[napkin id={s.name}]",
               f"\\definecolor{{napkinset}}{{HTML}}{{{color}}}"]
        for p in s.pieces:
            x0, x1 = line.x(p.lo.value), line.x(p.hi.value)
            if p.lo is not p.hi:
                tips = ("<" if not p.lo.finite else "") + "-" + (">" if not p.hi.finite else "")
                beyond = 0.3 if rows else 0.15  # an arrow to infinity, short of the axis's
                x0 -= 0 if p.lo.finite else beyond
                x1 += 0 if p.hi.finite else beyond
                out.append(f"\\draw[{tips}, napkinset, line width=2.2pt] ({x0:.3f}, {y:.2f}) -- "
                           f"({x1:.3f}, {y:.2f});")
            for b, x in ((p.lo, x0), (p.hi, x1)) if p.lo is not p.hi else ((p.lo, x0),):
                if not b.finite:
                    continue
                if rows:
                    out.append(f"\\draw[napkinhelper, dotted] ({x:.3f}, {y:.2f}) -- ({x:.3f}, 0);")
                fill = "napkinset" if b.closed else "white"
                out.append(f"\\filldraw[fill={fill}, draw=napkinset, line width=1pt] "
                           f"({x:.3f}, {y:.2f}) circle (2.4pt);")
        label = s.label if s.label is not None else (expr.name_tex(s.name) if rows else None)
        if label is not None and rows:
            out.append(f"\\node[left, text=napkinset] at (-0.3, {y:.2f}) {{${label}$}};")
        elif label is not None:  # on the axis: above the set, by its first finite bound
            first = s.pieces[0]
            end, side = (first.lo, "west") if first.lo.finite else (first.hi, "east")
            shift = 0.25 if side == "west" else -0.25
            out.append(f"\\node[anchor=south {side}, text=napkinset] at "
                       f"({line.x(end.value) + shift:.3f}, 0.12) {{${label}$}};")
        out.append("\\end{scope}")
        return out
