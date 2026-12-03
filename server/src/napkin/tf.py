"""Transfer functions: H(s) or H(z) written in napkin's expression syntax.

SymPy splits H into factors so that the frequency response comes out as
real expressions in ω, which the browser evaluates as sliders move:

    |H| in dB = Σ k·10·log10(Re² + Im²)      phase in ° = Σ k·atan2(Im, Re)

A factor of degree ≤ 2 in s has a continuous phase over ω > 0, so the sum
needs no unwrapping. A higher-degree polynomial is split into first- and
second-order factors numerically when its coefficients are numbers, and
refused otherwise. `exp(-s*T)` is a delay: magnitude 1, phase -ωT.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from typing import Any

import numpy as np

from . import expr
from .blocks import SpecError

LAPLACE, DISCRETE = "s", "z"
OMEGA = "w"  # the frequency variable in generated expressions (rad/s)


@cache
def _sympy() -> Any:
    import sympy

    return sympy


def to_sympy(node: expr.Node, symbols: dict[str, Any], path: str) -> Any:
    """An expression AST as SymPy, refusing what has no place in H."""
    sp = _sympy()
    if isinstance(node, expr.Num):
        v = node.value
        return sp.Integer(int(v)) if v == int(v) and abs(v) < 1e15 else sp.Float(v, 15)
    if isinstance(node, expr.Name):
        if node.name in symbols:
            return symbols[node.name]
        if node.name in expr.CONSTANTS:
            return {"pi": sp.pi, "e": sp.E}[node.name]
        raise SpecError(f"unknown name `{node.name}` in H (known: {', '.join(symbols)})", path)
    if isinstance(node, expr.Unary) and node.op in "+-":
        arg = to_sympy(node.arg, symbols, path)
        return -arg if node.op == "-" else arg
    if isinstance(node, expr.Binary) and node.op in ("+", "-", "*", "/", "^"):
        a, b = to_sympy(node.left, symbols, path), to_sympy(node.right, symbols, path)
        return {"+": a + b, "-": a - b, "*": a * b, "/": a / b, "^": a ** b}[node.op]
    if isinstance(node, expr.Call) and node.name in ("exp", "sqrt") and len(node.args) == 1:
        arg = to_sympy(node.args[0], symbols, path)
        return sp.exp(arg) if node.name == "exp" else sp.sqrt(arg)
    raise SpecError("H may only use + - * / ^, numbers, params, exp (delays) and sqrt "
                    f"(column {node.pos + 1})", path)


def _printer() -> Any:
    from sympy.printing.str import StrPrinter

    class Printer(StrPrinter):
        """SymPy -> napkin expression syntax (`^`, `sqrt`, `atan2`, `pi`, `e`)."""

        def _print_Pow(self, e: Any) -> str:
            sp = _sympy()
            if e.exp == sp.Rational(1, 2):
                return f"sqrt({self._print(e.base)})"
            if e.exp == -1:
                return f"1/{self.parenthesize(e.base, 100)}"
            if e.exp.is_Integer and e.exp < 0:
                return f"1/{self.parenthesize(e.base, 100)}^{-e.exp}"
            return f"{self.parenthesize(e.base, 100)}^{self.parenthesize(e.exp, 100)}"

        def _print_Float(self, e: Any) -> str:
            return f"{float(e):.12g}"

        def _print_Rational(self, e: Any) -> str:
            return f"({e.p}/{e.q})"

        def _print_Exp1(self, e: Any) -> str:
            return "e"

        def _print_Pi(self, e: Any) -> str:
            return "pi"

        def _print_Abs(self, e: Any) -> str:
            return f"abs({self._print(e.args[0])})"

    return Printer()


def to_expr(e: Any) -> str:
    return _printer().doprint(e)


@dataclass
class Factor:
    """H's factor `base^power`: a constant, a polynomial in s or a delay."""

    base: Any
    power: int


