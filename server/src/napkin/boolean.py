"""Boolean functions for table, kmap and logic, written in the expression
language: `not A and B or C`, `A xor B`, `0`, `1`.

Precedence from weakest: or, xor, and, not (as in math.js). Chains of one
operator flatten into one n-ary node, so `A and B and C` is one 3-input gate.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Any

from . import expr
from .blocks import SpecError

OPS = ("and", "or", "xor")
RANK = {"or": 0, "xor": 1, "and": 2, "not": 3}  # binding strength


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class Const:
    value: int


@dataclass(frozen=True)
class Not:
    arg: Node


@dataclass(frozen=True)
class Op:
    op: str  # and | or | xor
    args: tuple[Node, ...]


Node = Var | Const | Not | Op


def parse(src: Any, path: str) -> Node:
    """A boolean function from its source, or a SpecError naming `path`."""
    try:
        tree = expr.parse(src if isinstance(src, str) else str(src))
    except expr.ExprError as e:
        raise SpecError(str(e), path) from None
    return _convert(tree.root, path)


def _convert(node: expr.Node, path: str) -> Node:
    if isinstance(node, expr.Name):
        if node.name in expr.CONSTANTS:
            raise SpecError(f"`{node.name}` is a constant, not a signal", path)
        return Var(node.name)
    if isinstance(node, expr.Num) and node.value in (0, 1) and node.unit is None:
        return Const(int(node.value))
    if isinstance(node, expr.Unary) and node.op == "not":
        return Not(_convert(node.arg, path))
    if isinstance(node, expr.Binary) and node.op in OPS:
        args: list[Node] = []
        for side in (node.left, node.right):
            sub = _convert(side, path)
            args += sub.args if isinstance(sub, Op) and sub.op == node.op else [sub]
        return Op(node.op, tuple(args))
    raise SpecError("boolean functions use names, 0, 1, not, and, xor, or and parentheses "
                    f"(column {node.pos + 1})", path)


def variables(node: Node, into: list[str] | None = None) -> list[str]:
    """The names in order of first appearance."""
    out = [] if into is None else into
    match node:
        case Var(name) if name not in out:
            out.append(name)
        case Not(arg):
            variables(arg, out)
        case Op(_, args):
            for a in args:
                variables(a, out)
    return out


def evaluate(node: Node, values: dict[str, int]) -> int:
    match node:
        case Var(name):
            return values[name]
        case Const(v):
            return v
        case Not(arg):
            return 1 - evaluate(arg, values)
        case Op("and", args):
            return int(all(evaluate(a, values) for a in args))
        case Op("or", args):
            return int(any(evaluate(a, values) for a in args))
        case Op(_, args):
            return sum(evaluate(a, values) for a in args) % 2
    raise TypeError(node)


def rows(names: list[str]) -> list[dict[str, int]]:
    """Every assignment, the first name being the most significant bit (row k = minterm k)."""
    return [dict(zip(names, bits)) for bits in product((0, 1), repeat=len(names))]


def check_names(node: Node, names: list[str], path: str) -> None:
    unknown = [v for v in variables(node) if v not in names]
    if unknown:
        raise SpecError(f"`{unknown[0]}` is not an input (inputs: {', '.join(names)})", path)


@dataclass(frozen=True)
class Term:
    """One product (SOP) or sum (POS) term: name -> 1 (plain) or 0 (complemented)."""

    literals: dict[str, int]

    def covers(self, values: dict[str, int], pos: bool) -> bool:
        """For SOP, where the product is 1; for POS, where the sum is 0."""
        target = (lambda v: v) if not pos else (lambda v: 1 - v)
        return all(values[n] == target(bit) for n, bit in self.literals.items())


def minimize(names: list[str], ones: list[int], dontcares: list[int],
             pos: bool = False) -> list[Term]:
    """A minimal sum of products (or product of sums) by Quine-McCluskey (SymPy)."""
    from sympy import And, Or, POSform, SOPform, Symbol, false, true
    from sympy import Not as SNot

    symbols = [Symbol(n) for n in names]
    zeros = [k for k in range(2 ** len(names)) if k not in ones and k not in dontcares]
    form = POSform(symbols, ones, dontcares) if pos else SOPform(symbols, ones, dontcares)
    if form in (true, false):
        covered = (zeros if pos else ones)
        return [Term({})] if covered else []
    outer, inner = (And, Or) if pos else (Or, And)
    terms = form.args if isinstance(form, outer) else (form,)
    out = []
    for term in terms:
        literals = term.args if isinstance(term, inner) else (term,)
        bits = {}
        for lit in literals:
            plain = not isinstance(lit, SNot)
            bits[str(lit if plain else lit.args[0])] = 1 if plain else 0
        out.append(Term(dict(sorted(bits.items(), key=lambda kv: names.index(kv[0])))))
    return out


def term_tex(term: Term, pos: bool) -> str:
    """`A \\overline{B}` (product) or `(A + \\overline{B})` (sum); empty: 1 or 0."""
    if not term.literals:
        return "0" if pos else "1"
    lits = [name_tex(n) if bit else f"\\overline{{{name_tex(n)}}}"
            for n, bit in term.literals.items()]
    if not pos:
        return " \\, ".join(lits)
    return lits[0] if len(lits) == 1 else "(" + " + ".join(lits) + ")"


def form_tex(terms: list[Term], pos: bool) -> str:
    if not terms:
        return "1" if pos else "0"
    return (" " if pos else " + ").join(term_tex(t, pos) for t in terms)


def name_tex(name: str) -> str:
    """Signal names as TeX: `A`, `x1` -> `x_{1}`, `Q_n` -> `Q_{n}`, `EN` upright-free
    italic word (signals, not Greek letters)."""
    if "_" in name.strip("_"):
        base, sub = name.split("_", 1)
        return f"{name_tex(base)}_{{{sub.replace('_', ',')}}}"
    head = name.rstrip("0123456789")
    digits = name[len(head):]
    head = head.replace("_", "\\_")  # a leading or trailing underscore
    if len(head) > 1:
        head = f"\\mathit{{{head}}}"
    return f"{head}_{{{digits}}}" if digits and head else head or digits


def to_tex(node: Node, parent: str | None = None) -> str:
    """Textbook notation: `A \\overline{B} + C`, `A \\oplus B`."""
    match node:
        case Var(name):
            return name_tex(name)
        case Const(v):
            return str(v)
        case Not(arg):
            return f"\\overline{{{to_tex(arg)}}}"
        case Op(op, args):
            joiner = {"and": " \\, ", "or": " + ", "xor": " \\oplus "}[op]
            inner = joiner.join(to_tex(a, op) for a in args)
            return f"({inner})" if parent is not None and RANK[op] < RANK[parent] else inner
    raise TypeError(node)


def to_text(node: Node, parent: str | None = None) -> str:
    """Back to the expression syntax, with only the parentheses it needs."""
    match node:
        case Var(name):
            return name
        case Const(v):
            return str(v)
        case Not(arg):
            return f"not {to_text(arg, 'not')}"
        case Op(op, args):
            inner = f" {op} ".join(to_text(a, op) for a in args)
            return f"({inner})" if parent is not None and RANK[op] < RANK[parent] else inner
    raise TypeError(node)
