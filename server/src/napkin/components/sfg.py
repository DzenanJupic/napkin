"""sfg: signal-flow graphs (Mason) from their branches and gains.

`branches` maps `x1 -> x2` to the branch gain, an expression in napkin's
syntax. Nodes are the signals; one that no branch leads to is an input.

Layout, as in the textbooks: every node on one line, ordered so that the
forward branches run left to right (a depth-first search from the input
finds the branches that close loops; the rest is a DAG, ordered by longest
path). Branches between neighbours are straight, longer forward branches arc
above, feedback arcs below, self-loops sit on top of their node. Arcs on one
side are stacked by span, so nested and overlapping ones never touch.

Mason's gain formula is computed with SymPy: forward paths, loops,
non-touching loop sets, Δ and Δ_k. A click on a node gives its transfer from
the input, on the last node with the whole derivation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from .. import expr, tf
from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

BRANCH = re.compile(r"^\s*([A-Za-z0-9_]+)\s*->\s*([A-Za-z0-9_]+)\s*$")
STEP = 2.2  # cm between nodes
ARC = 0.8  # cm per level of an arc: room for its gain under the next one
LOOP_HALF = 0.3  # a self-loop's half width, in node steps, when arcs are stacked
SHOULDER = 0.45  # cm an arc's diagonal covers: higher arcs leave their nodes steeper
MAX_LOOPS = 24  # beyond this, Mason's formula is not worth spelling out


@dataclass
class Branch:
    tail: str
    head: str
    src: str
    gain: Any  # SymPy
    tex: str

    @property
    def id(self) -> str:
        return f"{self.tail}-{self.head}"


@dataclass
class Loop:
    nodes: list[str]  # in order, the first one again at the end
    gain: Any

    @property
    def members(self) -> frozenset[str]:
        return frozenset(self.nodes)


@dataclass
class Mason:
    """The transfer from the input to one node, and how it came about."""

    paths: list[tuple[list[str], Any, Any]] = field(default_factory=list)  # nodes, P_k, Δ_k
    t: Any = None


def _gain(src: Any, path: str) -> tuple[Any, str]:
    try:
        tree = expr.parse(src)
    except expr.ExprError as e:
        raise SpecError(str(e), path) from None
    sp = tf._sympy()
    symbols = {n: sp.Symbol(n) for n in tree.names if n not in expr.CONSTANTS}
    return tf.to_sympy(tree.root, symbols, path), expr.to_tex(tree)


class Graph:
    def __init__(self, spec: dict[str, Any]):
        self.branches: dict[tuple[str, str], Branch] = {}
        self.nodes: list[str] = []
        for key, src in spec["branches"].items():
            path = f"branches.{key}"
            m = BRANCH.match(key)
            if not m:
                raise SpecError(f"write a branch as `x1 -> x2`, not `{key}`", "branches")
            tail, head = m.groups()
            if (tail, head) in self.branches:
                raise SpecError(f"`{tail} -> {head}` twice: give one branch with the sum of "
                                "the gains", path)
            gain, tex = _gain(src, path)
            self.branches[tail, head] = Branch(tail, head, str(src), gain, tex)
            self.nodes += [n for n in (tail, head) if n not in self.nodes]
        self.labels = dict(spec.get("labels", {}))
        for n in self.labels:
            if n not in self.nodes:
                raise SpecError(f"`{n}` is not a node (nodes: {', '.join(self.nodes)})",
                                f"labels.{n}")
        heads = {h for _, h in self.branches}
        sources = [n for n in self.nodes if n not in heads]
        self.input = sources[0] if sources else None
        self.order = self._order()
        self.pos = {n: k for k, n in enumerate(self.order)}
        self.highlight = self._highlight(spec.get("highlight", []))
        self.levels = self._levels()

    # -- layout -----------------------------------------------------------------

    def _out(self, n: str) -> list[str]:
        return [h for (t, h) in self.branches if t == n]

    def _order(self) -> list[str]:
        """Depth first from the input: branches back to the stack close loops. The
        rest is a DAG; nodes go by longest path from its sources, then by appearance."""
        back: set[tuple[str, str]] = set()
        state: dict[str, int] = {}  # 1: on the stack, 2: done

        def visit(u: str) -> None:
            state[u] = 1
            for v in self._out(u):
                if state.get(v) == 1:
                    back.add((u, v))
                elif v not in state:
                    visit(v)
            state[u] = 2

        for n in ([self.input] if self.input else []) + self.nodes:
            if n not in state:
                visit(n)
        rank: dict[str, int] = {}

        def depth(v: str) -> int:
            if v not in rank:
                rank[v] = 0  # a DAG: no recursion back to v
                rank[v] = max((depth(t) + 1 for (t, h) in self.branches
                               if h == v and (t, h) not in back), default=0)
            return rank[v]

        return sorted(self.nodes, key=lambda n: (depth(n), self.nodes.index(n)))

    def side(self, b: Branch) -> int:
        """0: straight to the next node, 1: an arc above, -1: below, 2: a self-loop."""
        a, z = self.pos[b.tail], self.pos[b.head]
        if a == z:
            return 2
        if z == a + 1:
            return 0
        return 1 if z > a else -1

    def _levels(self) -> dict[tuple[str, str], int]:
        """Per arc, its height in levels: above whatever on its side it spans or
        overlaps, shorter ones first. A self-loop counts as a short arc above."""
        levels: dict[tuple[str, str], int] = {}
        for side in (1, -1):
            spans = []
            for key, b in self.branches.items():
                a, z = sorted((self.pos[b.tail], self.pos[b.head]))
                if self.side(b) == side:
                    spans.append(((a, z), key))
                elif side == 1 and self.side(b) == 2:
                    spans.append(((a - LOOP_HALF, a + LOOP_HALF), key))
            spans.sort(key=lambda s: (s[0][1] - s[0][0], s[0][0]))
            placed: list[tuple[float, float, int]] = []
            for (lo, hi), key in spans:
                level = 1 + max((lv for l2, h2, lv in placed if l2 < hi and h2 > lo), default=0)
                placed.append((lo, hi, level))
                levels[key] = level
        return levels

    def label_side(self, n: str) -> str:
        """Where a node's name goes: a side no arc leaves it from, else beside the arcs."""
        p = self.pos[n]
        leaving: dict[int, set[int]] = {1: set(), -1: set()}  # per side: towards right/left
        for b in self.branches.values():
            side = self.side(b)
            if side == 2 and b.tail == n:
                leaving[1].update((1, -1))
            elif side in (1, -1) and n in (b.tail, b.head):
                other = self.pos[b.head if b.tail == n else b.tail]
                leaving[side].add(1 if other > p else -1)
        sides = ((1, "above"), (-1, "below"))
        for side, word in sides:
            if not leaving[side]:
                return word
        for side, word in sides:
            if len(leaving[side]) == 1:
                return f"{word} {'left' if 1 in leaving[side] else 'right'}"
        return "above"

    def _highlight(self, chains: list[str]) -> set[tuple[str, str]]:
        out: set[tuple[str, str]] = set()
        for k, chain in enumerate(chains):
            names = [n.strip() for n in chain.split("->")]
            for t, h in pairwise(names):
                if (t, h) not in self.branches:
                    raise SpecError(f"no branch `{t} -> {h}`", f"highlight[{k}]")
                out.add((t, h))
        return out

    # -- Mason ------------------------------------------------------------------

    def loops(self) -> list[Loop] | None:
        import networkx as nx

        g = nx.DiGraph(list(self.branches))
        cycles = []
        for k, c in enumerate(nx.simple_cycles(g)):
            if k == MAX_LOOPS:
                return None
            start = min(range(len(c)), key=lambda i: self.pos[c[i]])  # leftmost node first
            c = c[start:] + c[:start]
            cycles.append([*c, c[0]])
        cycles.sort(key=lambda c: ([self.pos[n] for n in c], len(c)))
        return [Loop(c, self._product(c)) for c in cycles]

    def _product(self, nodes: list[str]) -> Any:
        sp = tf._sympy()
        return sp.Mul(*(self.branches[t, h].gain for t, h in pairwise(nodes)))

    @staticmethod
    def delta(loops: list[Loop]) -> Any:
        """1 − ΣL + Σ(products of two non-touching loops) − …"""
        sp = tf._sympy()
        total, k = sp.Integer(1), 1
        sets = [(i,) for i in range(len(loops))]
        while sets:
            total += (-1) ** k * sum(sp.Mul(*(loops[i].gain for i in s)) for s in sets)
            grown = []
            for s in sets:  # extend by a later loop touching none of the set
                for j in range(s[-1] + 1, len(loops)):
                    if all(not (loops[i].members & loops[j].members) for i in s):
                        grown.append((*s, j))
            sets, k = grown, k + 1
        return total

    def mason(self, node: str, loops: list[Loop]) -> Mason:
        import networkx as nx

        sp = tf._sympy()
        out = Mason()
        g = nx.DiGraph(list(self.branches))
        for p in sorted(nx.all_simple_paths(g, self.input, node),
                        key=lambda p: [self.pos[n] for n in p]):
            members = set(p)
            dk = self.delta([lp for lp in loops if not (lp.members & members)])
            out.paths.append((p, self._product(p), dk))
        num = sp.expand(sum((pk * dk for _, pk, dk in out.paths), sp.Integer(0)))
        out.t = (num, sp.expand(self.delta(loops)))
        return out

    # -- what the user sees -----------------------------------------------------

    def info(self) -> dict[str, Info]:
        out: dict[str, Info] = {}
        loops = self.loops() if self.input else None
        memberships: dict[tuple[str, str], list[str]] = {k: [] for k in self.branches}
        for i, lp in enumerate(loops or [], 1):
            for t, h in pairwise(lp.nodes):
                memberships[t, h].append(f"L{i}")
        for key, b in self.branches.items():
            text = f"branch {b.tail} → {b.head}: gain {tf.to_expr(b.gain)}"
            if memberships[key]:
                text += f"; in loop {', '.join(memberships[key])}"
            out[b.id] = Info(b.id, text)
        for n in self.order:
            if n == self.input:
                out[n] = Info(n, f"input {n}")
                continue
            if loops is None:
                out[n] = Info(n, f"node {n}")
                continue
            m = self.mason(n, loops)
            num, den = m.t
            ratio = f"{n}/{self.input} = {_ratio(num, den)}"
            if n != self.order[-1]:
                out[n] = Info(n, f"node {n}: {ratio}")
                continue
            lines = [f"P{k} = {tf.to_expr(pk)} ({' → '.join(p)}), Δ{k} = {_sum_text(dk)}"
                     for k, (p, pk, dk) in enumerate(m.paths, 1)]
            lines += [f"L{i} = {tf.to_expr(lp.gain)} ({' → '.join(lp.nodes)})"
                      for i, lp in enumerate(loops, 1)]
            lines.append(f"Δ = {_sum_text(den)}")
            out[n] = Info(n, f"output {n}: {ratio} (Mason)", lines=lines)
        return out

    def tex(self, theme: Theme) -> str:
        lines = [tex_color("napkinaccent", theme.accent),
                 "\\begin{tikzpicture}[>={Stealth[length=2.2mm]},",
                 "  branch/.style={postaction={decorate}, decoration={markings,",
                 "    mark=at position 0.5 with {\\arrow{>}}}},",
                 "  gain/.style={inner sep=3pt, font=\\small},",
                 "  lit/.style={draw=napkinaccent, text=napkinaccent, thick}]"]
        for key, b in self.branches.items():
            lines += [f"\\begin{{scope}}[napkin id={b.id}]", self._branch_tex(b, key),
                      "\\end{scope}"]
        for n in self.order:
            x = self.pos[n] * STEP
            label = self.labels.get(n, expr.name_tex(n))
            lines += [f"\\begin{{scope}}[napkin id={n}]",
                      f"\\fill ({x:.3f},0) circle (2pt) node[{self.label_side(n)}=2pt] "
                      f"{{${label}$}};",
                      "\\end{scope}"]
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def _branch_tex(self, b: Branch, key: tuple[str, str]) -> str:
        style = "branch" + (", lit" if key in self.highlight else "")
        xa, xb = self.pos[b.tail] * STEP, self.pos[b.head] * STEP
        label = f"${b.tex}$"
        side = self.side(b)
        if side == 2:
            return (f"\\draw[{style}] ({xa:.3f},0) .. controls ({xa - 0.55:.3f},1.0) and "
                    f"({xa + 0.55:.3f},1.0) .. ({xa:.3f},0) node[gain, pos=0.5, above] "
                    f"{{{label}}};")
        if side == 0:
            return (f"\\draw[{style}] ({xa:.3f},0) -- ({xb:.3f},0) "
                    f"node[gain, midway, above] {{{label}}};")
        h = side * self.levels[key] * ARC
        d = SHOULDER * (1 if xb > xa else -1)
        where = "above" if side > 0 else "below"
        return (f"\\draw[{style}, rounded corners=3mm] ({xa:.3f},0) -- ({xa + d:.3f},{h:.3f}) -- "
                f"({xb - d:.3f},{h:.3f}) -- ({xb:.3f},0);\n"
                f"\\node[gain, {where}] at ({(xa + xb) / 2:.3f},{h:.3f}) {{{label}}};")


