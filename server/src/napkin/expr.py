"""The expression language shared by Python and the browser.

math.js syntax without implicit multiplication, SI-suffixed literals (`4.7k`,
`5ms`) and a fixed function library. A Pratt parser here and in
`web/renderer/src/expr.ts`; both are pinned by `conformance/expr.json`.
Syntax reference: `docs/expressions.md`.
"""

from __future__ import annotations

import difflib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .units import NUMBER_RE, SUFFIX_RE, SuffixError, split_suffix

Value = Any  # float or numpy array


class ExprError(ValueError):
    def __init__(self, message: str, pos: int | None = None):
        self.message = message
        self.pos = pos
        super().__init__(message if pos is None else f"column {pos + 1}: {message}")


# --- function library -------------------------------------------------------


def _round(x: Value) -> Value:
    return np.sign(x) * np.floor(np.abs(x) + 0.5)


def _mod(x: Value, y: Value) -> Value:
    return x - y * np.floor(x / y)


def _si(x: Value) -> Value:
    return np.sinc(np.asarray(x) / np.pi)


def _log(x: Value, base: Value | None = None) -> Value:
    return np.log(x) if base is None else np.log(x) / np.log(base)


def _variadic(fn: Callable[[Value, Value], Value]) -> Callable[..., Value]:
    def apply(*args: Value) -> Value:
        result = args[0]
        for arg in args[1:]:
            result = fn(result, arg)
        return result

    return apply


# name -> (min args, max args or None for variadic, implementation)
FUNCTIONS: dict[str, tuple[int, int | None, Callable[..., Value]]] = {
    "sin": (1, 1, np.sin),
    "cos": (1, 1, np.cos),
    "tan": (1, 1, np.tan),
    "asin": (1, 1, np.arcsin),
    "acos": (1, 1, np.arccos),
    "atan": (1, 1, np.arctan),
    "atan2": (2, 2, np.arctan2),
    "sinh": (1, 1, np.sinh),
    "cosh": (1, 1, np.cosh),
    "tanh": (1, 1, np.tanh),
    "asinh": (1, 1, np.arcsinh),
    "acosh": (1, 1, np.arccosh),
    "atanh": (1, 1, np.arctanh),
    "exp": (1, 1, np.exp),
    "log": (1, 2, _log),
    "ln": (1, 1, np.log),
    "log10": (1, 1, np.log10),
    "log2": (1, 1, np.log2),
    "sqrt": (1, 1, np.sqrt),
    "cbrt": (1, 1, np.cbrt),
    "abs": (1, 1, np.abs),
    "sign": (1, 1, np.sign),
    "floor": (1, 1, np.floor),
    "ceil": (1, 1, np.ceil),
    "round": (1, 1, _round),
    "min": (1, None, _variadic(np.minimum)),
    "max": (1, None, _variadic(np.maximum)),
    "pow": (2, 2, np.power),
    "mod": (2, 2, _mod),
    "hypot": (2, 2, np.hypot),
    "step": (1, 1, lambda x: np.where(np.asarray(x) >= 0, 1.0, 0.0)),
    "rect": (1, 1, lambda x: np.where(np.abs(x) <= 0.5, 1.0, 0.0)),
    "tri": (1, 1, lambda x: np.maximum(1.0 - np.abs(x), 0.0)),
    "sinc": (1, 1, np.sinc),
    "si": (1, 1, _si),
}

CONSTANTS: dict[str, float] = {"pi": float(np.pi), "e": float(np.e)}

KEYWORDS = {"and", "or", "xor", "not"}

# --- syntax tree ------------------------------------------------------------


@dataclass(frozen=True)
class Node:
    pos: int


@dataclass(frozen=True)
class Num(Node):
    value: float
    unit: str | None = None


@dataclass(frozen=True)
class Name(Node):
    name: str


@dataclass(frozen=True)
class Call(Node):
    name: str
    args: tuple[Node, ...]


@dataclass(frozen=True)
class Unary(Node):
    op: str
    arg: Node


@dataclass(frozen=True)
class Binary(Node):
    op: str
    left: Node
    right: Node


@dataclass(frozen=True)
class Ternary(Node):
    cond: Node
    then: Node
    other: Node


# --- tokenizer --------------------------------------------------------------


@dataclass(frozen=True)
class Token:
    kind: str  # num, name, op, end
    text: str
    pos: int
    value: float = 0.0
    unit: str | None = None


_OPS = ["<=", ">=", "==", "!=", "+", "-", "*", "/", "^", "(", ")", ",", "?", ":", "<", ">"]


