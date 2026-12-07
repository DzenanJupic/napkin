"""Where a label goes, decided before compiling: the corner of its anchor point
that keeps it clear of the lines, the labels placed before it and the frame.

Components give the scene in centimetres on the page (y up) and the label's
size as estimated from its TeX; candidates are TikZ anchors, in the order a
component prefers them. The layout check (`napkin.layout`) verifies the
compiled figure, so an estimate that's a little off is caught there.
"""

from __future__ import annotations

import cmath
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

EM = 0.316  # cm: an em of \small in a 10 pt document
INNER_SEP = 0.118  # cm: TikZ's inner sep (0.3333em of 10 pt) around a node's text

# Where a label's box lies relative to its anchor point, as a share of its size.
CORNERS = {"south west": (0, 0), "south east": (-1, 0), "north west": (0, -1),
           "north east": (-1, -1), "south": (-0.5, 0), "north": (-0.5, -1),
           "west": (0, -0.5), "east": (-1, -0.5), "center": (-0.5, -0.5)}
# The same as JSXGraph's text anchors (anchorX, anchorY).
BROWSER = {"south west": ("left", "bottom"), "south east": ("right", "bottom"),
           "north west": ("left", "top"), "north east": ("right", "top"),
           "south": ("middle", "bottom"), "north": ("middle", "top"),
           "west": ("left", "middle"), "east": ("right", "middle")}
ABOVE = ("south west", "south east", "north west", "north east")  # right of and above first
ABOVE_LEFT = ("south east", "south west", "north east", "north west")
# The anchor that puts a label towards each direction from its point, by angle.
_TOWARDS = ("west", "south west", "south", "south east", "east", "north east", "north",
            "north west")

_SPACING = re.compile(r"\\(?:[,;:! ]|q?quad|(?:math|text|operator)[a-z]*|left|right|displaystyle)")
_SYMBOL = re.compile(r"\\[A-Za-z]+")
_SCRIPT = re.compile(r"[_^](\{[^{}]*\}|.)")


def text_size(tex: str, em: float = EM) -> tuple[float, float]:
    """A TikZ node's size (cm) for math `tex`: characters at about half an em,
    scripts smaller, plus the inner sep around them."""
    tex = _SPACING.sub("", tex)
    scripts = "".join(m.group(1) for m in _SCRIPT.finditer(tex))
    base = _SCRIPT.sub("", tex)

    def count(s: str) -> int:
        return len(re.sub(r"[{}\s]", "", _SYMBOL.sub("x", s)))

    width = 0.52 * em * (count(base) + 0.7 * count(scripts))
    height = em * (1.0 + (0.25 if scripts else 0))
    return width + 2 * INNER_SEP, height + 2 * INNER_SEP


def around(direction: complex) -> list[str]:
    """The eight anchors, the one putting a label towards `direction` first, then
    the others by how far round from it they are."""
    angle = math.degrees(cmath.phase(direction))
    return sorted(_TOWARDS, key=lambda a: abs((_TOWARDS.index(a) * 45 - angle + 180) % 360 - 180))


@dataclass
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def area(self) -> float:
        return max(self.x1 - self.x0, 0) * max(self.y1 - self.y0, 0)

    def inset(self, d: float) -> Box:
        return Box(self.x0 + d, self.y0 + d, self.x1 - d, self.y1 - d)

    def intersection(self, other: Box) -> float:
        return Box(max(self.x0, other.x0), max(self.y0, other.y0),
                   min(self.x1, other.x1), min(self.y1, other.y1)).area


def label_box(at: tuple[float, float], size: tuple[float, float], anchor: str) -> Box:
    fx, fy = CORNERS[anchor]
    x, y = at[0] + fx * size[0], at[1] + fy * size[1]
    return Box(x, y, x + size[0], y + size[1])


@dataclass
class Scene:
    """What labels must stay clear of: lines (polylines, NaN breaks them), the
    labels placed so far and, if given, the frame they must stay inside."""

    frame: Box | None = None
    lines: list[np.ndarray] = field(default_factory=list)
    labels: list[Box] = field(default_factory=list)

    def add_line(self, points: np.ndarray) -> None:
        if len(points) > 1:
            self.lines.append(np.asarray(points, dtype=float))

    def place(self, candidates: Sequence[tuple[tuple[float, float], str]],
              size: tuple[float, float]) -> tuple[int, str]:
        """The first of the candidates (point, anchor) with the least in its way,
        as its index and anchor; it then counts as a label."""
        boxes = [label_box(at, size, anchor) for at, anchor in candidates]
        costs = [round(self.cost(b), 2) for b in boxes]
        best = costs.index(min(costs))
        self.labels.append(boxes[best])
        return best, candidates[best][1]

    def cost(self, box: Box) -> float:
        """How much is in the way: the length of line through the text (the box
        without its inner sep) per box diagonal, plus the shares of the box
        covered by other labels or outside the frame."""
        text = box.inset(INNER_SEP)
        diagonal = float(np.hypot(text.x1 - text.x0, text.y1 - text.y0)) or 1.0
        cost = sum(inside_length(line, text) for line in self.lines) / diagonal
        area = box.area or 1.0
        cost += sum(box.intersection(other) for other in self.labels) / area
        if self.frame is not None:
            cost += (area - box.intersection(self.frame)) / area
        return cost


def inside_length(points: np.ndarray, box: Box) -> float:
    """The length of the polyline inside the box (Liang–Barsky per segment)."""
    p, d = points[:-1], np.diff(points, axis=0)
    t0, t1 = np.zeros(len(d)), np.ones(len(d))
    with np.errstate(divide="ignore", invalid="ignore"):
        for edge, dist in ((-d[:, 0], p[:, 0] - box.x0), (d[:, 0], box.x1 - p[:, 0]),
                           (-d[:, 1], p[:, 1] - box.y0), (d[:, 1], box.y1 - p[:, 1])):
            t = dist / edge
            t0 = np.where(edge < 0, np.maximum(t0, t), t0)
            t1 = np.where(edge > 0, np.minimum(t1, t), t1)
            t1 = np.where((edge == 0) & (dist < 0), -1.0, t1)  # parallel and outside
    length = np.clip(t1 - t0, 0, None) * np.hypot(d[:, 0], d[:, 1])
    return float(np.nansum(length))
