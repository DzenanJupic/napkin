"""filter: digital filter structures computed from H(z) or its coefficients, and
the same structures in continuous time from H(s) (`time: continuous`).

H(z) = (b0 + b1 z⁻¹ + … + bN z⁻ᴺ) / (1 + a1 z⁻¹ + … + aN z⁻ᴺ), given as `H`
or as the lists `b` and `a`. The structure is drawn in block style: adders,
gains (triangles labelled with the coefficient, −a_k on feedback) and z⁻¹
boxes. A zero coefficient has no gain, an adder with one input none.

- FIR (`a` absent or [1]): the tapped delay line, `direct` or `transposed`,
  laid out horizontally.
- IIR: `direct2` (canonical, one delay column, the default), `direct1` (a
  delay column for x and one for y) and `transposed` (direct form II
  transposed), laid out vertically, one row per delay.

Every adder knows what it sums, so a click gives its output as an equation;
the output gives the difference equation.

In continuous time the z⁻¹ boxes become integrators 1/s, H(s) is read in s⁻¹
the way H(z) is read in z⁻¹, signals are x(t), and the output gives the
differential equation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import expr, tf
from ..blocks import SpecError
from ..theme import Theme
from .base import Component, Info, Rendered

MAX_ORDER = 8
ROW = 1.5  # cm between the rows of a vertical structure
COL = 2.0  # cm between the taps of a horizontal (FIR) structure
SIDE = 2.6  # cm from a delay column to its adder column
LEAD = 1.1  # cm of an input or output wire
ADDER = 0.17  # adder radius
DELAY = (0.38, 0.27)  # half width, half height of a z⁻¹ box
GAIN = (0.24, 0.2)  # half length, half width of a gain triangle
FORMS = {"fir": ("direct", "transposed"), "iir": ("direct2", "direct1", "transposed")}
TIMES = ("discrete", "continuous")


@dataclass(frozen=True)
class Time:
    """Discrete time (z⁻¹ delays, x[n]) or continuous time (1/s integrators, x(t))."""

    continuous: bool = False

    @property
    def var(self) -> str:
        return "s" if self.continuous else "z"

    @property
    def block(self) -> str:
        return "integrator" if self.continuous else "delay"

    @property
    def block_tex(self) -> str:
        return r"\frac{1}{s}" if self.continuous else "z^{-1}"

    def label(self, name: str) -> str:
        """A terminal's TeX label."""
        return f"{name}(t)" if self.continuous else f"{name}[n]"

    def signal(self, name: str, k: int) -> str:
        """The signal after k blocks: name[n-k], or the k-fold integral of name(t)."""
        if self.continuous:
            return f"{name}(t)" if k == 0 else f"∫{name}(t)" if k == 1 else f"∫^{k} {name}(t)"
        return f"{name}[n]" if k == 0 else f"{name}[n-{k}]"

    def derivative(self, name: str, m: int) -> str:
        return name + "'" * m + "(t)" if m <= 3 else f"{name}^({m})(t)"


# -- coefficients ------------------------------------------------------------------


@dataclass
class Coefficients:
    b: list[Any]  # SymPy, b[k] multiplies z⁻ᵏ in the numerator
    a: list[Any]  # a[0] = 1

    @property
    def order(self) -> int:
        return max(len(self.b), len(self.a)) - 1

    @property
    def fir(self) -> bool:
        return all(c == 0 for c in self.a[1:])


def _value(src: Any, path: str) -> Any:
    try:
        tree = expr.parse(src)
    except expr.ExprError as e:
        raise SpecError(str(e), path) from None
    sp = tf._sympy()
    symbols = {n: sp.Symbol(n) for n in tree.names if n not in expr.CONSTANTS}
    return tf.to_sympy(tree.root, symbols, path)


def _trim(cs: list[Any]) -> list[Any]:
    while len(cs) > 1 and cs[-1] == 0:
        cs = cs[:-1]
    return cs


