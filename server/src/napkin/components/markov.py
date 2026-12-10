"""markov: the transition graph of a Markov chain.

The spec is what a course gives: the transition probabilities per state
(`P: {0: {0: 2/3, 1: 1/3}, …}`) or the transition matrix with its states.
Probabilities stay exact (fractions), so every row that is all numbers must
sum to 1: a transcription slip shows up as an error, not a wrong figure.
Symbolic probabilities (`p`, `1-p`) are drawn as TeX and not checked.

A matrix may be column-stochastic (the next distribution is Π p, as in
Stochastische Signale) or row-stochastic (p Π); which sums are 1 tells them
apart, and `stochastic` decides where both are.

`gap: [a, b]` draws a long chain with "⋯" between neighbouring states a and b:
the edges between a and b become stubs into the gap. The layout and the
drawing are fsm's (states on a ring or in a row, bends, self loops).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from ..blocks import SpecError
from ..boolean import name_tex
from ..theme import Theme
from .base import Component, Info, Rendered
from .fsm import Edge, edge_path, layout, tikz_head

NAME = re.compile(r"^[A-Za-z0-9_]+$")
NUMBER = re.compile(r"^\s*\d+(\.\d+)?(\s*/\s*\d+)?\s*$")  # 1, 0.25, 2/3
GAP = "⋯"  # the pseudo-state standing for the states left out


@dataclass
class Prob:
    """One transition probability: exact when it is a number, else TeX."""

    src: str
    value: Fraction | None  # None: symbolic

    @staticmethod
    def parse(raw: Any, path: str) -> Prob:
        text = str(raw).strip()
        if isinstance(raw, bool) or not text:
            raise SpecError(f"expected a probability like 1/3, 0.5 or p (got `{raw}`)", path)
        value = Fraction(text.replace(" ", "")) if NUMBER.match(text) else None
        if value is not None and value > 1:
            raise SpecError(f"a probability is at most 1 (got {text})", path)
        return Prob(text, value)

    @property
    def tex(self) -> str:
        if self.value is not None and "/" in self.src:
            return f"\\tfrac{{{self.value.numerator}}}{{{self.value.denominator}}}"
        return self.src


@dataclass
class Chain:
    """States in drawing order, the probabilities out of each, and the edges to draw."""

    states: list[str]
    rows: dict[str, dict[str, Prob]]  # state -> next state -> probability
    path: str  # where the probabilities sit in the spec: P or matrix
    gap: tuple[str, str] | None = None
    edges: dict[tuple[str, str], Edge] = field(default_factory=dict)
    initial: None = None  # a chain has no initial arrow

    @classmethod
    def from_spec(cls, spec: dict[str, Any]) -> Chain:
        if "matrix" in spec:
            chain = cls(*_from_matrix(spec), "matrix")
        else:
            chain = cls(*_from_table(spec), "P")
        chain._check_sums()
        chain._place_gap(spec)
        chain._make_edges()
        return chain

    def _check_sums(self) -> None:
        for s, row in self.rows.items():
            if row and all(p.value is not None for p in row.values()):
                total = sum((p.value for p in row.values() if p.value is not None), Fraction(0))
                if total != 1:
                    raise SpecError(f"the probabilities out of `{s}` sum to {total}, not 1",
                                    f"P.{s}" if self.path == "P" else "matrix")

    def _place_gap(self, spec: dict[str, Any]) -> None:
        if "gap" not in spec:
            return
        a, b = (str(v) for v in spec["gap"])
        for v in (a, b):
            if v not in self.states:
                raise SpecError(f"`{v}` is not a state (states: {', '.join(self.states)})", "gap")
        k = self.states.index(a)
        if self.states.index(b) != k + 1:
            raise SpecError(f"the gap sits between neighbours in the row: put `{b}` right "
                            f"after `{a}` in `states`", "gap")
        left = set(self.states[:k + 1])
        for src, row in self.rows.items():
            for dst in row:
                if (src in left) != (dst in left) and {src, dst} != {a, b}:
                    raise SpecError(f"`{src}` → `{dst}` crosses the gap: only `{a}` and `{b}` "
                                    "join across it", f"P.{src}.{dst}")
        self.gap = (a, b)
        self.states.insert(k + 1, GAP)

    def _make_edges(self) -> None:
        for src, row in self.rows.items():
            for dst, p in row.items():
                if p.value == 0:
                    continue
                if self.gap and {src, dst} == set(self.gap):  # two stubs through the gap
                    for a, b in ((src, GAP), (GAP, dst)):
                        self.edges[(a, b)] = Edge(a, b, [p.tex])
                else:
                    self.edges[(src, dst)] = Edge(src, dst, [p.tex])

    def stationary(self) -> dict[str, Fraction] | None:
        """The stationary distribution of a numeric chain without a gap, if unique."""
        if self.gap or not all(self.rows.values()) or any(
                p.value is None for row in self.rows.values() for p in row.values()):
            return None
        n, index = len(self.states), {s: k for k, s in enumerate(self.states)}
        # pi P = pi with sum(pi) = 1: n - 1 balance equations and the normalisation
        a = [[Fraction(0)] * n for _ in range(n)]
        for s, row in self.rows.items():
            for d, p in row.items():
                a[index[d]][index[s]] += p.value or 0
        for k in range(n):
            a[k][k] -= 1
        a[-1] = [Fraction(1)] * n
        rhs = [Fraction(0)] * (n - 1) + [Fraction(1)]
        solved = _solve(a, rhs)
        return dict(zip(self.states, solved)) if solved else None


def _state(raw: Any, path: str) -> str:
    s = str(raw)
    if not NAME.match(s):
        raise SpecError(f"state names are letters, digits and _ (got `{s}`)", path)
    return s


def _from_table(spec: dict[str, Any]) -> tuple[list[str], dict[str, dict[str, Prob]]]:
    if "P" not in spec:
        raise SpecError("give the transitions as `P` (state → {next: probability}) or as "
                        "`matrix` with `states`", "P")
    rows: dict[str, dict[str, Prob]] = {}
    names: list[str] = []
    for s, row in spec["P"].items():
        src = _state(s, f"P.{s}")
        rows[src] = {}
        for d, p in (row or {}).items():
            dst = _state(d, f"P.{s}.{d}")
            rows[src][dst] = Prob.parse(p, f"P.{s}.{d}")
        names += [v for v in dict.fromkeys((src, *rows[src])) if v not in names]
    if "states" in spec:
        order = [_state(s, "states") for s in spec["states"]]
        if missing := [s for s in names if s not in order]:
            raise SpecError(f"`{missing[0]}` is missing from `states`", "states")
        names = order
    for s in names:
        rows.setdefault(s, {})
    return names, rows


def _from_matrix(spec: dict[str, Any]) -> tuple[list[str], dict[str, dict[str, Prob]]]:
    if "states" not in spec:
        raise SpecError("a matrix needs `states`, in the order of its rows and columns",
                        "states")
    states = [_state(s, "states") for s in spec["states"]]
    n = len(states)
    m = spec["matrix"]
    if len(m) != n or any(len(r) != n for r in m):
        raise SpecError(f"expected a {n} × {n} matrix for {n} states", "matrix")
    probs = [[Prob.parse(v, f"matrix[{i}][{j}]") for j, v in enumerate(r)]
             for i, r in enumerate(m)]
    by = spec.get("stochastic")
    if by is None:
        if any(p.value is None for r in probs for p in r):
            raise SpecError("a symbolic matrix needs `stochastic: columns` (the next "
                            "distribution is Π p) or `rows` (p Π)", "stochastic")
        cols = all(sum((probs[i][j].value or 0 for i in range(n)), Fraction(0)) == 1
                   for j in range(n))
        rows_ = all(sum((p.value or 0 for p in r), Fraction(0)) == 1 for r in probs)
        symmetric = all(probs[i][j].value == probs[j][i].value
                        for i in range(n) for j in range(n))
        if not cols and not rows_:
            raise SpecError("neither the rows nor the columns sum to 1", "matrix")
        if cols and rows_ and not symmetric:
            raise SpecError("both rows and columns sum to 1: say `stochastic: columns` "
                            "or `rows`", "stochastic")
        by = "columns" if cols else "rows"
    rows: dict[str, dict[str, Prob]] = {s: {} for s in states}
    for i in range(n):
        for j in range(n):
            src, dst = (j, i) if by == "columns" else (i, j)
            p = probs[i][j]
            if p.value != 0:
                rows[states[src]][states[dst]] = p
    return states, rows


def _solve(a: list[list[Fraction]], b: list[Fraction]) -> list[Fraction] | None:
    """Gauss–Jordan elimination over fractions; None if singular."""
    n = len(b)
    m = [[*row, b[k]] for k, row in enumerate(a)]
    for c in range(n):
        pivot = next((r for r in range(c, n) if m[r][c] != 0), None)
        if pivot is None:
            return None
        m[c], m[pivot] = m[pivot], m[c]
        m[c] = [v / m[c][c] for v in m[c]]
        for r in range(n):
            if r != c and m[r][c] != 0:
                f = m[r][c]
                m[r] = [v - f * w for v, w in zip(m[r], m[c])]
    return [m[k][n] for k in range(n)]


def _node(s: str) -> str:
    return "qgap" if s == GAP else f"q{s}"


class Markov(Component):
    kind = "markov"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        chain = Chain.from_spec(spec)
        if chain.gap and ("at" in spec or spec.get("layout", "row") != "row"):
            raise SpecError("a gap puts the states in a row: leave out `layout` and `at`",
                            "gap")
        layout(chain, self._layout_spec(spec, chain))
        return spec

    @staticmethod
    def _layout_spec(spec: dict[str, Any], chain: Chain) -> dict[str, Any]:
        return {**spec, "layout": "row"} if chain.gap else spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=self.info(spec), svg=await self.static_svg(spec, theme))

    @staticmethod
    def info(spec: dict[str, Any]) -> dict[str, Info]:
        chain = Chain.from_spec(spec)
        pi = chain.stationary()
        info = {}
        for s in chain.states:
            if s == GAP:
                continue
            out = ", ".join(f"→ {d}: {p.src}" for d, p in chain.rows[s].items())
            lines = [f"stationary probability {pi[s]}"] if pi else []
            info[s] = Info(s, f"state {s}: {out or 'no transitions'}", lines)
        for src, row in chain.rows.items():
            for dst, p in row.items():
                if p.value != 0:
                    info[f"{src}-{dst}"] = Info(f"{src}-{dst}", f"{src} → {dst} with "
                                                              f"probability {p.src}")
        return info

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        chain = Chain.from_spec(spec)
        lay = layout(chain, self._layout_spec(spec, chain))
        lines = tikz_head(theme)
        active = str(spec["active"]) if "active" in spec else None
        for s in chain.states:
            p = lay.pos[s]
            at = f"({_node(s)}) at ({p.real:.3f},{p.imag:.3f})"
            if s == GAP:
                lines.append(f"\\node[minimum size=1.1cm] {at} {{$\\cdots$}};")
                continue
            fill = ", fill=napkinaccent!25" if s == active else ""
            lines.append(f"\\begin{{scope}}[napkin id={s}]\\node[state{fill}] {at} "
                         f"{{${name_tex(s)}$}};\\end{{scope}}")
        drawn: dict[str, list[str]] = {}  # napkin id -> paths (a gap edge has two)
        for (src, dst), e in chain.edges.items():
            if GAP in (src, dst) and chain.gap:
                a, b = chain.gap
                eid = f"{a}-{b}" if (src, dst) in ((a, GAP), (GAP, b)) else f"{b}-{a}"
            else:
                eid = f"{src}-{dst}"
            drawn.setdefault(eid, []).append(
                f"\\draw[->] ({_node(src)}) {edge_path(lay, e, e.labels[0])} ({_node(dst)});")
        for eid, paths in drawn.items():
            lines.append(f"\\begin{{scope}}[napkin id={eid}]{''.join(paths)}\\end{{scope}}")
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)
