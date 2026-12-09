"""venn: Venn diagrams of up to three sets, laid out from their relations.

The spec says which sets exist and what is known about them, in the notation of
the text: `(A ∪ B) ∩ C = ∅`, `B ⊆ A`. napkin finds circles whose regions are
exactly the ones those statements allow (every other region is drawn with room
to spare), so a disjoint pair never touches and a subset never pokes out.
Shaded regions and labels inside regions are set expressions as well.

A region is a bitmask over the sets (bit i: inside set i); mask 0 is the part of
the universe outside every circle, which a Venn diagram always shows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

UNIT = 1.15  # cm per layout unit (a lone circle has radius 1)
MARGIN = 0.45  # layout units between the circles and the universe's box
MIN_AREA = 0.35  # a region that exists gets at least this much area (a unit circle: π)
GAP = 0.3  # between disjoint circles, and between a subset and its superset's rim
GRID = 120  # samples per axis while optimizing (verification uses a finer grid)
EXTENT = 5.0  # the optimizer's sampling window: [-EXTENT, EXTENT]²
CLEAR = 0.12  # a region that must not exist stays empty with circles this much larger

EMPTY = {"∅", "\\emptyset", "\\varnothing", "emptyset", "{}"}
UNIVERSE = {"Ω", "\\Omega", "Omega", "omega"}
INTERSECT = ("∩", "\\cap", "&")
UNION = ("∪", "\\cup", "|")
MINUS = ("\\setminus", "\\")
COMPLEMENT_POST = ("^{\\mathsf{c}}", "^{\\mathsf{C}}", "^\\mathsf{c}", "^\\mathsf{C}",
                   "^{c}", "^{C}", "^c", "^C", "ᶜ", "'")
COMPLEMENT_PRE = ("~", "¬", "\\neg", "\\lnot")
SUBSET = ("⊆", "\\subseteq", "⊂", "\\subset", "<=")
NOT_EQUAL = ("≠", "\\neq", "\\ne", "!=")


@dataclass
class Circle:
    x: float
    y: float
    r: float


class SetExpr:
    """A set expression over the diagram's sets, evaluated to the regions it covers."""

    def __init__(self, text: str, names: list[str], where: str):
        self.text, self.names, self.where = str(text), names, where
        self.src = re.sub(r"\\left|\\right|\\big|\\Big", "", self.text)
        self.i = 0
        regions = self._union()
        self._space()
        if self.i < len(self.src):
            self._fail(f"unexpected `{self.src[self.i:]}`")
        self.regions = regions

    # recursive descent: union/minus < intersection < complement < atom
    def _union(self) -> frozenset[int]:
        left = self._intersection()
        while True:
            if self._take(UNION):
                left = left | self._intersection()
            elif self._take(MINUS):
                left = left - self._intersection()
            else:
                return left

    def _intersection(self) -> frozenset[int]:
        left = self._unary()
        while self._take(INTERSECT):
            left = left & self._unary()
        return left

    def _unary(self) -> frozenset[int]:
        if self._take(COMPLEMENT_PRE):
            return self._all() - self._unary()
        value = self._atom()
        while self._take(COMPLEMENT_POST):
            value = self._all() - value
        return value

    def _atom(self) -> frozenset[int]:
        self._space()
        if self._take(("(", "\\{", "{")) is not None:
            if self.src[self.i - 1] == "{" and self.src.startswith("}", self.i):
                self.i += 1
                return frozenset()  # {} is the empty set
            value = self._union()
            if self._take((")", "\\}", "}")) is None:
                self._fail("a parenthesis is not closed")
            return value
        for word in sorted(EMPTY | UNIVERSE, key=len, reverse=True):
            if self.src.startswith(word, self.i) and not self._word_continues(len(word)):
                self.i += len(word)
                return frozenset() if word in EMPTY else self._all()
        m = re.compile(r"[A-Za-z][A-Za-z0-9_]*").match(self.src, self.i)
        if not m:
            self._fail("expected a set name, ∅ or Ω" + (f" at `{self.src[self.i:]}`"
                                                           if self.i < len(self.src) else ""))
        name = m.group(0)
        if name not in self.names:
            self._fail(f"`{name}` is not one of the sets ({', '.join(self.names)})")
        self.i = m.end()
        bit = 1 << self.names.index(name)
        return frozenset(r for r in self._all() if r & bit)

    def _word_continues(self, n: int) -> bool:
        nxt = self.src[self.i + n:self.i + n + 1]
        return nxt.isalnum() or nxt == "_"

    def _all(self) -> frozenset[int]:
        return frozenset(range(1 << len(self.names)))

    def _space(self) -> None:
        while self.i < len(self.src) and self.src[self.i] in " \t":
            self.i += 1

    def _take(self, tokens: tuple[str, ...]) -> str | None:
        self._space()
        for tok in sorted(tokens, key=len, reverse=True):
            if self.src.startswith(tok, self.i):
                if tok[-1].isalpha() and self._word_continues(len(tok)):
                    continue  # \cap is not the start of \capital
                self.i += len(tok)
                return tok
        return None

    def _fail(self, message: str) -> None:
        raise SpecError(f"`{self.text}`: {message}", self.where)