def coefficients(spec: dict[str, Any], time: Time = Time()) -> Coefficients:
    sp = tf._sympy()
    v = time.var
    if "H" in spec:
        if "b" in spec or "a" in spec:
            raise SpecError("give `H` or `b` and `a`, not both", "H")
        h = _value(spec["H"], "H")
        z, q = sp.Symbol(v), sp.Symbol("q")
        if not h.has(z):
            raise SpecError(f"H does not depend on {v}: write it in {v} ({v}^-1 for "
                            f"{'an' if time.continuous else 'a'} {time.block})", "H")
        num, den = sp.fraction(sp.cancel(sp.together(h.subs(z, 1 / q))))
        try:
            b = [sp.expand(c) for c in reversed(sp.Poly(num, q).all_coeffs())]
            a = [sp.expand(c) for c in reversed(sp.Poly(den, q).all_coeffs())]
        except sp.PolynomialError:
            raise SpecError(f"H must be a ratio of polynomials in {v}", "H") from None
        if a[0] == 0:
            raise SpecError(f"H is not {'proper' if time.continuous else 'causal'}: the "
                            f"denominator needs a {v}^0 term after writing it in {v}^-1", "H")
        b, a = [sp.simplify(c / a[0]) for c in b], [sp.simplify(c / a[0]) for c in a]
    elif "b" in spec:
        b = [_value(c, f"b[{k}]") for k, c in enumerate(spec["b"])]
        a = [_value(c, f"a[{k}]") for k, c in enumerate(spec.get("a", [1]))]
        if a[0] != 1:
            if a[0].free_symbols or a[0] == 0:
                raise SpecError("a[0] must be 1: divide b and a by it", "a[0]")
            b, a = [_divided(c, a[0]) for c in b], [_divided(c, a[0]) for c in a]
    else:
        raise SpecError(f"give `H` (in {v}) or the coefficients `b` and `a`")
    out = Coefficients(_trim([_clean(c) for c in b]), _trim([_clean(c) for c in a]))
    if out.order == 0:
        raise SpecError("H is a constant gain: there is no structure to draw", "H" if "H" in spec
                        else "b")
    if out.order > MAX_ORDER:
        raise SpecError(f"order {out.order}: at most {MAX_ORDER} {time.block}s fit; split H "
                        "into second-order sections", "H" if "H" in spec else "b")
    return out


def _sum_text(terms: list[tuple[Any, str]]) -> str:
    """`0.5*x[n] - a1*y[n-1]` from (coefficient, signal) pairs; an empty signal is
    a constant term."""
    out = ""
    for k, (c, sig) in enumerate(terms):
        negative = c.could_extract_minus_sign()
        mag = -c if negative else c
        body = sig if sig and mag == 1 else _coeff_text(mag) + (f"*{sig}" if sig else "")
        if k == 0:
            out = ("-" if negative else "") + body
        else:
            out += (" - " if negative else " + ") + body
    return out or "0"


def _gain_info(name: str, c: Any, signal: str, feedback: bool = False) -> str:
    """`b1 = 0.5: weights x[n-1]`; a symbolic coefficient named like its gain is not
    repeated."""
    plain = c == tf._sympy().Symbol(name)
    head = name if plain else f"{name} = {_coeff_text(c)}"
    if not feedback:
        return f"{head}: weights {signal}"
    return f"{head}: feedback gain {f'-{name}' if plain else _coeff_text(-c)} on {signal}"


def _clean(c: Any) -> Any:
    """A float coefficient as the number it is meant to be (cancel leaves 0.999…)."""
    if not c.is_Float:
        return c
    v = float(c)
    sp = tf._sympy()
    return sp.Integer(round(v)) if abs(v - round(v)) < 1e-9 else sp.Float(f"{v:.10g}")


def _divided(c: Any, a0: Any) -> Any:
    """A coefficient over a numeric a0, as a decimal when it does not come out whole."""
    q = c / a0
    return tf._sympy().Float(q) if q.is_Rational and not q.is_Integer else q


def _coeff_text(c: Any) -> str:
    if c.is_Rational and not c.is_Integer:
        return f"{c.p}/{c.q}"
    text = tf.to_expr(c)
    return f"({text})" if c.is_Add else text


# -- drawing -----------------------------------------------------------------------


@dataclass
class Part:
    id: str
    lines: list[str]
    info: str


