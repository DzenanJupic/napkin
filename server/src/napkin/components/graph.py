"""graph: the graph of a network, with a tree, fundamental loops and cut sets.

From the circuit's own netlist, every two-terminal part becomes an oriented
branch (from its first node to its second, the current's reference
direction) and wires and node aliases (`0_1`) contract into one node, drawn
where the schematic has it (the centre of its positions). `branches` gives
a graph without a circuit, laid out here: Kamada–Kawai or, for a planar
graph, a Tutte embedding, whichever has no crossings and evener branches.

The tree is given or, by default, a normal tree: voltage sources first,
then capacitors, resistors and inductors, current sources last. Each link
closes a fundamental loop, each tree branch cuts a fundamental cut set; a
click gives the KVL or KCL equation they stand for, a node its KCL.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations, pairwise
from typing import Any

from ..blocks import SpecError
from ..expr import name_tex
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered
from .circuit import parse_netlist

SCALE = 0.9  # cm per Lcapy unit (2.5 between neighbouring nodes)
SPREAD = 2.2  # cm, the mean branch length of a laid-out graph
MIN_EDGE = 1.8  # cm, its shortest branch: room for labels inside
PAIR_BEND = 45  # degrees the second of two parallel branches arcs away from the first,
MIN_BEND = 15  # at most, or half the angle to the next branch, but at least this
FAN_BEND = 40  # degrees between neighbours of three or more parallel branches
GROUP_CHORD = 1.75  # cm per gap between parallel branches: room for the labels
LABEL_OFFSET = 0.35  # cm from a branch to where its label's room is measured
ARC_LABEL = 0.3  # cm from an arc to its label's centre, roughly
PRIORITY = {"V": 0, "E": 0, "H": 0, "C": 1, "R": 2, "Z": 2, "Y": 2, "D": 2, "SW": 2,
            "L": 3, "I": 4, "G": 4, "F": 4}  # normal tree: lower first
SKIP = {"P", "O"}  # ports and open circuits: no branch
CONTROLLED = {"E", "G"}  # the output pair is the branch, the sensed pair is not
MAX_FACES = 12  # outer faces tried for a planar layout


Point = tuple[float, float]


@dataclass
class Branch:
    name: str
    tail: str
    head: str
    kind: str
    index: int


class _Union:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, a: str) -> str:
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def join(self, a: str, b: str) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.parent[rb] = ra
        return True


class NetworkGraph:
    def __init__(self, spec: dict[str, Any], theme: Theme):
        self.theme = theme
        self.branches: list[Branch] = []
        self.pos: dict[str, Point] = {}
        if "netlist" in spec:
            if "branches" in spec:
                raise SpecError("give `netlist` or `branches`, not both", "branches")
            self._from_netlist(spec["netlist"])
        elif "branches" in spec:
            self._from_branches(spec["branches"])
        else:
            raise SpecError("give the circuit's `netlist` or `branches`")
        self.nodes = list(self.pos) or \
            list(dict.fromkeys(n for b in self.branches for n in (b.tail, b.head)))
        clash = [n for n in self.nodes if n in {b.name for b in self.branches}]
        if clash:
            raise SpecError(f"`{clash[0]}` names a node and a branch", "branches")
        self.by_name = {b.name: b for b in self.branches}
        self.groups: dict[frozenset[str], list[Branch]] = {}
        for b in self.branches:
            self.groups.setdefault(frozenset((b.tail, b.head)), []).append(b)
        self._connected()
        pairs = [(b.tail, b.head) for b in self.branches]
        if not self.pos:
            self.pos = layout(self.nodes, pairs)
        elif _cost(self.pos, pairs)[0]:  # merged nodes landed on a branch: lay it out anew
            self.pos = min(self.pos, layout(self.nodes, pairs), key=lambda p: _cost(p, pairs))
        self._make_room()
        self.bends: dict[str, float] = {}  # straight while the bends are worked out
        self.bends = self._bends()
        self.tree = self._tree(spec.get("tree"))
        self.links = [b for b in self.branches if b.name not in self.tree]
        self.loop = self._pick(spec, "loop", self.links, "a link")
        self.cutset = self._pick(spec, "cutset", [self.by_name[t] for t in self.tree],
                                 "a tree branch")

    # -- building -----------------------------------------------------------------

    def _from_netlist(self, netlist: str) -> None:
        schematic = parse_netlist(netlist)
        nodes = schematic.sch.nodes
        union = _Union()
        for name in nodes:  # Lcapy's aliases: 0_1 is node 0
            union.join(_root(name), name)
        parts = []
        for part in schematic.parts.values():
            if part.type == "W":
                union.join(part.nodes[0], part.nodes[1])
            elif len(part.nodes) > 2 and part.type not in CONTROLLED:
                raise SpecError(f"{part.name} has more than two terminals: draw the graph of "
                                "its equivalent circuit", f"netlist line {part.line}")
            elif part.type not in SKIP and len(part.nodes) >= 2:
                parts.append(part)
        order = {name: k for k, name in enumerate(nodes)}
        members: dict[str, list[str]] = {}
        for name in nodes:
            members.setdefault(union.find(name), []).append(name)
        label = {}
        for names in members.values():  # ground first, else the first one named
            shown = min({_root(n) for n in names},
                        key=lambda r: (r != "0", order.get(r, len(order))))
            xs = [nodes[n].pos.x for n in names]
            ys = [nodes[n].pos.y for n in names]
            self.pos[shown] = (SCALE * sum(xs) / len(xs), SCALE * sum(ys) / len(ys))
            label.update({n: shown for n in names})
        for k, part in enumerate(parts):
            tail, head = label[part.nodes[0]], label[part.nodes[1]]
            if tail == head:
                raise SpecError(f"{part.name} is shorted: both ends are node {tail}",
                                f"netlist line {part.line}")
            self.branches.append(Branch(part.name, tail, head, part.type, k))

    def _from_branches(self, raw: dict[str, Any]) -> None:
        for k, (name, ends) in enumerate(raw.items()):
            tail, head = (str(e) for e in ends)
            if tail == head:
                raise SpecError("a branch needs two different nodes", f"branches.{name}")
            kind = next((p for p in sorted(PRIORITY, key=len, reverse=True)
                         if name.upper().startswith(p)), "R")
            self.branches.append(Branch(name, tail, head, kind, k))

    def _make_room(self) -> None:
        """Stretch the drawing until parallel branches have room for their labels."""
        stretch = max([GROUP_CHORD * (len(g) - 1) / math.dist(*(self.pos[n] for n in pair))
                       for pair, g in self.groups.items() if len(g) > 2] + [1.0])
        self.pos = {n: (stretch * x, stretch * y) for n, (x, y) in self.pos.items()}

    def _bends(self) -> dict[str, float]:
        """Degrees each branch bends to the left of its direction. Of two parallel
        branches the first is straight and the second arcs into the wider angle
        beside it; three or more fan out evenly."""
        bends = {b.name: 0.0 for b in self.branches}
        for group in self.groups.values():
            first, n = group[0], len(group)
            if n == 2:
                offset = 0.25 * math.dist(self.pos[first.tail], self.pos[first.head])
                left, right = ((round(self._free_angle(first, s)),
                                self._room(first, 0.5, s, offset)) for s in (1, -1))
                free, _ = max(left, right)
                bend = max(MIN_BEND, min(PAIR_BEND, free / 2))
                steps = [0.0, bend if left >= right else -bend]
            else:
                steps = [(k - (n - 1) / 2) * FAN_BEND for k in range(n)]
            for br, step in zip(group, steps):
                bends[br.name] = step if br.tail == first.tail else -step
        return bends

    def _free_angle(self, br: Branch, side: int) -> float:
        """Degrees from the branch to the next other one on its left (side +1) or
        right, the smaller of the angles at its two ends."""
        (x1, y1), (x2, y2) = self.pos[br.tail], self.pos[br.head]
        phi = math.atan2(y2 - y1, x2 - x1)

        def free(node: str, start: float, turn: int) -> float:
            x, y = self.pos[node]
            ends = {b.head if b.tail == node else b.tail for b in self.branches
                    if node in (b.tail, b.head) and {b.tail, b.head} != {br.tail, br.head}}
            return min((((math.atan2(self.pos[o][1] - y, self.pos[o][0] - x) - start) * turn)
                        % (2 * math.pi) for o in ends), default=2 * math.pi)

        return math.degrees(min(free(br.tail, phi, side), free(br.head, phi + math.pi, -side)))

    def _room(self, br: Branch, t: float, sign: int, offset: float) -> float:
        """The free space at a point beside the branch (straight, from its tail at
        t = 0; sign +1 to its left): the distance to the nearest node, other
        branch as drawn (arcs once bent) or arc label."""
        (x1, y1), (x2, y2) = self.pos[br.tail], self.pos[br.head]
        length = math.dist((x1, y1), (x2, y2))
        p = (x1 + t * (x2 - x1) - sign * offset * (y2 - y1) / length,
             y1 + t * (y2 - y1) + sign * offset * (x2 - x1) / length)
        others = [b for b in self.branches if {b.tail, b.head} != {br.tail, br.head}]
        lines = [_gap(p, a, z) for b in others for a, z in pairwise(self._path(b))]
        labels = [math.dist(p, self._arc_label(b)) for b in others if self.bends.get(b.name)]
        return min(lines + labels + [math.dist(p, q) for q in self.pos.values()],
                   default=math.inf)

    def _path(self, br: Branch) -> list[Point]:
        """The branch as drawn: its ends, or its arc (TikZ's bend: a cubic whose
        control points lie 0.3915 chords out at the bend angle) as a polyline."""
        a, z = self.pos[br.tail], self.pos[br.head]
        bend = math.radians(self.bends.get(br.name, 0.0))
        if not bend:
            return [a, z]
        phi, d = math.atan2(z[1] - a[1], z[0] - a[0]), 0.3915 * math.dist(a, z)
        b = (a[0] + d * math.cos(phi + bend), a[1] + d * math.sin(phi + bend))
        c = (z[0] + d * math.cos(phi + math.pi - bend), z[1] + d * math.sin(phi + math.pi - bend))
        return [tuple(  # type: ignore[misc]
            (1 - t) ** 3 * a[i] + 3 * (1 - t) ** 2 * t * b[i] + 3 * (1 - t) * t ** 2 * c[i]
            + t ** 3 * z[i] for i in (0, 1)) for t in (k / 8 for k in range(9))]

    def _arc_label(self, br: Branch) -> Point:
        """Roughly where an arc's label sits: beside its middle, outside."""
        (mx, my), (x1, y1), (x2, y2) = self._path(br)[4], self.pos[br.tail], self.pos[br.head]
        side = (1 if self.bends[br.name] > 0 else -1) * ARC_LABEL / math.dist((x1, y1), (x2, y2))
        return mx - side * (y2 - y1), my + side * (x2 - x1)

    def _connected(self) -> None:
        union = _Union()
        for b in self.branches:
            union.join(b.tail, b.head)
        roots = {union.find(n) for n in self.nodes}
        if len(roots) > 1:
            raise SpecError(f"the graph falls apart into {len(roots)} pieces: connect them")

    def _tree(self, given: list[str] | None) -> list[str]:
        union = _Union()
        n = len(self.nodes)
        if given is None:
            out = []
            for b in sorted(self.branches, key=lambda b: (PRIORITY.get(b.kind, 2), b.index)):
                if union.join(b.tail, b.head):
                    out.append(b.name)
            return sorted(out, key=lambda t: self.by_name[t].index)
        for name in given:
            if name not in self.by_name:
                raise SpecError(f"`{name}` is not a branch (branches: "
                                f"{', '.join(b.name for b in self.branches)})", "tree")
            b = self.by_name[name]
            if not union.join(b.tail, b.head):
                raise SpecError(f"{name} closes a loop with the tree branches before it", "tree")
        if len(given) != n - 1:
            raise SpecError(f"a tree of {n} nodes has {n - 1} branches, not {len(given)}",
                            "tree")
        return list(given)

    def _pick(self, spec: dict[str, Any], key: str, allowed: list[Branch], what: str) \
            -> str | None:
        name = spec.get(key)
        if name is None:
            return None
        if name not in {b.name for b in allowed}:
            raise SpecError(f"`{name}` is not {what} (those are "
                            f"{', '.join(b.name for b in allowed) or 'none'})", key)
        return name

    # -- loops and cut sets ---------------------------------------------------------

    def _tree_path(self, start: str, goal: str) -> list[tuple[Branch, int]]:
        """Tree branches from start to goal, each with +1 when walked tail to head."""
        adj: dict[str, list[Branch]] = {n: [] for n in self.nodes}
        for t in self.tree:
            b = self.by_name[t]
            adj[b.tail].append(b)
            adj[b.head].append(b)
        came: dict[str, tuple[str, Branch] | None] = {start: None}
        queue = [start]
        while queue:
            u = queue.pop(0)
            for b in adj[u]:
                v = b.head if b.tail == u else b.tail
                if v not in came:
                    came[v] = (u, b)
                    queue.append(v)
        path: list[tuple[Branch, int]] = []
        v = goal
        while came[v] is not None:
            u, b = came[v]  # type: ignore[misc]
            path.append((b, 1 if b.tail == u else -1))
            v = u
        return path[::-1]

    def fundamental_loop(self, link: str) -> list[tuple[Branch, int]]:
        """The link, then back through the tree from its head to its tail."""
        b = self.by_name[link]
        return [(b, 1), *self._tree_path(b.head, b.tail)]

    def fundamental_cutset(self, branch: str) -> list[tuple[Branch, int]]:
        """The branches between the two halves the tree falls into without `branch`,
        +1 when they run the same way as it (from its tail's half to its head's)."""
        t = self.by_name[branch]
        union = _Union()
        for name in self.tree:
            if name != branch:
                union.join(self.by_name[name].tail, self.by_name[name].head)
        tail_side = union.find(t.tail)
        out = [(t, 1)]
        for b in self.branches:
            if b is t:
                continue
            a, z = union.find(b.tail) == tail_side, union.find(b.head) == tail_side
            if a != z:
                out.append((b, 1 if a else -1))
        return out

    # -- what the user sees ---------------------------------------------------------

    def _equation(self, terms: list[tuple[Branch, int]], letter: str) -> str:
        if all(sign < 0 for _, sign in terms):
            terms = [(b, 1) for b, _ in terms]
        text = ""
        for b, sign in sorted(terms, key=lambda t: -t[1]):
            sym = f"{letter}_{b.name}"
            text += sym if not text else f" + {sym}" if sign > 0 else f" - {sym}"
        return f"{text} = 0"

    def info(self) -> dict[str, Info]:
        u = "u" if self.theme.symbols == "iec" else "v"
        n, b = len(self.nodes), len(self.branches)
        counts = (f"{n} nodes, {b} branches: {n - 1} tree branches (independent node "
                  f"equations), {b - n + 1} links (independent loops)")
        out: dict[str, Info] = {}
        for node in self.nodes:
            terms = [(br, 1 if br.tail == node else -1) for br in self.branches
                     if node in (br.tail, br.head)]
            out[node] = Info(node, f"node {node}: {self._equation(terms, 'i')} (KCL, leaving "
                             "currents +)", lines=[counts])
        for br in self.branches:
            if br.name in self.tree:
                terms = self.fundamental_cutset(br.name)
                what = (f"tree branch {br.name}: fundamental cut set "
                        f"{', '.join(t.name for t, _ in terms)}: {self._equation(terms, 'i')}")
            else:
                terms = self.fundamental_loop(br.name)
                what = (f"link {br.name}: fundamental loop "
                        f"{', '.join(t.name for t, _ in terms)}: {self._equation(terms, u)}")
            out[br.name] = Info(br.name, what)
        return out

    def tex(self) -> str:
        lit = {t.name for t, _ in self.fundamental_loop(self.loop)} if self.loop else set()
        if self.cutset:
            lit |= {t.name for t, _ in self.fundamental_cutset(self.cutset)}
        lines = [tex_color("napkinaccent", self.theme.accent),
                 "\\begin{tikzpicture}[",
                 "  branch/.style={postaction={decorate}, decoration={markings,",
                 "    mark=at position 0.55 with {\\arrow{Stealth[length=2.4mm]}}}},",
                 "  tree/.style={line width=1.3pt}, link/.style={dashed},",
                 "  lit/.style={draw=napkinaccent, text=napkinaccent, line width=1.6pt}]"]
        for br in self.branches:
            style = ["branch", "tree" if br.name in self.tree else "link"]
            if br.name in lit:
                style.append("lit")
            lines += [f"\\begin{{scope}}[napkin id={br.name}]",
                      self._edge(br, style),
                      "\\end{scope}"]
        for node, (x, y) in self.pos.items():
            lines += [f"\\begin{{scope}}[napkin id={node}]",
                      f"\\fill ({x:.3f},{y:.3f}) circle (2.2pt) node[anchor="
                      f"{self._label_angle(node) + 180:.0f}, inner sep=3pt] "
                      f"{{${name_tex(node)}$}};", "\\end{scope}"]
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def _label_angle(self, node: str) -> float:
        """The middle of the widest gap between the node's branches, in degrees."""
        x, y = self.pos[node]
        angles = sorted({math.atan2(self.pos[o][1] - y, self.pos[o][0] - x)
                         for br in self.branches if node in (br.tail, br.head)
                         for o in [br.head if br.tail == node else br.tail]})
        gaps = [(b - a, a) for a, b in zip(angles, [*angles[1:], angles[0] + 2 * math.pi])]
        width, start = max(gaps)
        return math.degrees(start + width / 2)

    def _edge(self, br: Branch, style: list[str]) -> str:
        (x1, y1), (x2, y2) = self.pos[br.tail], self.pos[br.head]
        label = f"${name_tex(br.name)}$"
        a, z = f"({x1:.3f},{y1:.3f})", f"({x2:.3f},{y2:.3f})"
        opts = ", ".join(style)
        if bend := self.bends[br.name]:  # its label outside the arc
            side = "left" if bend > 0 else "right"
            return (f"\\draw[{opts}] {a} to[bend {side}={abs(bend):.0f}] "
                    f"node[midway, auto={side}, inner sep=2pt, font=\\small] {{{label}}} {z};")
        # straight: the label where there is most room, not where a parallel one arcs
        arcs = {(1 if bend > 0 else -1) * (1 if b.tail == br.tail else -1)
                for b in self.groups[frozenset((br.tail, br.head))]
                if (bend := self.bends[b.name])}
        signs = [s for s in (1, -1) if s not in arcs] or [1, -1]
        t, sign = max(((t, s) for t in (0.5, 0.3, 0.7) for s in signs),
                      key=lambda c: self._room(br, *c, LABEL_OFFSET) * (1 if c[0] == 0.5 else 0.8))
        length = math.dist((x1, y1), (x2, y2))
        angle = math.degrees(math.atan2(sign * (x2 - x1), -sign * (y2 - y1))) if length else 90
        return (f"\\draw[{opts}] {a} -- {z} node[pos={t}, anchor={angle + 180:.0f}, "
                f"inner sep=2pt, font=\\small] {{{label}}};")


