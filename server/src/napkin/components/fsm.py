"""fsm: a state diagram drawn from its state table.

The spec is the table EE courses write first: per state, per input, the next
state, with the output in the cell (`S1/0`, Mealy) or per state (`outputs`,
Moore). Plain cells without outputs draw an automaton (`accepting` states get
a double circle).

The layout is computed here: states on a ring in the order they are reached
from the initial state (or in a row, or at given grid positions). An edge
bends only when its reverse exists or a straight line would cross another
state; self loops and the initial arrow go where the state has the most free
angle. TikZ's automata library draws it.
"""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field
from typing import Any

from ..blocks import SpecError
from ..boolean import name_tex
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

SPACING = 2.8  # cm between neighbouring states
RADIUS = 0.55  # cm, a state's circle (Moore states are a little larger)
CLEAR = 0.8  # cm an edge keeps from the centre of a state it passes
TIGHT = 0.3915  # TikZ's control distance for out/in curves, of the chord
BENDS = (0, 30, 45, 60)  # degrees, tried in turn until an edge clears every state
PAIR_BEND = 15  # an edge whose reverse exists bends by at least this
LABEL_OFFSET = 0.3  # cm from an edge to the middle of its label
LABEL_CLEAR = 0.35  # cm another edge keeps from a label
BRUTE_FORCE = 8  # up to this many states, the ring order is searched exhaustively
CELL = re.compile(r"^\s*([A-Za-z0-9_]+)\s*(?:/\s*(.+?)\s*)?$")


@dataclass
class Edge:
    src: str
    dst: str
    labels: list[str] = field(default_factory=list)  # one per input: `1/0` or `1`
    bend: int = 0  # degrees, to the left seen along the edge

    @property
    def id(self) -> str:
        return f"{self.src}-{self.dst}"


class Machine:
    """A state table, checked: states in drawing order, edges, outputs."""

    def __init__(self, spec: dict[str, Any]):
        table: dict[str, dict[str, str]] = {
            str(s): {str(i): str(c) for i, c in (row or {}).items()}
            for s, row in spec["transitions"].items()}
        self.outputs = {str(s): str(v) for s, v in spec.get("outputs", {}).items()}
        self.kind = "moore" if self.outputs else "mealy" if any(
            "/" in c for row in table.values() for c in row.values()) else "plain"
        names = list(table)
        self.rows: dict[str, list[tuple[str, str, str | None]]] = {}  # state -> (input, next, out)
        for s, row in table.items():
            self.rows[s] = []
            for inp, cell in row.items():
                path = f"transitions.{s}.{inp}"
                m = CELL.match(cell)
                if not m:
                    raise SpecError(f"expected a next state like S1 or S1/0 (got `{cell}`)", path)
                nxt, out = m[1], m[2]
                if self.kind == "moore" and out is not None:
                    raise SpecError("a Moore cell names the next state only; outputs go in "
                                    "`outputs`", path)
                if self.kind == "mealy" and out is None:
                    raise SpecError(f"a Mealy cell is next/output like {nxt}/0 (got `{cell}`)",
                                    path)
                self.rows[s].append((inp, nxt, out))
                if nxt not in names:
                    names.append(nxt)
        for s in self.outputs:
            if s not in names:
                raise SpecError(f"`{s}` is not a state (states: {', '.join(names)})",
                                f"outputs.{s}")
        if self.kind == "moore" and (missing := [s for s in names if s not in self.outputs]):
            raise SpecError(f"`{missing[0]}` has no output; add it to `outputs`", "outputs")
        self.initial = str(spec.get("initial", names[0]))
        if self.initial not in names:
            raise SpecError(f"`{self.initial}` is not a state (states: {', '.join(names)})",
                            "initial")
        for key in ("accepting",):
            for s in spec.get(key, []):
                if str(s) not in names:
                    raise SpecError(f"`{s}` is not a state", key)
        self.accepting = {str(s) for s in spec.get("accepting", [])}
        self.active = spec.get("active")
        if self.active is not None and str(self.active) not in names:
            raise SpecError(f"`{self.active}` is not a state (states: {', '.join(names)})",
                            "active")
        self.states = self._reach_order(names)
        self.edges: dict[tuple[str, str], Edge] = {}
        for s in names:
            for inp, nxt, out in self.rows.get(s, []):
                edge = self.edges.setdefault((s, nxt), Edge(s, nxt))
                edge.labels.append(f"{inp}/{out}" if out is not None else inp)

    def _reach_order(self, names: list[str]) -> list[str]:
        """Breadth first from the initial state, inputs in table order; the
        unreachable rest in spec order."""
        order, queue = [self.initial], [self.initial]
        while queue:
            for _, nxt, _ in self.rows.get(queue.pop(0), []):
                if nxt not in order:
                    order.append(nxt)
                    queue.append(nxt)
        return order + [s for s in names if s not in order]

    def row_text(self, s: str) -> str:
        cells = [f"{inp} → {nxt}" + (f"/{out}" if out is not None else "")
                 for inp, nxt, out in self.rows.get(s, [])]
        return ", ".join(cells) if cells else "no transitions"


