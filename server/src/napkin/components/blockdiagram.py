"""blockdiagram: block diagrams (control loops, signal chains) from paths.

The spec names the blocks (TeX in a box, `sum`, `mul`) and connects them
with DOT edge chains: `r -> e -> C -> G -> y`. Names that are not blocks are
signals: a signal no edge leads to is an input, a signal that ends a path is
an output, any other names the wire it is on. A sum's signs are Simulink's
list of signs, in the order its inputs appear in the paths. A `mul` given the
same input twice squares it: the second copy branches off just before it.

The layout is computed here. The first path is the main line, left to
right. Other forward paths (parallel branches, feedforward) go in rows
above it, a second one below; a bare wire that skips blocks of the main line
(`x -> s` for `x - G(x)`) runs in a row below it; feedback paths run right
to left in rows under it, inner loops nearer the main line. Columns are a TikZ matrix, so
they fit the block contents; wires are orthogonal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from ..blocks import SpecError
from ..expr import name_tex
from ..theme import Theme
from .base import Component, Info, Rendered

NAME = re.compile(r"^[A-Za-z0-9_]+$")
SIGNS = re.compile(r"^[+\-| ]+$")
GAP = 9.0  # mm between columns, before take-offs and wire labels widen a gap
TAKEOFF = 3.5  # mm between take-off points on a wire, and from its start
TERMINAL = 11.0  # mm an input or output wire reaches out of the matrix
OUTWARD = {"west": (-1, 0), "east": (1, 0), "north": (0, 1), "south": (0, -1)}
OPPOSITE = {"west": "east", "east": "west", "north": "south", "south": "north"}
SIGN_AT = {  # a sum's sign beside the arrowhead of each input: anchor, shift (mm)
    "west": ("south east", (-0.3, 0.9)), "north": ("south east", (-0.9, 0.3)),
    "south": ("north east", (-0.9, -0.3)), "east": ("south west", (0.3, 0.9))}


@dataclass
class Node:
    name: str
    kind: str  # box | sum | mul | input
    tex: str = ""
    signs: str = ""  # sum: one sign per input, in input order
    inputs: list[str] = field(default_factory=list)  # driving nodes, in order of appearance
    col: int = 0
    row: int = 0  # 0: the main line; < 0 above it; > 0 below it
    feedback: bool = False  # on a feedback path, drawn right to left below the main line
    square: str = ""  # mul: the input it takes twice (x · x)


@dataclass
class Net:
    """A node's output wire: its name (if a signal names it) and where it goes."""

    driver: str
    name: str | None = None
    sinks: list[str] = field(default_factory=list)
    output: bool = False


@dataclass
class Span:
    """Columns a branch or feedback path covers, for stacking them in rows."""

    lo: float
    hi: float
    nodes: list[str]  # in signal order
    depth: dict[str, int] = field(default_factory=dict)  # branch: rows away from its base
    ends: tuple[list[str], list[str]] = ([], [])  # feedback: take-off nodes, targets
    bare: tuple[str, str] | None = None  # a wire without blocks: the back edge or bypass
    row: int = 0

    def overlaps(self, other: Span) -> bool:
        return self.lo < other.hi and other.lo < self.hi

    @property
    def rows(self) -> set[int]:
        step = -1 if self.row < 0 else 1
        return {self.row + step * d for d in [0, *self.depth.values()]}


def _chain(path: Any, where: str) -> list[str]:
    names = [n.strip() for n in str(path).split("->")]
    if len(names) < 2 or not all(NAME.match(n) for n in names):
        raise SpecError(f"expected names joined by -> like `r -> e -> G` (got `{path}`)", where)
    return names