def _root(node: str) -> str:
    """The node an Lcapy name stands for: `0_1` is 0, `_3` is itself."""
    return node if node.startswith("_") else node.split("_")[0]


# -- layout -----------------------------------------------------------------------


def layout(nodes: list[str], pairs: list[tuple[str, str]]) -> dict[str, Point]:
    """A straight-line drawing: Kamada–Kawai, or for a planar graph a Tutte
    embedding (each face tried as the outer one), whichever is cleanest."""
    import networkx as nx

    if len(nodes) == 2:
        return {nodes[0]: (0.0, 0.0), nodes[1]: (SPREAD, 0.0)}
    g = nx.Graph(pairs)
    candidates = [nx.kamada_kawai_layout(g)]
    planar, embedding = nx.check_planarity(g)
    if planar:
        candidates += [_tutte(g, face) for face in _faces(embedding)[:MAX_FACES]]
    best = min(candidates, key=lambda p: _cost(p, pairs))
    lengths = [math.dist(best[a], best[b]) for a, b in g.edges]
    scale = max(SPREAD * len(lengths) / sum(lengths), MIN_EDGE / min(lengths))
    return {n: (scale * float(best[n][0]), scale * float(best[n][1])) for n in nodes}


def _faces(embedding: Any) -> list[list[str]]:
    """The faces of a planar embedding with no node twice, largest first."""
    seen: set[tuple[str, str]] = set()
    faces = []
    for v, w in embedding.edges():
        if (v, w) not in seen:
            face = embedding.traverse_face(v, w, mark_half_edges=seen)
            if len(set(face)) == len(face):
                faces.append(face)
    return sorted(faces, key=len, reverse=True)