@dataclass
class Sketch:
    """TikZ for a structure: parts with ids (gains, delays, adders, x and y)
    over plain wires."""

    theme: Theme
    block: str = "z^{-1}"  # the TeX in a delay box
    parts: list[Part] = field(default_factory=list)
    wires: list[str] = field(default_factory=list)

    def tex_of(self, c: Any) -> str:
        return expr.to_tex(expr.parse(tf.to_expr(c)), self.theme.decimal)

    def adder(self, pid: str, x: float, y: float, info: str) -> None:
        r, p = ADDER, ADDER * 0.6
        self.parts.append(Part(pid, [
            f"\\draw[fill=white] {_pt(x, y)} circle ({r});",
            f"\\draw {_pt(x - p, y)} -- {_pt(x + p, y)} {_pt(x, y - p)} -- {_pt(x, y + p)};"],
            info))

    def delay(self, pid: str, x: float, y: float, info: str) -> None:
        w, h = DELAY
        self.parts.append(Part(pid, [
            f"\\draw[fill=white] {_pt(x - w, y - h)} rectangle {_pt(x + w, y + h)};",
            f"\\node[font=\\small] at {_pt(x, y)} {{${self.block}$}};"], info))

    def gain(self, pid: str, x: float, y: float, d: tuple[int, int], c: Any, info: str) -> None:
        """A triangle pointing along d, its coefficient beside it."""
        (hl, hw), (dx, dy) = GAIN, d
        tip = (x + dx * hl, y + dy * hl)
        base = [(x - dx * hl - dy * hw, y - dy * hl + dx * hw),
                (x - dx * hl + dy * hw, y - dy * hl - dx * hw)]
        where = "above" if dy == 0 else "right"
        at = _pt(x, y + hw) if dy == 0 else _pt(x + hw, y)
        self.parts.append(Part(pid, [
            f"\\draw[fill=white] {_pt(*tip)} -- {_pt(*base[0])} -- {_pt(*base[1])} -- cycle;",
            f"\\node[{where}, inner sep=1.5pt, font=\\small] at {at} {{${self.tex_of(c)}$}};"],
            info))

    def wire(self, *points: tuple[float, float], arrow: bool = True) -> None:
        style = "[-{Stealth[length=1.6mm]}]" if arrow else ""
        self.wires.append(f"\\draw{style} " + " -- ".join(_pt(*p) for p in points) + ";")

    def dot(self, x: float, y: float) -> None:
        self.wires.append(f"\\fill {_pt(x, y)} circle (1.5pt);")

    def terminal(self, pid: str, points: list[tuple[float, float]], label: str, side: str,
                 info: str, arrow: bool = True) -> None:
        style = "[-{Stealth[length=1.6mm]}]" if arrow else ""
        first, *rest = points
        path = " -- ".join(_pt(*p) for p in rest)
        start = f"{_pt(*first)} node[{side}] {{${label}$}}" if side == "left" else _pt(*first)
        end = f" node[{side}] {{${label}$}}" if side == "right" else ""
        self.parts.append(Part(pid, [f"\\draw{style} {start} -- {path}{end};"], info))

    def tex(self) -> str:
        out = ["\\begin{tikzpicture}", *self.wires]
        for p in self.parts:
            out += [f"\\begin{{scope}}[napkin id={p.id}]", *p.lines, "\\end{scope}"]
        out.append("\\end{tikzpicture}")
        return "\n".join(out)


def _pt(x: float, y: float) -> str:
    return f"({x:.3f},{y:.3f})"


def _edge(x: float, y: float, side: str, size: tuple[float, float] | float) -> tuple[float, float]:
    """The point on a part's outline facing `side` (n, s, e, w)."""
    w, h = (size, size) if isinstance(size, float) else size
    return {"n": (x, y + h), "s": (x, y - h), "e": (x + w, y), "w": (x - w, y)}[side]


# -- structures --------------------------------------------------------------------