def _ratio(num: Any, den: Any) -> str:
    sp = tf._sympy()
    value = sp.cancel(num / den)
    if not value.free_symbols:
        return f"{float(value):.6g}"
    if den == 1:
        return _sum_text(num)
    return f"{_grouped(num)}/{_grouped(den)}"


def _grouped(e: Any) -> str:
    """A numerator or denominator: in parentheses unless it is one factor."""
    text = _sum_text(e)
    return text if e.is_Symbol or e.is_Number else f"({text})"


def _sum_text(e: Any) -> str:
    """A sum the way Mason's formula is written: the constant first, then the
    terms by their number of factors (single loops, then pairs, …)."""
    sp = tf._sympy()

    def factors(term: Any) -> int:
        return sum(abs(int(p)) for base, p in term.as_powers_dict().items()
                   if p.is_Integer and not base.is_Number)

    terms = sorted(sp.Add.make_args(sp.expand(e)),
                   key=lambda t: (bool(t.free_symbols), factors(t), tf.to_expr(t)))
    out = ""
    for k, t in enumerate(terms):
        negative = t.could_extract_minus_sign()
        text = tf.to_expr(-t if negative else t)
        out += ("-" if negative else "") + text if k == 0 else \
            (" - " if negative else " + ") + text
    return out


class SignalFlowGraph(Component):
    kind = "sfg"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Graph(spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=Graph(spec).info(), svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Graph(spec).tex(theme)