def _components(members: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    """Connected groups of `members` over `edges`, in member order."""
    group = {m: m for m in members}

    def root(m: str) -> str:
        while group[m] != m:
            m = group[m]
        return m

    for u, v in edges:
        if u in group and v in group:
            group[root(u)] = root(v)
    out: dict[str, list[str]] = {}
    for m in members:
        out.setdefault(root(m), []).append(m)
    return list(out.values())


class Diagram:
    """The checked block diagram and its layout."""

    def __init__(self, spec: dict[str, Any]):
        self.nodes: dict[str, Node] = {}
        for name, value in spec["blocks"].items():
            name, where = str(name), f"blocks.{name}"
            if isinstance(value, dict):
                signs = str(value.get("sum", ""))
                if not SIGNS.match(signs):
                    raise SpecError("signs are + and - in input order, like \"+-\"",
                                    f"{where}.sum")
                self.nodes[name] = Node(name, "sum", signs=signs.replace("|", "").replace(" ", ""))
            elif value in ("sum", "mul"):
                self.nodes[name] = Node(name, str(value))
            else:
                self.nodes[name] = Node(name, "box", tex=str(value))
        blocks = set(self.nodes)
        chains = [(_chain(p, f"paths.{i}"), f"paths.{i}") for i, p in enumerate(spec["paths"])]
        pairs = [(a, b, where) for names, where in chains for a, b in pairwise(names)]
        source: dict[str, str] = {}  # signal -> the block whose wire it names
        for a, b, where in pairs:
            if b in blocks:
                continue
            if a not in blocks:
                raise SpecError(f"`{a} -> {b}`: two signals in a row; put a block between them",
                                where)
            if source.setdefault(b, a) != a:
                raise SpecError(f"`{b}` has two sources ({source[b]} and {a}); add a sum", where)
        self.signals: list[str] = []
        for a, b, _ in pairs:
            for s in (a, b):
                if s not in blocks and s not in self.signals:
                    self.signals.append(s)
                    if s not in source:
                        self.nodes[s] = Node(s, "input")
        labels = {str(k): str(v) for k, v in spec.get("labels", {}).items()}
        for s in labels:
            if s not in self.signals:
                raise SpecError(f"`{s}` is not a signal (signals: {', '.join(self.signals)})",
                                f"labels.{s}")
        self.labels = {s: labels.get(s, name_tex(s, euler=False)) for s in self.signals}
        self.groups: dict[str, tuple[list[str], str]] = {}
        for name, group in spec.get("groups", {}).items():
            name, where = str(name), f"groups.{name}"
            if name in self.nodes or name in self.signals:
                raise SpecError(f"`{name}` already names a block or signal; give the group "
                                "its own name", where)
            members = [str(m) for m in group["blocks"]]
            for m in members:
                if m not in blocks:
                    raise SpecError(f"`{m}` is not a block (blocks: {', '.join(spec['blocks'])})",
                                    f"{where}.blocks")
            self.groups[name] = (members, str(group.get("label", "")))

        def driver(name: str) -> str:
            return source.get(name, name)

        self.nets = {n: Net(n) for n in self.nodes}
        for s, block in source.items():
            net = self.nets[block]
            if net.name not in (None, s):
                raise SpecError(f"`{block}` drives both `{net.name}` and `{s}`; a block has one "
                                "output", "paths")
            net.name = s
        self.edges: list[tuple[str, str]] = []
        for a, b, where in pairs:
            if b not in blocks:
                continue
            u = driver(a)
            if u == b:
                raise SpecError(f"`{b}` feeds itself; route the loop through a sum", where)
            if (u, b) not in self.edges:
                self.edges.append((u, b))
                self.nodes[b].inputs.append(u)
                self.nets[u].sinks.append(b)
            elif self.nodes[b].kind == "mul":
                if self.nodes[b].square:
                    raise SpecError(f"`{b}` takes `{self.wire(u)}` twice already; a mul "
                                    "squares, it does not cube", where)
                self.nodes[b].square = u
        for names, _ in chains:
            if names[-1] in source:
                self.nets[source[names[-1]]].output = True
        for node in self.nodes.values():
            where = f"blocks.{node.name}"
            if node.kind == "box" and len(node.inputs) > 1:
                raise SpecError(f"`{node.name}` has {len(node.inputs)} inputs "
                                f"({', '.join(node.inputs)}); only a sum or mul takes more",
                                where)
            if node.signs and len(node.signs) != len(node.inputs):
                raise SpecError(f"{len(node.signs)} signs for {len(node.inputs)} inputs "
                                f"({', '.join(self.wire(u) for u in node.inputs)}), in the order "
                                "they appear in `paths`", f"{where}.sum")
        unused = [n for n in blocks if not self.nodes[n].inputs and not self.nets[n].sinks]
        if unused:
            raise SpecError(f"`{unused[0]}` is in no path", f"blocks.{unused[0]}")
        first = chains[0][0]
        self.main: list[str] = []
        for name in first:
            if name in self.nodes:
                if name in self.main:
                    break
                self.main.append(name)
        self.first_input = self.main[0] if self.nodes[self.main[0]].kind == "input" else None
        # An input that starts a path through more than one name leads a signal chain
        # of its own (a second sampler, a parallel channel): it enters from the left
        # like the main line's input, not from above like a carrier.
        self.chain_heads = {names[0] for names, _ in chains[1:] if len(names) > 2
                            and self.nodes.get(names[0], Node("", "")).kind == "input"}
        self._layout()

    def wire(self, node: str) -> str:
        """What to call a node's output wire: its signal name, else the node."""
        return self.nets[node].name or node

    # -- layout -------------------------------------------------------------------

    def _layout(self) -> None:
        home = next(g for g in _components(list(self.nodes), self.edges) if self.main[0] in g)
        if stray := next((n for n in self.nodes if n not in home), None):
            raise SpecError(f"`{stray}` is not connected to the first path", "paths")
        succ: dict[str, list[str]] = {n: [] for n in self.nodes}
        for u, v in self.edges:
            succ[u].append(v)
        # Back edges close loops. The depth-first search follows the main line
        # first, so its edges always run forward.
        after = dict(zip(self.main, self.main[1:]))
        self.back: list[tuple[str, str]] = []
        on_stack: dict[str, bool] = {}

        def visit(u: str) -> None:
            on_stack[u] = True
            for v in sorted(succ[u], key=lambda v: v != after.get(u)):
                if v not in on_stack:
                    visit(v)
                elif on_stack[v]:
                    self.back.append((u, v))
            on_stack[u] = False

        for root in [self.main[0], *self.nodes]:
            if root not in on_stack:
                visit(root)
        self.back.sort(key=self.edges.index)
        forward = [e for e in self.edges if e not in self.back]
        # Feedback nodes reach neither the main line nor an end without a back edge.
        ends = set(self.main) | {n for n in self.nodes if not succ[n] or self.nets[n].output}
        reach, todo = set(ends), list(ends)
        while todo:
            v = todo.pop()
            for u, w in forward:
                if w == v and u not in reach:
                    reach.add(u)
                    todo.append(u)
        for n, node in self.nodes.items():
            node.feedback = n not in reach and node.kind != "input"
        self.grid = [n for n, node in self.nodes.items()
                     if node.kind != "input" and not node.feedback]  # placed by column
        placed: dict[str, int] = {}

        def column(v: str) -> int:
            if v not in placed:
                placed[v] = max((column(u) + 1 for u, w in forward if w == v and u in self.grid),
                                default=0)
            return placed[v]

        for n in self.grid:
            self.nodes[n].col = column(n)
        self.feedback = self._feedback_spans(forward)
        self._place_branches(forward)
        self.side = {(u, s): self._side(u, s) for u, s in self.edges}
        for s, node in self.nodes.items():
            if node.kind in ("sum", "mul"):
                self._free_sides(s)

    def _col(self, n: str) -> float:
        return self.nodes[n].col if self.nodes[n].kind != "input" else -1

    @staticmethod
    def _stack(spans: list[Span], rows: Any) -> None:
        """Give each span the first row (from `rows(span)`) where it overlaps no
        span placed before it; narrow spans first, so nested loops go outside."""
        done: list[Span] = []
        for span in sorted(spans, key=lambda s: s.hi - s.lo):
            for row in rows(span):
                span.row = row
                if not any(o.overlaps(span) and o.rows & span.rows for o in done):
                    break
            done.append(span)

    def _feedback_spans(self, forward: list[tuple[str, str]]) -> list[Span]:
        """Feedback paths (their blocks, or a bare wire) in rows below the main line."""
        spans = []
        fb = [n for n, node in self.nodes.items() if node.feedback]
        for group in _components(fb, forward):
            spans.append(Span(0, 0, self._ordered(group, forward), ends=(
                [u for u, v in forward if v in group and u not in group],
                [v for u, v in self.back if u in group])))
        for u, v in self.back:
            if not self.nodes[u].feedback:
                spans.append(Span(0, 0, [], ends=([u], [v]), bare=(u, v)))
        self._bound(spans)
        self._stack(spans, lambda s: range(1, len(spans) + 1))
        for span in sorted(spans, key=lambda s: s.hi - s.lo):
            self._make_room(span)
        self._bound(spans)
        return spans

    def _bound(self, spans: list[Span]) -> None:
        for span in spans:
            src, dst = span.ends
            span.lo = min((self._col(v) for v in dst), default=0)
            span.hi = max((self._col(u) for u in src), default=0) + 0.5

    def _make_room(self, span: Span) -> None:
        """Columns for a feedback path's blocks, strictly between its target and
        its take-off. Where there are too few, the main line stretches."""
        if not span.nodes:
            return
        src, dst = span.ends
        left = min(self.nodes[v].col for v in dst)

        def free() -> list[int]:
            return list(range(max(self.nodes[u].col for u in src) - 1, left, -1))

        if (short := len(span.nodes) - len(free())) > 0:
            for node in self.nodes.values():
                if node.kind != "input" and node.col > left:
                    node.col += short
        cols, n = free(), len(span.nodes)
        for k, name in enumerate(span.nodes):  # the entry rightmost
            self.nodes[name].col = cols[int((k + 0.5) * len(cols) / n)]
            self.nodes[name].row = span.row

    def _place_branches(self, forward: list[tuple[str, str]]) -> None:
        """Forward nodes off the main line, in rows above it (or below, where no
        feedback path runs); bypass wires in rows below it (or above)."""
        spans = []
        on_main = {n: k for k, n in enumerate(self.main)}
        for u, v in forward:  # skips blocks of the main line: can't run along it
            if u in on_main and v in on_main and on_main[v] - on_main[u] > 1:
                spans.append(Span(self._col(u) + 0.25, self._col(v), [], bare=(u, v)))
        for group in _components([n for n in self.grid if n not in self.main], forward):
            cols = [self.nodes[n].col for n in group]
            lo, hi = min(cols) - 0.5, max(cols)
            for u, v in forward:
                if v in group and u not in group:
                    lo = min(lo, self._col(u) + 0.25)
                if u in group and v not in group:
                    hi = max(hi, self._col(v))
            span = Span(lo, hi, self._ordered(group, forward))
            taken: dict[int, int] = {}
            for n in span.nodes:  # nodes sharing a column stack outwards
                col = self.nodes[n].col
                span.depth[n] = taken.get(col, 0)
                taken[col] = span.depth[n] + 1
            spans.append(span)

        def rows(span: Span) -> list[int]:
            below = not any(f.overlaps(span) for f in self.feedback)
            sign = 1 if span.bare else -1  # bypass wires below first, branches above
            return [r for k in range(1, len(spans) + 1) for r in (sign * k, -sign * k)
                    if r < 0 or below]

        self._stack(spans, rows)
        self.bypass = {span.bare: span for span in spans if span.bare}
        for span in spans:
            step = -1 if span.row < 0 else 1
            for n in span.nodes:
                self.nodes[n].row = span.row + step * span.depth[n]

    @staticmethod
    def _ordered(group: list[str], forward: list[tuple[str, str]]) -> list[str]:
        """`group` in signal order (topologically over the forward edges)."""
        order: list[str] = []
        while len(order) < len(group):
            order += [n for n in group if n not in order and all(
                u in order or u not in group for u, v in forward if v == n)][:1]
        return order

    def _side(self, u: str, s: str) -> str:
        """The side of `s` the wire from `u` enters."""
        src, dst = self.nodes[u], self.nodes[s]
        if bypass := self.bypass.get((u, s)):
            return "south" if bypass.row > 0 else "north"
        if dst.kind == "box":
            return "east" if dst.feedback else "west"
        if (u, s) in self.back or src.feedback:
            return "south"
        if src.kind == "input":
            if u == self.first_input and s == self.main[1] or u in self.chain_heads:
                return "west"
            return "south" if self._occupied(dst.col, dst.row - 1) and not self._occupied(
                dst.col, dst.row + 1) else "north"
        if src.row == dst.row:
            return "west"
        return "north" if src.row < dst.row else "south"

    def _occupied(self, col: int, row: int) -> bool:
        """Whether a block sits at (col, row): a carrier can't come in from there."""
        return any(n.kind != "input" and n.col == col and n.row == row
                   for n in self.nodes.values())

    def _free_sides(self, s: str) -> None:
        """Inputs (disturbances, carriers) move to a free side of a sum or mul."""
        used = [self.side[(u, s)] for u in self.nodes[s].inputs]
        for u in self.nodes[s].inputs:
            side = self.side[(u, s)]
            if self.nodes[u].kind == "input" and used.count(side) > 1:
                free = next((f for f in ("north", "south", "west") if f not in used), side)
                used[used.index(side)] = free
                self.side[(u, s)] = free

    # -- what the user clicks -------------------------------------------------------

    def info(self) -> dict[str, Info]:
        out = {}
        for n, node in self.nodes.items():
            if node.kind == "input":
                out[n] = Info(n, f"input {n} → {', '.join(self.nets[n].sinks)}")
                continue
            ins = [self.wire(u) for u in node.inputs]
            if node.kind == "box":
                where = ", feedback" if node.feedback else ""
                out[n] = Info(n, f"block {n} = {node.tex}: {', '.join(ins) or 'no input'} → "
                                 f"{self.wire(n)}{where}")
            elif node.kind == "sum":
                signs = node.signs or "+" * len(ins)
                terms = "".join(f" {sign} {w}" for sign, w in zip(signs, ins)).strip()
                out[n] = Info(n, f"sum {n} = {terms.removeprefix('+ ')}")
            else:
                ins += [self.wire(node.square)] if node.square else []
                out[n] = Info(n, f"product {n} = {' · '.join(ins)}")
        for g, (members, label) in self.groups.items():
            named = f" {label}" if label else ""
            out[g] = Info(g, f"group{named}: {', '.join(members)}")
        for net in self.nets.values():
            if net.name and net.driver != net.name:
                kind = "output" if net.output else "signal"
                to = f" → {', '.join(net.sinks)}" if net.sinks else ""
                out[net.name] = Info(net.name, f"{kind} {net.name} from {net.driver}{to}")
        return out

    # -- drawing --------------------------------------------------------------------

    def tex(self) -> str:
        plans = {u: self._plan(u) for u in self.nodes if self.nets[u].sinks or
                 self.nets[u].output}
        lines = ["\\begin{tikzpicture}[>={Stealth[length=2.2mm]}, line width=0.6pt,"
                 " font=\\small, box/.style={draw, line width=0.8pt, minimum height=8mm,"
                 " minimum width=10mm, inner sep=2mm}, sum/.style={draw, circle, line width=0.8pt,"
                 " minimum size=5mm, inner sep=0pt}, mul/.style={sum, path picture={\\draw"
                 " (path picture bounding box.south west) -- (path picture bounding box.north east)"
                 " (path picture bounding box.north west) -- (path picture bounding box.south"
                 " east);}}]",
                 *self._matrix(plans)]
        for plan in plans.values():
            lines += plan.coordinates
        for u, plan in plans.items():
            name = self.nets[u].name or (u if self.nodes[u].kind == "input" else None)
            lines += _scoped(name, plan.wires)
        for s, node in self.nodes.items():
            if node.signs:
                lines += _scoped(s, [self._sign(s, u, sign)
                                     for u, sign in zip(node.inputs, node.signs)])
            if node.square:
                lines += _scoped(self.nets[node.square].name or node.square, self._square(s))
        for g, (members, label) in self.groups.items():
            lines += _scoped(g, [self._frame(g, members, label)])
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    @staticmethod
    def _frame(g: str, members: list[str], label: str) -> str:
        """A group's dashed frame round its blocks, its label centred on top."""
        fit = "".join(f"(b-{m})" for m in members)
        text = f", label={{[inner sep=1.5pt]above:${label}$}}" if label else ""
        return (f"\\node[draw, dashed, line width=0.6pt, inner xsep=3mm, inner ysep=3.5mm, "
                f"fit={fit}{text}] (g-{g}) {{}};")

    def _sign(self, s: str, u: str, sign: str) -> str:
        side = self.side[(u, s)]
        anchor, (dx, dy) = SIGN_AT[side]
        sides = {self.side[(v, s)] for v in self.nodes[s].inputs}
        if side == "north" and "west" in sides and "east" not in sides:
            anchor, (dx, dy) = "south west", (0.9, 0.3)  # the west sign sits up left
        return (f"\\node[anchor={anchor}, inner sep=1pt] at "
                f"([shift={{({dx}mm, {dy}mm)}}]b-{s}.{side}) {{${sign}$}};")

    def _square(self, s: str) -> list[str]:
        """A mul's second copy of its squared input: a take-off just before the mul,
        round into a free side next to the side the input comes in."""
        u = self.nodes[s].square
        side = self.side[(u, s)]
        used = {self.side[(v, s)] for v in self.nodes[s].inputs}
        free = next((f for f in ("south", "north", "west", "east")
                     if f not in used and f != OPPOSITE[side]), None)
        if free is None:
            raise SpecError(f"`{s}` has no free side for the second `{self.wire(u)}`",
                            f"blocks.{s}")
        (ox, oy), (fx, fy) = OUTWARD[side], OUTWARD[free]
        takeoff = f"($(b-{s}.{side}) + ({ox * (TAKEOFF + 1):.1f}mm, {oy * (TAKEOFF + 1):.1f}mm)$)"
        turn = "-|" if fy else "|-"
        return [f"\\draw[->] {takeoff} -- ++({fx * 6}mm, {fy * 6}mm) {turn} (b-{s}.{free});",
                f"\\fill {takeoff} circle (1.3pt);"]

    def _node(self, n: str) -> str:
        node = self.nodes[n]
        text = f"${node.tex}$" if node.kind == "box" else ""
        return f"\\begin{{scope}}[napkin id={n}]\\node[{node.kind}] (b-{n}) {{{text}}};" \
               "\\end{scope}"

    def _matrix(self, plans: dict[str, Plan]) -> list[str]:
        placed = [n for n, node in self.nodes.items() if node.kind != "input"]
        rows = [self.nodes[n].row for n in placed] + \
            [s.row for s in (*self.feedback, *self.bypass.values())]
        cols = max(self.nodes[n].col for n in placed) + 1
        gaps = [0.0] * cols  # extra mm after each column
        for u, plan in plans.items():
            if u in self.grid:
                col = self.nodes[u].col
                gaps[col] = max(gaps[col], plan.room - GAP)
        out = [f"\\matrix (napkin-m) [column sep={GAP:.0f}mm, row sep=7mm, "
               "nodes={anchor=center}] {"]
        for row in range(min(rows), max(rows) + 1):
            cells = [""] * cols
            for n in placed:
                if self.nodes[n].row == row:
                    cells[self.nodes[n].col] = self._node(n)
            if not any(cells):  # the row of a bare wire (feedback or bypass)
                cells[0] = f"\\coordinate (fb-{row});"
            seps = ["&" if row > min(rows) or gaps[c] <= 0 else f"&[{gaps[c]:.1f}mm]"
                    for c in range(cols - 1)]
            out.append(" ".join(x for pair in zip(cells, [*seps, "\\\\"]) for x in pair))
        out.append("};")
        return out

    def _plan(self, u: str) -> Plan:
        """How to draw a node's output wire: a main line straight on (or out to an
        output terminal), with take-off points on it for the other sinks."""
        node, net = self.nodes[u], self.nets[u]
        if node.kind == "input":
            main, start, step = net.sinks[0], f"s-{u}", 1
        else:
            main = next((s for s in net.sinks if self._straight_on(u, s)), None)
            start = f"b-{u}.{'west' if node.feedback else 'east'}"
            step = -1 if node.feedback else 1
        routes = sorted((s for s in net.sinks if s != main),
                        key=lambda s: self._takeoff_order(u, s))
        terminal = main is None and net.output
        # Without a line to branch off, a stub carries the take-offs; a lone route
        # that turns off horizontally needs none.
        stub = main is None and not terminal
        lone = stub and len(routes) == 1 and self._horizontal_first(u, routes[0])
        tks = [] if lone else [f"t-{u}-{k}" for k in range(len(routes))]
        reach = TERMINAL + TAKEOFF * len(tks)
        label = self._wire_label(u)
        # A labelled wire into a sum also keeps its label clear of the sum's sign.
        signed = main is not None and bool(self.nodes[main].signs)
        plan = Plan(room=max(TAKEOFF * (len(tks) + 1) + 3,
                             self._label_room(u) + 6 * signed if main else 0))
        if node.kind == "input":
            at = self._input_at(u, main, reach)
            plan.coordinates.append(f"\\coordinate ({start}) at {at};")
        if terminal:
            plan.coordinates.append(f"\\coordinate (o-{u}) at ($(napkin-m.east |- b-{u}) + "
                                    f"({reach:.1f}mm, 0)$);")
        plan.coordinates += [
            f"\\coordinate ({tk}) at ($({start}) + ({step * TAKEOFF * (k + 1):.1f}mm, 0)$);"
            for k, tk in enumerate(tks)]
        if main:
            plan.wires.append(f"\\draw[->] ({start}){self._input_label(u)} -- {label}(b-{main});")
        elif terminal:
            plan.wires.append(f"\\draw[->] ({start}) -- (o-{u}) node[right] "
                              f"{{${self.labels[net.name or u]}$}};")
        elif tks:
            plan.wires.append(f"\\draw ({start}) -- {label}({tks[-1]});")
        for k, s in enumerate(routes):
            plan.wires.append(f"\\draw[->] {self._route(u, s, tks[k] if tks else start,
                                                          label if lone else '')};")
        plan.wires += [f"\\fill ({tk}) circle (1.3pt);" for tk in (tks[:-1] if stub else tks)]
        return plan

    def _input_at(self, u: str, sink: str, reach: float) -> str:
        """Where an input's wire starts: left of the matrix for the first path's
        input, else beside the side of its sink it enters."""
        if u == self.first_input:
            return f"($(napkin-m.west |- b-{sink}) + (-{reach:.1f}mm, 0)$)"
        return {"west": f"($(b-{sink}.west) + (-{reach:.1f}mm, 0)$)",
                "north": f"($(b-{sink}.north) + (0, 9mm)$)",
                "south": f"($(b-{sink}.south) + (0, -9mm)$)"}[self.side[(u, sink)]]

    def _input_label(self, u: str) -> str:
        if self.nodes[u].kind != "input":
            return ""
        place = {"west": "left", "north": "above", "south": "below"}[
            self.side[(u, self.nets[u].sinks[0])]]
        return f" node[{place}] {{${self.labels[u]}$}}"

    def _straight_on(self, u: str, s: str) -> bool:
        """Whether `s` sits straight on from `u`: same row, further along."""
        a, b = self.nodes[u], self.nodes[s]
        if a.feedback:
            return b.feedback and b.row == a.row and b.col < a.col
        return not b.feedback and b.row == a.row and b.col > a.col and \
            self.side[(u, s)] == "west"

    def _horizontal_first(self, u: str, s: str) -> bool:
        """Whether the wire to `s` turns off horizontally: into a sum's top or
        bottom, or along a feedback row."""
        return self.nodes[u].feedback or (
            self.side[(u, s)] in ("north", "south") and (u, s) not in self.back)

    def _takeoff_order(self, u: str, s: str) -> tuple[int, int]:
        """Branches first, outer ones nearest the start; then feedback, inner first."""
        bare = self._bare(u, s) or self.bypass.get((u, s))
        row = bare.row if bare else self.nodes[s].row
        if (u, s) in self.back or self.nodes[s].feedback:
            return (1, row)
        return (0, -abs(row))

    def _bare(self, u: str, s: str) -> Span | None:
        return next((f for f in self.feedback if f.bare == (u, s)), None)

    def _route(self, u: str, s: str, tk: str, label: str) -> str:
        if bare := self._bare(u, s) or self.bypass.get((u, s)):
            return f"({tk}) -- {label}({tk} |- {self._row_ref(bare.row)}) -| (b-{s})"
        if self._horizontal_first(u, s):
            return f"({tk}) -| {label}(b-{s})"
        return f"({tk}) |- {label}(b-{s})"

    def _row_ref(self, row: int) -> str:
        """Something on a row, for its height: a node, or the row's coordinate."""
        on = next((n for n, node in self.nodes.items() if node.kind != "input" and
                   node.row == row), None)
        return f"b-{on}" if on else f"fb-{row}"

    def _wire_label(self, u: str) -> str:
        net = self.nets[u]
        if not net.name or self.nodes[u].kind == "input" or (net.output and not net.sinks):
            return ""
        place = "below" if self.nodes[u].feedback else "above"
        return f"node[{place}, pos=0.5] {{${self.labels[net.name]}$}} "

    def _label_room(self, u: str) -> float:
        name = self.nets[u].name
        if not name:
            return 0
        visible = re.sub(r"\\[A-Za-z]+|[{}_^ ]", "", self.labels[name])
        return 2.0 * len(visible) + 5


@dataclass
class Plan:
    """One wire, ready to draw."""

    coordinates: list[str] = field(default_factory=list)
    wires: list[str] = field(default_factory=list)
    room: float = GAP  # mm the wire needs after its node


def _scoped(name: str | None, lines: list[str]) -> list[str]:
    if not lines:
        return []
    if name is None:
        return lines
    return [f"\\begin{{scope}}[napkin id={name}]", *lines, "\\end{scope}"]


class BlockDiagram(Component):
    kind = "blockdiagram"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Diagram(spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=Diagram(spec).info(), svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return Diagram(spec).tex()