class Structure:
    def __init__(self, spec: dict[str, Any], theme: Theme):
        time = spec.get("time", TIMES[0])
        if time not in TIMES:
            raise SpecError("time is discrete or continuous", "time")
        self.time = Time(time == "continuous")
        self.c = coefficients(spec, self.time)
        kind = "fir" if self.c.fir else "iir"
        self.form = spec.get("form", FORMS[kind][0])
        if self.form not in FORMS[kind]:
            *first, last = FORMS[kind]
            raise SpecError(f"an {kind.upper()} filter takes form {', '.join(first)} or {last}",
                            "form")
        self.x = spec.get("input", "x")
        self.y = spec.get("output", "y")
        if self.x == self.y:
            raise SpecError("input and output need different names", "output")
        self.sketch = Sketch(theme, self.time.block_tex)
        self.adders = 0
        n = self.c.order
        self.b = [self.c.b[k] if k < len(self.c.b) else 0 for k in range(n + 1)]
        self.a = [self.c.a[k] if k < len(self.c.a) else 0 for k in range(n + 1)]
        {("fir", "direct"): self._fir, ("fir", "transposed"): self._fir_transposed,
         ("iir", "direct2"): self._direct2, ("iir", "direct1"): self._direct1,
         ("iir", "transposed"): self._transposed}[kind, self.form]()

    # -- shared pieces --------------------------------------------------------------

    def _next_adder(self) -> str:
        self.adders += 1
        return f"s{self.adders}"

    def _signal(self, name: str, k: int) -> str:
        return self.time.signal(name, k)

    def _block_info(self, name: str, k: int) -> str:
        return f"{self.time.block}: {self._signal(name, k - 1)} → {self._signal(name, k)}"

    def difference_equation(self) -> str:
        """y[n] = Σ b_k x[n-k] − Σ a_k y[n-k]; in continuous time the differential
        equation y⁽ᴺ⁾ = Σ b_k x⁽ᴺ⁻ᵏ⁾ − Σ a_k y⁽ᴺ⁻ᵏ⁾ that H(s) multiplied by sᴺ gives."""
        n = self.c.order
        sig = ((lambda name, k: self.time.derivative(name, n - k)) if self.time.continuous
               else self._signal)
        terms = [(c, sig(self.x, k)) for k, c in enumerate(self.b) if c != 0]
        terms += [(-c, sig(self.y, k)) for k, c in enumerate(self.a) if k and c != 0]
        return f"{sig(self.y, 0)} = {_sum_text(terms)}"

    def h_text(self) -> str:
        v = self.time.var

        def poly(cs: list[Any]) -> str:
            return _sum_text([(c, f"{v}^-{k}" if k else "") for k, c in enumerate(cs) if c != 0])

        num, den = poly(self.b), poly(self.a)
        return num if den == "1" else f"({num})/({den})"

    def _io_info(self) -> tuple[str, str]:
        return (f"input {self._signal(self.x, 0)}",
                f"output {self.difference_equation()}; H({self.time.var}) = {self.h_text()}")

    # -- FIR ------------------------------------------------------------------------

    def _fir(self) -> None:
        """x along the top through the delays, taps down through b_k, sums along the
        bottom to y."""
        s, n, x = self.sketch, self.c.order, self.x
        y_tap, y_sum = -1.0, -2.0
        nodes = [(k * COL, 0.0) for k in range(n + 1)]
        s.terminal(x, [(-LEAD, 0.0), nodes[0]], self.time.label(x), "left",
                   self._io_info()[0], arrow=False)
        for k in range(1, n + 1):
            dx = (k - 0.5) * COL
            s.wire(nodes[k - 1], _edge(dx, 0.0, "w", DELAY))
            s.delay(f"d{k}", dx, 0.0, self._block_info(x, k))
            s.wire(_edge(dx, 0.0, "e", DELAY), nodes[k], arrow=False)
        taps = [k for k in range(n + 1) if self.b[k] != 0]
        for k in taps:
            gx = k * COL
            if k < n:
                s.dot(gx, 0.0)
            s.wire((gx, 0.0), (gx, y_tap + GAIN[0]))
            s.gain(f"b{k}", gx, y_tap, (0, -1), self.b[k],
                   _gain_info(f"b{k}", self.b[k], self._signal(x, k)))
        sums = {k: [(self.b[k], self._signal(x, k))] for k in taps}
        head = self._row_chain(taps, lambda k: (k * COL, y_tap - GAIN[0]), y_sum, sums,
                               self._signal(self.y, 0))
        s.terminal(self.y, [head, (n * COL + LEAD, y_sum)], self.time.label(self.y), "right",
                   self._io_info()[1])

    def _row_chain(self, cols: list[int], at: Any, y: float,
                   sums: dict[int, list[tuple[Any, str]]], name: str) -> tuple[float, float]:
        """Adders along a row, left to right: the leftmost input turns the corner."""
        s = self.sketch
        terms: list[tuple[Any, str]] = []
        prev: tuple[float, float] | None = None
        for i, k in enumerate(cols):
            px = k * COL
            terms = terms + sums[k]
            if i == 0:
                s.wire(at(k), (px, y), arrow=False)
                prev = (px, y)
                continue
            sid = self._next_adder()
            partial = name if i == len(cols) - 1 else "partial sum"
            s.adder(sid, px, y, f"adder: {partial} = {_sum_text(terms)}")
            assert prev is not None
            s.wire(prev, _edge(px, y, "w", ADDER))
            s.wire(at(k), _edge(px, y, "n", ADDER))
            prev = _edge(px, y, "e", ADDER)
        assert prev is not None
        return prev

    def _fir_transposed(self) -> None:
        """x along the top, taps down through b_N … b_0, delays between the adders
        along the bottom."""
        s, n, x = self.sketch, self.c.order, self.x
        y_tap, y_sum = -1.0, -2.0
        s.terminal(x, [(-LEAD, 0.0), (n * COL, 0.0)], self.time.label(x), "left", self._io_info()[0],
                   arrow=False)
        prev: tuple[float, float] | None = None
        for col in range(n + 1):
            k = n - col  # the coefficient in this column
            gx = col * COL
            terms = ([(self.b[k], self._signal(x, 0))] if self.b[k] != 0 else []) + (
                [(_one(), self._signal(f"v{k + 1}", 1))] if col else [])
            if self.b[k] != 0:
                if col < n:
                    s.dot(gx, 0.0)
                s.wire((gx, 0.0), (gx, y_tap + GAIN[0]))
                s.gain(f"b{k}", gx, y_tap, (0, -1), self.b[k],
                       _gain_info(f"b{k}", self.b[k], self._signal(x, 0)))
            name = self._signal(self.y, 0) if k == 0 else self._signal(f"v{k}", 0)
            if col and self.b[k] != 0:
                sid = self._next_adder()
                s.adder(sid, gx, y_sum, f"adder: {name} = {_sum_text(terms)}")
                assert prev is not None
                s.wire(prev, _edge(gx, y_sum, "w", ADDER))
                s.wire((gx, y_tap - GAIN[0]), _edge(gx, y_sum, "n", ADDER))
                out = _edge(gx, y_sum, "e", ADDER)
            elif col:
                assert prev is not None
                s.wire(prev, (gx, y_sum), arrow=False)
                out = (gx, y_sum)
            else:
                s.wire((gx, y_tap - GAIN[0]), (gx, y_sum), arrow=False)
                out = (gx, y_sum)
            if col < n:
                dx = (col + 0.5) * COL
                s.wire(out, _edge(dx, y_sum, "w", DELAY))
                s.delay(f"d{k}", dx, y_sum, self._block_info(f"v{k}", 1))
                prev = _edge(dx, y_sum, "e", DELAY)
            else:
                prev = out
        assert prev is not None
        s.terminal(self.y, [prev, (n * COL + LEAD, y_sum)], self.time.label(self.y), "right",
                   self._io_info()[1])

    # -- IIR ------------------------------------------------------------------------

    def _delay_column(self, cx: float, name: str, ids: str) -> None:
        """Nodes name[n-k] down a column at cx, a z⁻¹ (or 1/s) between each."""
        s, n = self.sketch, self.c.order
        for k in range(1, n + 1):
            yd = -(k - 0.5) * ROW
            s.wire((cx, -(k - 1) * ROW), _edge(cx, yd, "n", DELAY))
            s.delay(f"{ids}{k}", cx, yd, self._block_info(name, k))
            s.wire(_edge(cx, yd, "s", DELAY), (cx, -k * ROW), arrow=False)

    def _taps(self, cx: float, gx: float, rows: list[int], coeffs: list[Any], key: str,
              signal: str, negate: bool, end: int) -> None:
        """Gains from a column at cx (down to row `end`), centred at gx, pointing away."""
        s = self.sketch
        d = 1 if gx > cx else -1
        for k in rows:
            yk = -k * ROW
            if k < end:
                s.dot(cx, yk)
            c = -coeffs[k] if negate else coeffs[k]
            s.wire((cx, yk), (gx - d * GAIN[0], yk), arrow=False)
            s.gain(f"{key}{k}", gx, yk, (d, 0), c,
                   _gain_info(f"{key}{k}", coeffs[k], self._signal(signal, k), feedback=negate))

    def _column_chain(self, rows: list[int], gx: float, ax: float, gain_side: int,
                      sums: dict[int, list[tuple[Any, str]]], name: str) -> Top:
        """Adders up a column at ax collecting gains centred at gx (`gain_side` 1: to
        the left of the column, pointing right): the lowest gain turns the corner,
        every row above it with a gain has an adder."""
        s = self.sketch
        order = sorted(rows, reverse=True)  # bottom up
        terms: list[tuple[Any, str]] = []
        top = Top(ax, 0.0, False)
        into = "w" if gain_side > 0 else "e"  # the side the gain arrives at
        for i, k in enumerate(order):
            yk = -k * ROW
            tip = (gx + gain_side * GAIN[0], yk)
            terms = sums[k] + terms
            if i == 0:
                s.wire(tip, (ax, yk), arrow=False)
                top = Top(ax, yk, False)
                continue
            sid = self._next_adder()
            label = name if i == len(order) - 1 else "partial sum"
            s.adder(sid, ax, yk, f"adder: {label} = {_sum_text(terms)}")
            s.wire(_exit(top, "n"), _edge(ax, yk, "s", ADDER))
            s.wire(tip, _edge(ax, yk, into, ADDER))
            top = Top(ax, yk, True)
        return top

    def _direct2(self) -> None:
        s, n, x, y = self.sketch, self.c.order, self.x, self.y
        self._delay_column(0.0, "w", "d")
        fb = [k for k in range(1, n + 1) if self.a[k] != 0]
        ff = [k for k in range(n + 1) if self.b[k] != 0]
        self._taps(0.0, -SIDE / 2, fb, self.a, "a", "w", negate=True, end=n)
        self._taps(0.0, SIDE / 2, ff, self.b, "b", "w", negate=False, end=n)
        # Left: x and the feedback sum into the top adder, which makes w[n].
        sums = {k: [(-self.a[k], self._signal("w", k))] for k in fb}
        top = self._column_chain(fb, -SIDE / 2, -SIDE, -1, sums, "partial sum")
        sid = self._next_adder()
        total = [(_one(), self._signal(x, 0))] + [(-self.a[k], self._signal("w", k)) for k in fb]
        s.adder(sid, -SIDE, 0.0, f"adder: {self._signal('w', 0)} = {_sum_text(total)}")
        s.wire(_exit(top, "n"), _edge(-SIDE, 0.0, "s", ADDER))
        s.wire(_edge(-SIDE, 0.0, "e", ADDER), (0.0, 0.0), arrow=False)
        s.terminal(x, [(-SIDE - LEAD, 0.0), _edge(-SIDE, 0.0, "w", ADDER)], self.time.label(x), "left",
                   self._io_info()[0])
        # Right: the weighted taps sum to y, which leaves at the top row.
        sums = {k: [(self.b[k], self._signal("w", k))] for k in ff}
        top = self._column_chain(ff, SIDE / 2, SIDE, 1, sums, self._signal(y, 0))
        s.terminal(y, [*_to_row0(top, "e"), (SIDE + LEAD, 0.0)], self.time.label(y), "right",
                   self._io_info()[1])

    def _direct1(self) -> None:
        """Delays for x on the left, for y on the right; b gains into one adder
        column, -a gains into another, the b sum into the top of the a column."""
        s, n, x, y = self.sketch, self.c.order, self.x, self.y
        cx, bx, ax, cy = 0.0, SIDE, SIDE + 1.0, 2 * SIDE + 1.0
        self._delay_column(cx, x, "dx")
        self._delay_column(cy, y, "dy")
        ff = [k for k in range(n + 1) if self.b[k] != 0]
        fb = [k for k in range(1, n + 1) if self.a[k] != 0]
        self._taps(cx, cx + SIDE / 2, ff, self.b, "b", x, negate=False, end=n)
        self._taps(cy, cy - SIDE / 2, fb, self.a, "a", y, negate=True, end=n)
        s.terminal(x, [(cx - LEAD, 0.0), (cx, 0.0)], self.time.label(x), "left", self._io_info()[0],
                   arrow=False)
        sums = {k: [(self.b[k], self._signal(x, k))] for k in ff}
        btop = self._column_chain(ff, cx + SIDE / 2, bx, 1, sums, "partial sum")
        sums = {k: [(-self.a[k], self._signal(y, k))] for k in fb}
        atop = self._column_chain(fb, cy - SIDE / 2, ax, -1, sums, "partial sum")
        sid = self._next_adder()
        total = [(self.b[k], self._signal(x, k)) for k in ff] + \
            [(-self.a[k], self._signal(y, k)) for k in fb]
        s.adder(sid, ax, 0.0, f"adder: {self._signal(y, 0)} = {_sum_text(total)}")
        s.wire(*_to_row0(btop, "e"), _edge(ax, 0.0, "w", ADDER))
        s.wire(_exit(atop, "n"), _edge(ax, 0.0, "s", ADDER))
        s.terminal(y, [_edge(ax, 0.0, "e", ADDER), (cy + LEAD, 0.0)], self.time.label(y), "right",
                   self._io_info()[1])
        s.dot(cy, 0.0)

    def _transposed(self) -> None:
        """x down the left, y down the right, a column of adders between with z⁻¹
        going up: v_k[n] = b_k x[n] − a_k y[n] + v_{k+1}[n−1]."""
        s, n, x, y = self.sketch, self.c.order, self.x, self.y
        lx, rx = -SIDE, SIDE
        ff = [k for k in range(n + 1) if self.b[k] != 0]
        fb = [k for k in range(1, n + 1) if self.a[k] != 0]
        s.terminal(x, [(lx - LEAD, 0.0), (lx, 0.0), (lx, -max(ff) * ROW)], self.time.label(x), "left",
                   self._io_info()[0], arrow=False)
        self._taps(lx, lx / 2, ff, self.b, "b", x, negate=False, end=max(ff))
        self._taps(rx, rx / 2, fb, self.a, "a", y, negate=True, end=max(fb))
        below: tuple[float, float] | None = None  # the delay's output into this row
        for k in range(n, -1, -1):
            yk = -k * ROW
            ins = []
            if k in ff:
                ins.append(("w", (lx / 2 + GAIN[0], yk), (self.b[k], self._signal(x, 0))))
            if k in fb:
                ins.append(("e", (rx / 2 - GAIN[0], yk), (-self.a[k], self._signal(y, 0))))
            if below is not None:
                ins.append(("s", below, (_one(), self._signal(f"v{k + 1}", 1))))
            name = self._signal(y, 0) if k == 0 else self._signal(f"v{k}", 0)
            if len(ins) > 1:
                sid = self._next_adder()
                s.adder(sid, 0.0, yk, f"adder: {name} = {_sum_text([t for *_, t in ins])}")
                for side, start, _ in ins:
                    s.wire(start, _edge(0.0, yk, side, ADDER))
                out = _edge(0.0, yk, "n", ADDER) if k else _edge(0.0, yk, "e", ADDER)
            elif ins:
                side, start, _ = ins[0]
                s.wire(start, (0.0, yk), arrow=False)
                out = (0.0, yk)
            else:
                out = (0.0, yk)
            if k:
                yd = -(k - 0.5) * ROW
                s.wire(out, _edge(0.0, yd, "s", DELAY))
                s.delay(f"d{k}", 0.0, yd, self._block_info(f"v{k}", 1))
                below = _edge(0.0, yd, "n", DELAY)
            else:
                s.terminal(y, [out, (rx + LEAD, 0.0)], self.time.label(y), "right", self._io_info()[1])
        s.dot(rx, 0.0)
        s.wire((rx, 0.0), (rx, -max(fb, default=0) * ROW), arrow=False)

    # -- what the user sees ---------------------------------------------------------

    def info(self) -> dict[str, Info]:
        return {p.id: Info(p.id, p.info) for p in self.sketch.parts}

    def tex(self) -> str:
        return self.sketch.tex()


@dataclass
class Top:
    """The top of an adder column: an adder, or the corner of its only gain."""

    x: float
    y: float
    adder: bool


def _exit(top: Top, side: str) -> tuple[float, float]:
    return _edge(top.x, top.y, side, ADDER) if top.adder else (top.x, top.y)


def _to_row0(top: Top, side: str) -> list[tuple[float, float]]:
    """From a column's top to row 0, leaving there towards `side`."""
    if abs(top.y) < 1e-9:
        return [_exit(top, side)]
    return [_exit(top, "n"), (top.x, 0.0)]


def _one() -> Any:
    return tf._sympy().Integer(1)


class Filter(Component):
    kind = "filter"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Structure(spec, Theme())
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=Structure(spec, theme).info(), svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Structure(spec, theme).tex()