def tokenize(src: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    while i < len(src):
        c = src[i]
        if c.isspace():
            i += 1
            continue
        if c.isdigit() or (c == "." and i + 1 < len(src) and src[i + 1].isdigit()):
            m = NUMBER_RE.match(src, i)
            assert m
            value = float(m.group(0))
            j = m.end()
            unit = None
            s = SUFFIX_RE.match(src, j)
            if s:
                try:
                    scale, unit = split_suffix(s.group(0))
                except SuffixError as e:
                    raise ExprError(f"in `{src[i:s.end()]}`: {e}", i) from None
                value *= scale
                j = s.end()
            tokens.append(Token("num", src[i:j], i, value, unit))
            i = j
            continue
        if c.isalpha() or c == "_":
            j = i + 1
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            tokens.append(Token("op" if word in KEYWORDS else "name", word, i))
            i = j
            continue
        for op in _OPS:
            if src.startswith(op, i):
                tokens.append(Token("op", op, i))
                i += len(op)
                break
        else:
            raise ExprError(f"unexpected character `{c}`", i)
    tokens.append(Token("end", "", len(src)))
    return tokens


# --- parser -----------------------------------------------------------------

# Binding powers for infix operators.
_INFIX = {
    "or": 1,
    "xor": 2,
    "and": 3,
    "<": 4, "<=": 4, ">": 4, ">=": 4, "==": 4, "!=": 4,
    "+": 5, "-": 5,
    "*": 6, "/": 6,
    "^": 8,
}
_PREFIX_POWER = 7  # unary minus binds weaker than ^ (-2^2 = -4)
_TERNARY_POWER = 0


class _Parser:
    def __init__(self, src: str):
        self.src = src
        self.tokens = tokenize(src)
        self.i = 0

    @property
    def tok(self) -> Token:
        return self.tokens[self.i]

    def next(self) -> Token:
        tok = self.tokens[self.i]
        self.i += 1
        return tok

    def expect(self, text: str) -> Token:
        tok = self.tok
        if tok.text != text or tok.kind == "num":
            raise ExprError(f"expected `{text}`, found {_describe(tok)}", tok.pos)
        return self.next()

    def parse(self) -> Node:
        if self.tok.kind == "end":
            raise ExprError("empty expression", 0)
        node = self.expr(_TERNARY_POWER)
        if self.tok.kind != "end":
            tok = self.tok
            hint = ""
            if tok.kind in ("name", "num") or tok.text == "(":
                hint = "; write `*` to multiply"
            raise ExprError(f"unexpected {_describe(tok)}{hint}", tok.pos)
        return node

    def expr(self, min_power: int) -> Node:
        left = self.prefix()
        while True:
            tok = self.tok
            if tok.kind != "op":
                break
            if tok.text == "?":
                if min_power > _TERNARY_POWER:
                    break
                self.next()
                then = self.expr(_TERNARY_POWER)
                self.expect(":")
                other = self.expr(_TERNARY_POWER)
                left = Ternary(tok.pos, left, then, other)
                continue
            power = _INFIX.get(tok.text)
            if power is None or power <= min_power:
                break
            self.next()
            # ^ is right-associative and its exponent may carry a sign (2^-1).
            right = self.expr(power - 1) if tok.text == "^" else self.expr(power)
            left = Binary(tok.pos, tok.text, left, right)
        return left

    def prefix(self) -> Node:
        tok = self.next()
        if tok.kind == "num":
            return Num(tok.pos, tok.value, tok.unit)
        if tok.kind == "name":
            if self.tok.text == "(" and self.tok.kind == "op":
                return self.call(tok)
            return Name(tok.pos, tok.text)
        if tok.kind == "op":
            if tok.text in ("-", "+", "not"):
                return Unary(tok.pos, tok.text, self.expr(_PREFIX_POWER))
            if tok.text == "(":
                node = self.expr(_TERNARY_POWER)
                self.expect(")")
                return node
        raise ExprError(f"unexpected {_describe(tok)}", tok.pos)

    def call(self, name: Token) -> Node:
        self.expect("(")
        args: list[Node] = []
        if self.tok.text != ")":
            args.append(self.expr(_TERNARY_POWER))
            while self.tok.text == "," and self.tok.kind == "op":
                self.next()
                args.append(self.expr(_TERNARY_POWER))
        self.expect(")")
        spec = FUNCTIONS.get(name.text)
        if spec is None:
            raise ExprError(f"unknown function `{name.text}`{_suggest(name.text, FUNCTIONS)}",
                            name.pos)
        lo, hi, _ = spec
        if len(args) < lo or (hi is not None and len(args) > hi):
            want = str(lo) if lo == hi else f"{lo}+" if hi is None else f"{lo}-{hi}"
            raise ExprError(f"`{name.text}` takes {want} argument(s), got {len(args)}", name.pos)
        return Call(name.pos, name.text, tuple(args))


def _describe(tok: Token) -> str:
    return "end of expression" if tok.kind == "end" else f"`{tok.text}`"


def _suggest(word: str, options: Iterable[str]) -> str:
    close = difflib.get_close_matches(word, list(options), n=1)
    return f"; did you mean `{close[0]}`?" if close else ""


# --- public API -------------------------------------------------------------


@dataclass(frozen=True)
class Expr:
    src: str
    root: Node
    names: frozenset[str] = field(default=frozenset())

    @property
    def is_literal(self) -> bool:
        """A plain (possibly negated) number like `3ms` or `-1`."""
        node = self.root
        while isinstance(node, Unary) and node.op in "+-":
            node = node.arg
        return isinstance(node, Num)

    @property
    def unit(self) -> str | None:
        """Unit of a bare literal (`5ms` -> `s`), used to label axes."""
        node = self.root
        while isinstance(node, Unary) and node.op in "+-":
            node = node.arg
        return node.unit if isinstance(node, Num) else None

    def check(self, allowed: Iterable[str]) -> None:
        """Raise if the expression uses a name outside `allowed` and the constants."""
        allowed = set(allowed)
        for node in _walk(self.root):
            if isinstance(node, Name) and node.name not in allowed and node.name not in CONSTANTS:
                known = sorted(allowed)
                hint = _suggest(node.name, known + list(CONSTANTS))
                listing = f" (known: {', '.join(known)})" if known and not hint else ""
                raise ExprError(f"unknown name `{node.name}`{hint}{listing}", node.pos)

    def evaluate(self, env: Mapping[str, Value]) -> Value:
        with np.errstate(all="ignore"):
            return _eval(self.root, env)

    def value(self, env: Mapping[str, Value] | None = None) -> float:
        return float(self.evaluate(env or {}))


def parse(src: str | float) -> Expr:
    if isinstance(src, bool):
        raise ExprError(f"expected an expression, got `{src}`")
    text = repr(float(src)) if isinstance(src, (int, float)) else str(src)
    root = _Parser(text).parse()
    names = frozenset(n.name for n in _walk(root) if isinstance(n, Name))
    return Expr(text, root, names)


def evaluate(src: str | float, env: Mapping[str, Value] | None = None) -> Value:
    expr = parse(src)
    expr.check((env or {}).keys())
    return expr.evaluate(env or {})


def _walk(node: Node) -> Iterable[Node]:
    yield node
    if isinstance(node, Call):
        for arg in node.args:
            yield from _walk(arg)
    elif isinstance(node, Unary):
        yield from _walk(node.arg)
    elif isinstance(node, Binary):
        yield from _walk(node.left)
        yield from _walk(node.right)
    elif isinstance(node, Ternary):
        yield from _walk(node.cond)
        yield from _walk(node.then)
        yield from _walk(node.other)


def _truth(x: Value) -> Value:
    return np.asarray(x) != 0


def _as_float(x: Value) -> Value:
    return np.asarray(x, dtype=float) if np.ndim(x) else float(x)


_BINARY: dict[str, Callable[[Value, Value], Value]] = {
    "+": np.add,
    "-": np.subtract,
    "*": np.multiply,
    "/": np.divide,
    "^": np.power,
    "<": lambda a, b: _as_float(np.less(a, b)),
    "<=": lambda a, b: _as_float(np.less_equal(a, b)),
    ">": lambda a, b: _as_float(np.greater(a, b)),
    ">=": lambda a, b: _as_float(np.greater_equal(a, b)),
    "==": lambda a, b: _as_float(np.equal(a, b)),
    "!=": lambda a, b: _as_float(np.not_equal(a, b)),
    "and": lambda a, b: _as_float(_truth(a) & _truth(b)),
    "or": lambda a, b: _as_float(_truth(a) | _truth(b)),
    "xor": lambda a, b: _as_float(_truth(a) ^ _truth(b)),
}


def _eval(node: Node, env: Mapping[str, Value]) -> Value:
    match node:
        case Num(value=value):
            return value
        case Name(name=name):
            if name in env:
                return env[name]
            if name in CONSTANTS:
                return CONSTANTS[name]
            raise ExprError(f"unknown name `{name}`", node.pos)
        case Unary(op=op, arg=arg):
            x = _eval(arg, env)
            return -x if op == "-" else x if op == "+" else _as_float(~_truth(x))
        case Binary(op=op, left=left, right=right):
            a = _eval(left, env)
            b = _eval(right, env)
            if op == "^":
                a = np.asarray(a, dtype=float)
            return _BINARY[op](a, b)
        case Ternary(cond=cond, then=then, other=other):
            c = _eval(cond, env)
            a = _eval(then, env)
            b = _eval(other, env)
            if np.ndim(c) == 0 and np.ndim(a) == 0 and np.ndim(b) == 0:
                return a if c != 0 else b
            return np.where(_truth(c), a, b)
        case Call(name=name, args=args):
            return FUNCTIONS[name][2](*(_eval(arg, env) for arg in args))
    raise AssertionError(node)


# --- TeX -----------------------------------------------------------------------

GREEK = {
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa",
    "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi",
    "omega", "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Phi", "Psi", "Omega",
}

_TEX_FUNCTIONS = {"sin", "cos", "tan", "sinh", "cosh", "tanh", "exp", "log", "ln", "arcsin",
                  "arccos", "arctan"}


def name_tex(name: str, euler: bool = True) -> str:
    """TeX for a name: `tau` -> `\\tau`, `omega0` -> `\\omega_{0}`, `u_ab` -> `u_{ab}`,
    `e` -> upright e (unless `euler` is off: a signal named e)."""
    if name == "e" and euler:
        return "\\mathrm{e}"
    if "_" in name.strip("_"):
        base, sub = name.split("_", 1)
        return f"{name_tex(base, euler)}_{{{sub}}}"
    head = name.rstrip("0123456789")
    tail = name[len(head):]
    if head in GREEK:
        head = "\\" + head
    return f"{head}_{{{tail}}}" if tail and head else head or name


def to_tex(expr: Expr | Node, decimal: str = "point") -> str:
    """Typeset an expression: `3*pi/2` -> `\\frac{3\\pi}{2}`, `-sqrt(2)` -> `-\\sqrt{2}`."""
    node = expr.root if isinstance(expr, Expr) else expr
    return _tex(node, decimal)


def _tex(node: Node, decimal: str) -> str:
    match node:
        case Num(value=value):
            text = f"{value:.6g}"
            return text.replace(".", "{,}") if decimal == "comma" else text
        case Name(name=name):
            return name_tex(name)
        case Unary(op="-", arg=arg):
            inner = _tex(arg, decimal)
            return f"-({inner})" if isinstance(arg, Binary) and arg.op in "+-" else f"-{inner}"
        case Unary(op=op, arg=arg):
            return ("\\lnot " if op == "not" else "") + _tex(arg, decimal)
        case Binary(op="*" | "/") if (positive := _without_minus(node)) is not None:
            return f"-{_tex(positive, decimal)}"  # -2*pi, -pi/2: the minus in front
        case Binary(op="/", left=left, right=right):
            return f"\\frac{{{_tex(left, decimal)}}}{{{_tex(right, decimal)}}}"
        case Binary(op="*", left=left, right=right):
            # Products of symbols are written side by side (2\\pi f t); a dot
            # only before a number, where juxtaposition would merge digits.
            a, b = _tex_factor(left, decimal), _tex_factor(right, decimal)
            return f"{a} \\cdot {b}" if b[:1].isdigit() else f"{a} {b}"
        case Binary(op="^", left=left, right=right):
            base = _tex(left, decimal)
            if isinstance(left, Binary | Unary):
                base = f"\\left({base}\\right)"
            return f"{{{base}}}^{{{_tex(right, decimal)}}}"
        case Binary(op=op, left=left, right=right):
            symbol = {"<=": "\\le", ">=": "\\ge", "!=": "\\ne", "==": "=",
                      "and": "\\land", "or": "\\lor", "xor": "\\oplus"}.get(op, op)
            return f"{_tex(left, decimal)} {symbol} {_tex(right, decimal)}"
        case Call(name="sqrt", args=(arg,)):
            return f"\\sqrt{{{_tex(arg, decimal)}}}"
        case Call(name="abs", args=(arg,)):
            return f"\\left|{_tex(arg, decimal)}\\right|"
        case Call(name="exp", args=(arg,)):
            return f"\\mathrm{{e}}^{{{_tex(arg, decimal)}}}"
        case Call(name=name, args=args):
            inner = ", ".join(_tex(a, decimal) for a in args)
            head = f"\\{name}" if name in _TEX_FUNCTIONS else f"\\operatorname{{{name}}}"
            return f"{head}\\left({inner}\\right)"
        case Ternary():
            return "\\ldots"
    raise AssertionError(node)


def _without_minus(node: Node) -> Node | None:
    """A product or quotient whose leftmost factor is negated, without that
    minus (-2*pi -> 2*pi); None if it has none."""
    match node:
        case Unary(op="-", arg=arg):
            return arg
        case Binary(op="*" | "/", left=left, right=right):
            inner = _without_minus(left)
            return None if inner is None else Binary(node.pos, node.op, inner, right)
    return None


def _tex_factor(node: Node, decimal: str) -> str:
    text = _tex(node, decimal)
    if (isinstance(node, Binary) and node.op in ("+", "-")) or isinstance(node, Unary):
        return f"\\left({text}\\right)"
    return text