def _tutte(g: Any, face: list[str]) -> dict[str, Point]:
    """The outer face on a regular polygon, every other node at the centre of
    its neighbours: no crossings for a 3-connected planar graph."""
    import numpy as np

    pos = {n: (math.cos(math.pi / 2 + 2 * math.pi * k / len(face)),
               math.sin(math.pi / 2 + 2 * math.pi * k / len(face)))
           for k, n in enumerate(face)}
    inner = [n for n in g if n not in pos]
    if inner:
        index = {n: k for k, n in enumerate(inner)}
        a = np.zeros((len(inner), len(inner)))
        b = np.zeros((len(inner), 2))
        for n in inner:
            a[index[n], index[n]] = g.degree(n)
            for m in g[n]:
                if m in index:
                    a[index[n], index[m]] -= 1
                else:
                    b[index[n]] += pos[m]
        solved = np.linalg.lstsq(a, b, rcond=None)[0]
        pos |= {n: (float(solved[index[n], 0]), float(solved[index[n], 1])) for n in inner}
    return pos


def _cost(pos: dict[str, Any], pairs: list[tuple[str, str]]) -> tuple[int, float]:
    """(crossings and nodes on or at other nodes or branches, length spread)."""
    edges = list({frozenset(p): p for p in pairs}.values())
    lengths = [math.dist(pos[a], pos[b]) for a, b in edges]
    unit = sum(lengths) / len(lengths)
    hard = sum(1 for (a, b), (c, d) in combinations(edges, 2)
               if not {a, b} & {c, d} and _cross(pos[a], pos[b], pos[c], pos[d]))
    hard += sum(1 for n in pos for a, b in edges
                if n not in (a, b) and _gap(pos[n], pos[a], pos[b]) < 0.15 * unit)
    hard += sum(1 for m, n in combinations(pos, 2) if math.dist(pos[m], pos[n]) < 0.3 * unit)
    return hard, max(lengths) / max(min(lengths), 1e-9)


def _cross(p: Any, q: Any, r: Any, s: Any) -> bool:
    def side(a: Any, b: Any, c: Any) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    return side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0


def _gap(n: Any, a: Any, b: Any) -> float:
    """The distance from n to the segment ab."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((n[0] - a[0]) * dx + (n[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(n, (a[0] + t * dx, a[1] + t * dy))


class Graph(Component):
    kind = "graph"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        NetworkGraph(spec, Theme())
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        return Rendered(info=NetworkGraph(spec, theme).info(),
                        svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return NetworkGraph(spec, theme).tex()