def _statement(text: str, names: list[str], where: str) -> tuple[set[int], set[int]]:
    """A `given` statement -> (regions that must be empty, regions of which one must exist)."""
    src = str(text)
    for op in SUBSET:
        if op in src:
            lhs, rhs = src.split(op, 1)
            a, b = SetExpr(lhs, names, where).regions, SetExpr(rhs, names, where).regions
            return set(a - b), set()
    for op in NOT_EQUAL:
        if op in src:
            lhs, rhs = src.split(op, 1)
            a, b = SetExpr(lhs, names, where).regions, SetExpr(rhs, names, where).regions
            return set(), set(a ^ b)
    if "=" not in src:
        raise SpecError(f"`{src}`: expected a statement like `A ∩ C = ∅`, `B ⊆ A` or "
                        "`A ∪ B ≠ Ω`", where)
    lhs, rhs = src.split("=", 1)
    a, b = SetExpr(lhs, names, where).regions, SetExpr(rhs, names, where).regions
    return set(a ^ b), set()


class Diagram:
    """The checked spec and its circles."""

    def __init__(self, spec: dict[str, Any]):
        raw = spec["sets"]
        if isinstance(raw, list):
            raw = {str(n): None for n in raw}
        self.names = [str(n) for n in raw]
        if not 1 <= len(self.names) <= 3:
            raise SpecError("draws one to three sets with circles", "sets")
        self.labels = {n: (str(v) if v is not None else n) for n, v in raw.items()}
        self.universe = spec.get("universe", "\\Omega")
        everything = set(range(1 << len(self.names)))
        self.empty: set[int] = set()
        wanted: list[tuple[str, set[int]]] = []
        for k, text in enumerate(spec.get("given", [])):
            empty, exists = _statement(text, self.names, f"given[{k}]")
            self.empty |= empty
            if exists:
                wanted.append((str(text), exists))
        if 0 in self.empty:
            raise SpecError("a Venn diagram always shows the part of Ω outside every set; "
                            "a statement that fills Ω (`A ∪ B = Ω`) can't be drawn", "given")
        self.exists = everything - self.empty - {0}
        for text, regions in wanted:
            if not regions - self.empty:
                raise SpecError(f"`{text}` contradicts the other statements", "given")
        for name in self.names:
            bit = 1 << self.names.index(name)
            if not any(r & bit for r in self.exists):
                raise SpecError(f"the statements leave `{name}` empty", "given")
        for i, a in enumerate(self.names):
            for j, b in enumerate(self.names[i + 1:], i + 1):
                if self._only(i, j) == set() and self._only(j, i) == set():
                    raise SpecError(f"`{a}` and `{b}` are equal: draw one of them",
                                    "given")
        self.shade = self._regions(spec.get("shade", []), "shade")
        self.region_labels: list[tuple[str, frozenset[int], str]] = []
        for text, label in (spec.get("regions") or {}).items():
            regions = SetExpr(text, self.names, f"regions.{text}").regions - self.empty
            if not regions:
                raise SpecError(f"`{text}` is empty in this diagram", f"regions.{text}")
            self.region_labels.append((str(text), frozenset(regions), str(label)))
        self.circles = layout(self)

    def _only(self, i: int, j: int) -> set[int]:
        """Existing regions inside set i but outside set j."""
        return {r for r in self.exists if r >> i & 1 and not r >> j & 1}

    def _regions(self, items: Any, where: str) -> list[tuple[str, frozenset[int]]]:
        if isinstance(items, str):
            items = [items]
        out = []
        for k, text in enumerate(items):
            regions = SetExpr(text, self.names, f"{where}[{k}]").regions - self.empty
            out.append((str(text), frozenset(regions)))
        return out

    def relation(self, i: int, j: int) -> str:
        """disjoint | subset (i ⊆ j) | superset | overlap."""
        both = {r for r in self.exists if r >> i & 1 and r >> j & 1}
        if not both:
            return "disjoint"
        if not self._only(i, j):
            return "subset"
        if not self._only(j, i):
            return "superset"
        return "overlap"