# -- layout ----------------------------------------------------------------------


def _ring_order(m: Machine) -> list[str]:
    """States in ring order: connected states next to each other where
    possible (the least sum of squared ring distances over edges), ties
    broken towards the order of reaching them. The initial state comes first."""
    order = m.states
    n = len(order)
    if n > BRUTE_FORCE:
        return order
    index = {s: k for k, s in enumerate(order)}
    pairs = {tuple(sorted((index[a], index[b]))) for a, b in m.edges if a != b}

    def cost(perm: tuple[int, ...]) -> int:
        at = {s: k for k, s in enumerate(perm)}
        return sum(min(abs(at[a] - at[b]), n - abs(at[a] - at[b])) ** 2 for a, b in pairs)

    best = min((p for p in ((0, *rest) for rest in itertools.permutations(range(1, n)))),
               key=cost)
    return [order[k] for k in best]


def _ring(n: int) -> list[tuple[float, float]]:
    """n points clockwise on a circle, the first upper left, neighbours SPACING apart."""
    r = max(SPACING / (2 * math.sin(math.pi / n)), 1.9)
    start = math.pi - math.pi / n
    return [(r * math.cos(start - 2 * math.pi * k / n), r * math.sin(start - 2 * math.pi * k / n))
            for k in range(n)]