@dataclass
class TransferFunction:
    src: str
    var: str  # s or z
    h: Any  # SymPy expression
    params: list[str]
    factors: list[Factor]

    def numeric(self, env: dict[str, float]) -> Any:
        """H with the params' values, as a NumPy function of the complex variable."""
        sp = _sympy()
        h = self.h.subs({sp.Symbol(n, real=True): v for n, v in env.items() if n in self.params})
        return sp.lambdify(sp.Symbol(self.var), h, "numpy")

    def roots(self, env: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
        """(zeros, poles) at the params' values, each repeated by its multiplicity.
        Factor by factor, so a power's roots repeat exactly."""
        sp = _sympy()
        x = sp.Symbol(self.var)
        values = {sp.Symbol(n, real=True): v for n, v in env.items() if n in self.params}
        zeros: list[complex] = []
        poles: list[complex] = []
        for f in self.factors:
            if not f.base.has(x) or isinstance(f.base, sp.exp):
                continue
            coeffs = [complex(c) for c in sp.Poly(f.base.subs(values), x).all_coeffs()]
            (zeros if f.power > 0 else poles).extend(list(np.roots(coeffs)) * abs(f.power))
        return np.array(zeros, dtype=complex), np.array(poles, dtype=complex)

    def rational(self, env: dict[str, float], path: str = "H") -> tuple[np.ndarray, np.ndarray]:
        """(numerator, denominator) coefficients, highest power first, at the params'
        values; the constant gain goes into the numerator. Delays have none."""
        sp = _sympy()
        x = sp.Symbol(self.var)
        values = {sp.Symbol(n, real=True): v for n, v in env.items() if n in self.params}
        num, den = np.array([1.0]), np.array([1.0])
        for f in self.factors:
            if isinstance(f.base, sp.exp):
                raise SpecError("needs a rational H, without a delay exp(-s*T)", path)
            if f.base.has(x):
                coeffs = np.array([float(c) for c in sp.Poly(f.base.subs(values), x).all_coeffs()])
            else:
                coeffs = np.array([float(f.base.subs(values))])
            for _ in range(abs(f.power)):
                if f.power > 0:
                    num = np.polymul(num, coeffs)
                else:
                    den = np.polymul(den, coeffs)
        return num, den

    def response(self, axis: str = OMEGA, hertz: bool = False) -> tuple[str, str]:
        """(magnitude in dB, phase in degrees) as expressions in `axis` and the
        params, for s = jω; ω = 2π·axis when `hertz`. Only for H(s)."""
        sp = _sympy()
        s, x = sp.Symbol(LAPLACE), sp.Symbol(axis, positive=True)
        w = 2 * sp.pi * x if hertz else x
        mag, phase = [], []
        for f in self.factors:
            k = f.power
            if isinstance(f.base, sp.exp):  # a delay exp(g(s)): |·| = exp(Re g), arg = Im g
                re, im = sp.expand(f.base.args[0].subs(s, sp.I * w)).as_real_imag()
                if re != 0:
                    mag.append(_term(k * 20 / math.log(10), f"({to_expr(re)})"))
                phase.append(_term(k, f"({to_expr(im)})*180/pi"))
                continue
            re, im = sp.expand(f.base.subs(s, sp.I * w)).as_real_imag()
            re, im = sp.simplify(re), sp.simplify(im)
            if im == 0:  # a real gain: 0° or 180°
                if not (re.is_number and abs(re) == 1):
                    mag.append(_term(20 * k, f"log10(abs({to_expr(re)}))"))
                if not re.is_nonnegative:
                    phase.append(_term(180 * k, "1") if re.is_number
                                 else _term(k, f"atan2(0, {to_expr(re)})*180/pi"))
                continue
            mag.append(_term(10 * k, f"log10(({to_expr(re)})^2 + ({to_expr(im)})^2)"))
            phase.append(_term(k, f"atan2({to_expr(im)}, {to_expr(re)})*180/pi"))
        return _sum(mag), _sum(phase)


def _term(k: float, body: str) -> str:
    """`k*body`, written without a factor of ±1."""
    k = int(k) if float(k).is_integer() else k
    if body == "1":
        return f"{k:.12g}"
    return body if k == 1 else f"-{body}" if k == -1 else f"{k:.12g}*{body}"


def _sum(terms: list[str]) -> str:
    return " + ".join(terms).replace("+ -", "- ") if terms else "0"


def _split_numeric(poly: Any, x: Any, power: int) -> list[Factor]:
    """A polynomial with number coefficients as real first- and second-order factors."""
    sp = _sympy()
    coeffs = [float(c) for c in sp.Poly(poly, x).all_coeffs()]
    roots = np.roots(coeffs)
    out = [Factor(sp.Float(coeffs[0], 15), power)]
    done = np.zeros(len(roots), bool)
    for i, r in enumerate(roots):
        if done[i]:
            continue
        done[i] = True
        if abs(r.imag) < 1e-9 * max(1.0, abs(r)):
            out.append(Factor(x - sp.Float(r.real, 15), power))
            continue
        j = next(j for j in range(len(roots)) if not done[j]
                 and abs(roots[j] - r.conjugate()) < 1e-6 * max(1.0, abs(r)))
        done[j] = True
        out.append(Factor(x ** 2 - sp.Float(2 * r.real, 15) * x + sp.Float(abs(r) ** 2, 15),
                          power))
    return out


def _factor(f: Any, sign: int, x: Any, path: str) -> list[Factor]:
    """One factor of H's numerator (sign 1) or denominator (sign -1)."""
    sp = _sympy()
    base, power = (f.base, f.exp) if isinstance(f, sp.Pow) else (f, sp.Integer(1))
    if not base.has(x):
        return [Factor(f, sign)]  # a constant gain
    if not power.is_Integer:
        raise SpecError(f"`{to_expr(f)}`: a power of a term in {x} must be a whole number", path)
    power = int(power) * sign
    if isinstance(base, sp.exp):
        g = base.args[0]
        if not (g.is_polynomial(x) and sp.Poly(g, x).degree() == 1):
            raise SpecError("a delay is written exp(-s*T)", path)
        return [Factor(base, power)]
    if not base.is_polynomial(x):
        raise SpecError(f"`{to_expr(base)}` is not a polynomial in {x}; H must be a ratio of "
                        "polynomials (times exp(-s*T) delays)", path)
    degree = sp.Poly(base, x).degree()
    if degree <= 2:
        return [Factor(base, power)]
    if base.free_symbols - {x}:
        raise SpecError(f"`{to_expr(base)}` has degree {degree} in {x} and params; write it as a "
                        "product of first- and second-order factors, e.g. "
                        "(1 + s*T1)*(1 + 2*D*s/w0 + (s/w0)^2)", path)
    return _split_numeric(base, x, power)


def parse(src: Any, params: list[str], path: str = "H") -> TransferFunction:
    """H from its source; `params` are the names it may use besides s or z."""
    sp = _sympy()
    try:
        tree = expr.parse(src)
    except expr.ExprError as e:
        raise SpecError(str(e), path) from None
    var = DISCRETE if DISCRETE in tree.names and LAPLACE not in tree.names else LAPLACE
    for name in (LAPLACE, DISCRETE):
        if name in params:
            raise SpecError(f"`{name}` is the transfer function's variable, not a param",
                            f"params.{name}")
    x = sp.Symbol(var)
    symbols = {var: x, **{n: sp.Symbol(n, real=True) for n in params}}
    h = to_sympy(tree.root, symbols, path)
    if not h.has(x):
        raise SpecError(f"H does not depend on {var}", path)
    factors: list[Factor] = []
    num, den = sp.fraction(sp.together(h))
    for part, sign in ((num, 1), (den, -1)):
        for f in sp.Mul.make_args(part):
            factors += _factor(f, sign, x, path)
    return TransferFunction(str(src), var, h, params, factors)


def corner_range(tf: TransferFunction, env: dict[str, float]) -> tuple[float, float]:
    """An ω range for a Bode or Nyquist plot: a decade around the corner frequencies."""
    zeros, poles = tf.roots(env)
    corners = [abs(r) for r in (*zeros, *poles) if abs(r) > 1e-12]
    sp = _sympy()
    for f in tf.factors:
        if isinstance(f.base, sp.exp):
            g = f.base.args[0].subs({sp.Symbol(n, real=True): v for n, v in env.items()})
            t = abs(complex(sp.Poly(g, sp.Symbol(LAPLACE)).all_coeffs()[0]))
            if t:
                corners.append(1 / t)
    if not corners:
        return 0.1, 10.0
    lo, hi = min(corners), max(corners)
    return 10.0 ** (math.floor(math.log10(lo)) - 1), 10.0 ** (math.ceil(math.log10(hi)) + 1)