# -- layout ------------------------------------------------------------------------------

def _grid(n: int, extent: float = EXTENT) -> tuple[np.ndarray, np.ndarray, float]:
    axis = np.linspace(-extent, extent, n)
    gx, gy = np.meshgrid(axis, axis)
    return gx.ravel(), gy.ravel(), (axis[1] - axis[0]) ** 2


def _masks(c: np.ndarray, gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    m = np.zeros(gx.shape, dtype=np.int64)
    for i in range(len(c) // 3):
        x, y, r = c[3 * i:3 * i + 3]
        m |= (((gx - x) ** 2 + (gy - y) ** 2) < r * r).astype(np.int64) << i
    return m


def _penalty(c: np.ndarray, d: Diagram, rel: dict[tuple[int, int], str],
             depth: list[int], grid: tuple[np.ndarray, np.ndarray, float]) -> float:
    gx, gy, cell = grid
    n = len(d.names)
    area = np.bincount(_masks(c, gx, gy), minlength=1 << n) * cell
    grown = c.copy()
    grown[2::3] += CLEAR  # the coarse grid can't miss a sliver this way
    excess = np.bincount(_masks(grown, gx, gy), minlength=1 << n) * cell
    p = 0.0
    for r in range(1, 1 << n):
        if r in d.exists:
            p += 10 * max(0.0, MIN_AREA - area[r])
        else:
            p += 50 * excess[r]
    for (i, j), kind in rel.items():
        xi, yi, ri = c[3 * i:3 * i + 3]
        xj, yj, rj = c[3 * j:3 * j + 3]
        dist = float(np.hypot(xi - xj, yi - yj))
        if kind == "disjoint":
            p += 20 * max(0.0, ri + rj + GAP - dist)
        elif kind == "subset":
            p += 20 * max(0.0, dist + ri + GAP - rj)
        elif kind == "superset":
            p += 20 * max(0.0, dist + rj + GAP - ri)
        else:  # crossing circles, with a lens and both crescents clearly there
            p += 5 * max(0.0, dist - (ri + rj - 0.6)) + 5 * max(0.0, abs(ri - rj) + 0.6 - dist)
    for i in range(n):
        r = c[3 * i + 2]
        p += 0.1 * (r - 0.6 ** depth[i]) ** 2 + 20 * max(0.0, 0.3 - r)
    centre = c.reshape(n, 3)[:, :2].mean(axis=0)
    return p + 0.02 * float(centre @ centre)


def _start(d: Diagram, rel: dict[tuple[int, int], str], depth: list[int],
           spread: float) -> np.ndarray:
    n = len(d.names)
    triple_empty = n == 3 and 7 not in d.exists and all(k == "overlap" for k in rel.values())
    # Three crossing circles without a common point: big ones, just over √3 r apart.
    scale = 1.4 if triple_empty else 1.0
    target = {"overlap": 1.75 if triple_empty else 1.2, "disjoint": 2.5,
              "subset": 0.2, "superset": 0.2}
    dist = {k: target[v] * spread * scale for k, v in rel.items()}
    radii = [scale * 0.6 ** k for k in depth]
    pos = [(0.0, 0.0)]
    if n >= 2:
        pos.append((dist[(0, 1)], 0.0))
    if n == 3:
        d01, d02, d12 = max(dist[(0, 1)], 1e-3), dist[(0, 2)], dist[(1, 2)]
        x = (d02 ** 2 - d12 ** 2 + d01 ** 2) / (2 * d01)
        pos.append((x, float(np.sqrt(max(d02 ** 2 - x ** 2, 0.04)))))
    return np.array([v for (x, y), r in zip(pos, radii) for v in (x, y, r)], dtype=float)


def _search(c: np.ndarray, cost) -> tuple[np.ndarray, float]:
    """Pattern search: try each coordinate ± step, halve the step when nothing helps."""
    best = cost(c)
    step = 0.4
    while step > 0.01:
        improved = False
        for k in range(len(c)):
            for sign in (1, -1):
                trial = c.copy()
                trial[k] += sign * step
                value = cost(trial)
                if value < best - 1e-9:
                    c, best, improved = trial, value, True
        if not improved:
            step /= 2
    return c, best


def layout(d: Diagram) -> list[Circle]:
    n = len(d.names)
    rel = {(i, j): d.relation(i, j) for i in range(n) for j in range(i + 1, n)}
    depth = [sum(1 for j in range(n) if j != i and
                 (rel.get((i, j)) == "subset" or rel.get((j, i)) == "superset"))
             for i in range(n)]
    grid = _grid(GRID)

    def cost(c: np.ndarray) -> float:
        return _penalty(c, d, rel, depth, grid)

    best, best_cost = None, np.inf
    for spread in (1.0, 1.03, 0.85, 1.2):
        c, value = _search(_start(d, rel, depth, spread), cost)
        if value < best_cost:
            best, best_cost = c, value
        if value < 1e-6:
            break
    assert best is not None
    circles = _orient([Circle(*best[3 * i:3 * i + 3]) for i in range(n)])
    _verify(d, circles, rel)
    return circles


def _orient(circles: list[Circle]) -> list[Circle]:
    """Turn the picture as one would draw it: an elongated arrangement lies flat with
    the sets in reading order; three crossing circles have the third at the bottom."""
    pts = np.array([[k.x, k.y] for k in circles])
    pts -= pts.mean(axis=0)
    if len(pts) >= 2:
        _, spread, axes = np.linalg.svd(pts)
        if len(pts) == 2 or spread[0] > 1.15 * spread[1]:
            a = -np.arctan2(axes[0, 1], axes[0, 0])
            pts = pts @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
            if pts[0, 0] > pts[-1, 0]:
                pts[:, 0] *= -1
        elif pts[2, 1] > (pts[0, 1] + pts[1, 1]) / 2:
            pts[:, 1] *= -1
            if pts[0, 0] > pts[1, 0]:
                pts[:, 0] *= -1
    return [Circle(float(x), float(y), k.r) for (x, y), k in zip(pts, circles)]


def _verify(d: Diagram, circles: list[Circle], rel: dict[tuple[int, int], str]) -> None:
    gx, gy, cell = _grid(400)
    c = np.array([v for k in circles for v in (k.x, k.y, k.r)])
    area = np.bincount(_masks(c, gx, gy), minlength=1 << len(d.names)) * cell
    bad = [r for r in range(1, 1 << len(d.names))
           if (r in d.exists and area[r] < 0.12) or (r not in d.exists and area[r] > 0)]
    for (i, j), kind in rel.items():
        a, b = circles[i], circles[j]
        dist = float(np.hypot(a.x - b.x, a.y - b.y))
        if (kind == "disjoint" and dist < a.r + b.r) or (kind == "subset" and dist + a.r > b.r) \
                or (kind == "superset" and dist + b.r > a.r):
            bad.append(-1)
    if bad:
        raise SpecError("these statements can't be drawn with circles; draw the sets "
                        "with `tikz`", "given")


# -- drawing -----------------------------------------------------------------------------

def _spot(d: Diagram, regions: frozenset[int], box: tuple[float, float, float, float]
          ) -> tuple[float, float]:
    """The point of the regions farthest from every boundary (where a label fits best)."""
    x0, y0, x1, y1 = box
    ax, ay = np.linspace(x0, x1, 240), np.linspace(y0, y1, 240)
    gx, gy = (v.ravel() for v in np.meshgrid(ax, ay))
    c = np.array([v for k in d.circles for v in (k.x, k.y, k.r)])
    inside = np.isin(_masks(c, gx, gy), list(regions))
    room = np.minimum.reduce([gx - x0, x1 - gx, gy - y0, y1 - gy]
                             + [np.abs(np.hypot(gx - k.x, gy - k.y) - k.r) for k in d.circles])
    room = np.where(inside, room, -np.inf)
    k = int(np.argmax(room))
    return float(gx[k]), float(gy[k])


def _box(d: Diagram) -> tuple[float, float, float, float]:
    x0 = min(k.x - k.r for k in d.circles) - MARGIN
    x1 = max(k.x + k.r for k in d.circles) + MARGIN
    y0 = min(k.y - k.r for k in d.circles) - MARGIN
    y1 = max(k.y + k.r for k in d.circles) + MARGIN
    if any(0 in regions for _, regions, _ in d.region_labels):
        x1 += 0.8  # room for a label outside every set
    return x0, y0, x1, y1


def _f(v: float) -> str:
    return f"{v * UNIT:.3f}"


class Venn(Component):
    kind = "venn"
    layout_hint = "label fewer regions, or shorten the labels"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Diagram(spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        d = Diagram(spec)
        info: dict[str, Info] = {}
        given = [str(s) for s in spec.get("given", [])]
        for name in d.names:
            i = d.names.index(name)
            lines = [f"{d.relation(i, j)} {d.names[j]}".replace("subset", "⊆")
                     .replace("superset", "⊇") for j in range(len(d.names)) if j != i]
            info[name] = Info(name, f"set {name}", lines)
        if d.shade:
            info["shade"] = Info("shaded", ", ".join(t for t, _ in d.shade))
        info["universe"] = Info("universe", f"Ω ({len(d.names)} sets)", given)
        return Rendered(info=info, svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        d = Diagram(spec)
        x0, y0, x1, y1 = box = _box(d)
        rect = f"({_f(x0)}, {_f(y0)}) rectangle ({_f(x1)}, {_f(y1)})"
        out = [tex_color("napkinaccent", theme.accent), tex_color("napkinhelper", theme.helper),
               "\\begin{tikzpicture}[font=\\small]"]
        if d.shade:
            out.append("\\begin{scope}[napkin id=shade]")
            for _, regions in d.shade:
                for r in sorted(regions):
                    out += self._region_fill(d, r, rect)
            out.append("\\end{scope}")
        for name, k in zip(d.names, d.circles):
            sx, sy = _spot(d, frozenset(r for r in d.exists if r >> d.names.index(name) & 1
                                        and bin(r).count("1") == 1) or
                           frozenset(r for r in d.exists if r >> d.names.index(name) & 1), box)
            out += [f"\\begin{{scope}}[napkin id={name}]",
                    f"\\draw[line width=0.8pt] ({_f(k.x)}, {_f(k.y)}) circle ({_f(k.r)});",
                    f"\\node at ({_f(sx)}, {_f(sy)}) {{${d.labels[name]}$}};",
                    "\\end{scope}"]
        out.append("\\begin{scope}[napkin id=universe]")
        out.append(f"\\draw[line width=0.8pt] {rect};")
        if d.universe:
            out.append(f"\\node[anchor=north east] at ({_f(x1)}, {_f(y1)}) {{${d.universe}$}};")
        out.append("\\end{scope}")
        for _, regions, label in d.region_labels:
            sx, sy = _spot(d, regions, box)
            out.append(f"\\node[text=napkinaccent] at ({_f(sx)}, {_f(sy)}) {{${label}$}};")
        out.append("\\end{tikzpicture}")
        return "\n".join(out)

    @staticmethod
    def _region_fill(d: Diagram, region: int, rect: str) -> list[str]:
        """One region: clipped to the circles it is in, and to the box minus each other."""
        out, depth = [], 0
        for i, k in enumerate(d.circles):
            circle = f"({_f(k.x)}, {_f(k.y)}) circle ({_f(k.r)})"
            if region >> i & 1:
                out += ["\\begin{scope}", f"\\clip {circle};"]
            else:
                out += ["\\begin{scope}[even odd rule]", f"\\clip {rect} {circle};"]
            depth += 1
        out.append(f"\\fill[napkinaccent!18] {rect};")
        out.append(f"\\fill[pattern=north east lines, pattern color=napkinaccent] {rect};")
        out += ["\\end{scope}"] * depth
        return out