def _curve(a: complex, b: complex, bend: int, samples: int = 16) -> list[complex]:
    """Points on TikZ's `to[bend left=bend]` from a to b (centre to centre)."""
    d = b - a
    turn = complex(math.cos(math.radians(bend)), math.sin(math.radians(bend)))
    c1, c2 = a + TIGHT * d * turn, b - TIGHT * d * turn.conjugate()
    ts = [k / samples for k in range(samples + 1)]
    return [(1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t ** 2 * c2 + t ** 3 * b
            for t in ts]


def _angle_gap(theta: float, blockers: list[float]) -> float:
    """The smallest angle (degrees) between theta and any blocker."""
    return min((abs((theta - b + 180) % 360 - 180) for b in blockers), default=180.0)


def _clears(pos: dict[str, complex], src: str, dst: str, bend: int) -> bool:
    """Whether the edge src -> dst bent by `bend` keeps CLEAR of every other state."""
    curve = _curve(pos[src], pos[dst], bend)
    return all(abs(q - p) >= CLEAR for s, p in pos.items() if s not in (src, dst) for q in curve)


def _label_anchor(a: complex, b: complex, bend: int, side: str) -> complex:
    """About where TikZ's `auto` puts an edge label: beside the curve's middle."""
    pts = _curve(a, b, bend)
    mid = len(pts) // 2
    tangent = pts[mid + 1] - pts[mid - 1]
    normal = tangent * 1j / abs(tangent)
    return pts[mid] + (LABEL_OFFSET if side == "left" else -LABEL_OFFSET) * normal


def _sides(m: Machine, pos: dict[str, complex], centre: complex) -> dict[tuple[str, str], str]:
    """The label side of each edge: outside a bend or loop, else away from the middle."""
    sides = {}
    for (src, dst), e in m.edges.items():
        if src == dst or e.bend:
            sides[(src, dst)] = "left"
        else:
            d, mid = pos[dst] - pos[src], (pos[src] + pos[dst]) / 2
            cross = d.real * (centre - mid).imag - d.imag * (centre - mid).real
            sides[(src, dst)] = "right" if cross > 1e-9 else "left"
    return sides


@dataclass
class Layout:
    pos: dict[str, complex]  # cm
    loops: dict[str, float]  # state -> direction (degrees) of its self loop
    initial: str | None  # left | above | right | below; None: no initial arrow
    sides: dict[tuple[str, str], str]  # label side of each edge: left | right


def layout(m: Any, spec: dict[str, Any]) -> Layout:
    """Places a graph of states: anything with `states` (in order), `edges` ((src, dst)
    -> Edge) and `initial` (a state, or None for no initial arrow), like a Machine."""
    given = spec.get("at")
    if given:
        missing = [s for s in m.states if s not in {str(k) for k in given}]
        if missing:
            raise SpecError(f"`{missing[0]}` has no position; `at` places every state or none",
                            "at")
        pos = {str(s): complex(x, y) * SPACING for s, (x, y) in given.items()}
    elif spec.get("layout") == "row" or len(m.states) <= 2:
        pos = {s: complex(k * SPACING, 0) for k, s in enumerate(m.states)}
    else:
        pos = {s: complex(*p) for s, p in zip(_ring_order(m), _ring(len(m.states)))}
    centre = sum(pos.values()) / len(pos)
    between = [(k, e) for k, e in m.edges.items() if k[0] != k[1]]  # all but self loops
    for (src, dst), e in between:
        least = PAIR_BEND if (dst, src) in m.edges else 0
        tried = (least, *(bend for bend in BENDS if bend > least))
        e.bend = next((bend for bend in tried if _clears(pos, src, dst, bend)), BENDS[-1])
    # A bent edge passing through another edge's label bends further out.
    for _ in between:
        sides = _sides(m, pos, centre)
        moved = False
        for (src, dst), e in between:
            at = _label_anchor(pos[src], pos[dst], e.bend, sides[(src, dst)])
            for (s2, d2), other in between:
                if other is e or not other.bend:
                    continue
                if min(abs(q - at) for q in _curve(pos[s2], pos[d2], other.bend, 32)) \
                        >= LABEL_CLEAR:
                    continue
                if deeper := next((b for b in BENDS if b > other.bend
                                   and _clears(pos, s2, d2, b)), None):
                    other.bend, moved = deeper, True
        if not moved:
            break
    # The directions edges leave each state in, to keep loops and the initial arrow clear.
    leaving: dict[str, list[float]] = {s: [] for s in m.states}
    for (src, dst), e in m.edges.items():
        if src != dst:
            d = math.degrees(math.atan2((pos[dst] - pos[src]).imag, (pos[dst] - pos[src]).real))
            leaving[src].append(d + e.bend)
            leaving[dst].append(d + 180 - e.bend)
    arrows = {"left": 180, "above": 90, "below": 270, "right": 0}
    initial = None
    if m.initial is not None:
        initial = max(arrows, key=lambda w: (_angle_gap(arrows[w], leaving[m.initial]),
                                             w == "left"))
        leaving[m.initial].append(arrows[initial])
    loops = {}
    for (src, dst) in m.edges:
        if src == dst:
            out = pos[src] - centre
            outward = math.degrees(math.atan2(out.imag, out.real)) if abs(out) > 1e-9 else 90
            loops[src] = max(range(0, 360, 15), key=lambda t: (
                min(_angle_gap(t, leaving[src]), 90), -_angle_gap(t, [outward])))
    return Layout(pos, loops, initial, _sides(m, pos, centre))


def _node(s: str) -> str:
    return f"q{s}"


def edge_path(lay: Layout, e: Edge, label: str) -> str:
    """The TikZ path from an edge's source node to its target, label included:
    a self loop where the layout found room, else straight or bent."""
    if e.src == e.dst:
        t = lay.loops[e.src]
        return (f"to[out={t + 20:.0f}, in={t - 20:.0f}, loop, min distance=8mm, looseness=7] "
                f"node[anchor={t + 180:.0f}] {{${label}$}}")
    bend = f"[bend left={e.bend}]" if e.bend else ""
    return f"to{bend} node[auto={lay.sides[(e.src, e.dst)]}] {{${label}$}}"


def tikz_head(theme: Theme, radius: float = RADIUS) -> list[str]:
    """The colour and tikzpicture opening shared by state diagrams."""
    return [tex_color("napkinaccent", theme.accent),
            "\\begin{tikzpicture}[>={Stealth[length=2.4mm]}, line width=0.7pt,"
            f" every state/.style={{minimum size={2 * radius:.2f}cm, line width=0.8pt,"
            " inner sep=1pt}, initial text={}, font=\\small]"]


class Fsm(Component):
    kind = "fsm"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        layout(Machine(spec), spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=self.info(spec), svg=await self.static_svg(spec, theme))

    @staticmethod
    def info(spec: dict[str, Any]) -> dict[str, Info]:
        m = Machine(spec)
        info = {}
        for s in m.states:
            head = ("initial state" if s == m.initial else "state") + f" {s}"
            if m.kind == "moore":
                head += f", output {m.outputs[s]}"
            if s in m.accepting:
                head += ", accepting"
            info[s] = Info(s, f"{head}: {m.row_text(s)}")
        for e in m.edges.values():
            on = ", ".join(e.labels)
            info[e.id] = Info(e.id, f"{e.src} → {e.dst} on {on}")
        return info

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        m = Machine(spec)
        lay = layout(m, spec)
        moore = m.kind == "moore"
        lines = tikz_head(theme)
        for s in m.states:
            opts = ["state"]
            if moore:
                opts.append("circle split")
            if s == m.initial:
                opts += ["initial", f"initial where={lay.initial}"]
            if s in m.accepting:
                opts.append("accepting")
            if m.active is not None and s == str(m.active):
                opts.append("fill=napkinaccent!25")
            text = f"${name_tex(s)}$"
            if moore:
                text += f" \\nodepart{{lower}} ${m.outputs[s]}$"
            p = lay.pos[s]
            lines.append(f"\\begin{{scope}}[napkin id={s}]\\node[{', '.join(opts)}] "
                         f"({_node(s)}) at ({p.real:.3f},{p.imag:.3f}) {{{text}}};"
                         "\\end{scope}")
        for (src, dst), e in m.edges.items():
            path = edge_path(lay, e, ",\\ ".join(e.labels))
            lines.append(f"\\begin{{scope}}[napkin id={e.id}]\\draw[->] ({_node(src)}) {path} "
                         f"({_node(dst)});\\end{{scope}}")
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)
