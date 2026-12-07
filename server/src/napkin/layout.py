"""Label clashes in a compiled figure, found on its SVG so an agent hears about
them as text and never needs to look at a picture.

A figure is what napkin compiled with LaTeX and dvisvgm. A label is a run of
glyphs (one TikZ node's text, a tick label), named by the element it belongs to
(the enclosing `data-napkin-id`) and its text. A line is any stroke, or the
outline of a dark fill. Two clashes are reported: labels that overlap each
other, and labels a line runs through. Pale grey strokes (grids) don't count,
and neither does a line an opaque fill drawn after it hides (a label's
background box). The check is geometric, on glyph boxes shrunk a little, so a
label that merely touches a line passes.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field

from .tex.glyphs import GLYPH_ID, Atlas, decode

SVG = "{http://www.w3.org/2000/svg}"
XLINK = "{http://www.w3.org/1999/xlink}href"
SKIPPED = {"defs", "clipPath", "mask", "pattern", "marker", "symbol", "title", "desc"}
MAX_REPORTED = 4  # clashes per block; the rest are counted
AIR = 0.25  # pt around a glyph that another label's glyphs shouldn't enter

Point = tuple[float, float]
Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    @staticmethod
    def around(points: list[Point]) -> Box:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return Box(min(xs), min(ys), max(xs), max(ys))

    def overlap(self, other: Box) -> float:
        w = min(self.x1, other.x1) - max(self.x0, other.x0)
        h = min(self.y1, other.y1) - max(self.y0, other.y0)
        return w * h if w > 0 and h > 0 else 0.0

    def grow(self, d: float) -> Box:
        return Box(self.x0 - d, self.y0 - d, self.x1 + d, self.y1 + d)

    def within(self, other: Box) -> bool:
        return (other.x0 <= self.x0 and self.x1 <= other.x1
                and other.y0 <= self.y0 and self.y1 <= other.y1)

    def clip(self, other: Box | None) -> Box | None:
        if other is None:
            return self
        box = Box(max(self.x0, other.x0), max(self.y0, other.y0),
                  min(self.x1, other.x1), min(self.y1, other.y1))
        return box if box.x0 < box.x1 and box.y0 < box.y1 else None


@dataclass
class Label:
    owner: str | None
    order: int
    glyphs: list[Box] = field(default_factory=list)  # outline boxes
    ids: list[str] = field(default_factory=list)  # glyph ids, for the text
    text: str = ""

    @property
    def box(self) -> Box:
        return Box(min(g.x0 for g in self.glyphs), min(g.y0 for g in self.glyphs),
                   max(g.x1 for g in self.glyphs), max(g.y1 for g in self.glyphs))

    def name(self) -> str:
        text = self.text if len(self.text) <= 20 else self.text[:19] + "…"
        if not text:
            return f"label of {self.owner}" if self.owner else "a label"
        if self.owner and text != self.owner:
            return f'label "{text}" ({self.owner})'
        return f'label "{text}"'


@dataclass
class Line:
    owner: str | None
    points: list[Point]
    width: float
    order: int
    clip: Box | None


@dataclass
class Cover:
    """An opaque fill: it hides whatever was drawn before it."""

    box: Box
    order: int


@dataclass(frozen=True)
class Clash:
    label: Label
    other: Label | Line

    def text(self) -> str:
        if isinstance(self.other, Label):
            return f"{self.label.name()} and {self.other.name()} overlap"
        owner = self.other.owner
        by = ("its own line" if owner and owner == self.label.owner
              else owner if owner else "a line")
        return f"{self.label.name()} is crossed by {by}"


@dataclass
class Figure:
    labels: list[Label] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    covers: list[Cover] = field(default_factory=list)


def check(svg: str, atlas: Atlas | None = None) -> list[Clash]:
    """The clashes in a compiled figure, labels in document order."""
    return clashes(parse(svg, atlas))


def report(clashes_found: list[Clash]) -> str:
    """One line for the agent: the first few clashes, and how many more."""
    shown = "; ".join(c.text() for c in clashes_found[:MAX_REPORTED])
    more = len(clashes_found) - MAX_REPORTED
    return shown + (f"; and {more} more" if more > 0 else "")


# -- reading the SVG ----------------------------------------------------------------------


def parse(svg: str, atlas: Atlas | None = None) -> Figure:
    root = ET.fromstring(svg)
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")}
    outlines = {i: el.get("d", "") for i, el in by_id.items()
                if el.tag == SVG + "path" and GLYPH_ID.search(i)}
    glyph_boxes = {i: _outline_box(d) for i, d in outlines.items()}
    figure = Figure()
    _Walker(figure, by_id, glyph_boxes).walk(root, IDENTITY, _Style())
    encodings = atlas.encodings(outlines) if atlas else {}
    for label in figure.labels:
        label.text = decode(label.ids, encodings).strip()
    return figure


@dataclass(frozen=True)
class _Style:
    owner: str | None = None
    stroke: str | None = None
    fill: str = "#000"
    width: float = 1.0
    opacity: float = 1.0
    clip: Box | None = None

    def child(self, el: ET.Element, matrix: Matrix, clips: dict[str, Box]) -> _Style:
        style = self
        if (owner := el.get("data-napkin-id")) is not None:
            style = _replace(style, owner=owner)
        if (stroke := el.get("stroke")) is not None:
            style = _replace(style, stroke=stroke)
        if (fill := el.get("fill")) is not None:
            style = _replace(style, fill=fill)
        if (width := el.get("stroke-width")) is not None:
            style = _replace(style, width=_float(width, style.width))
        for key in ("opacity", "stroke-opacity", "fill-opacity"):
            if (value := el.get(key)) is not None:
                style = _replace(style, opacity=style.opacity * _float(value, 1.0))
        if (ref := el.get("clip-path")) and (m := re.match(r"url\(#([^)]+)\)", ref)):
            local = clips.get(m.group(1))
            if local is not None:
                corners = [_apply(matrix, x, y) for x in (local.x0, local.x1)
                           for y in (local.y0, local.y1)]
                clip = Box.around(corners).clip(style.clip) or Box(0, 0, 0, 0)
                style = _replace(style, clip=clip)
        return style


def _replace(style: _Style, **changes: object) -> _Style:
    return _Style(**{**style.__dict__, **changes})


class _Walker:
    def __init__(self, figure: Figure, by_id: dict[str, ET.Element],
                 glyph_boxes: dict[str, Box | None]):
        self.figure = figure
        self.by_id = by_id
        self.glyph_boxes = glyph_boxes
        self.clips = {i: box for i, el in by_id.items()
                      if el.tag == SVG + "clipPath" and (box := _clip_box(el)) is not None}
        self.order = 0

    def next_order(self) -> int:
        self.order += 1
        return self.order

    def walk(self, el: ET.Element, matrix: Matrix, style: _Style) -> None:
        tag = el.tag.removeprefix(SVG)
        if tag in SKIPPED or el.get("display") == "none" or el.get("visibility") == "hidden":
            return
        matrix = _mul(matrix, _transform(el.get("transform")))
        style = style.child(el, matrix, self.clips)
        if tag in ("g", "svg"):
            glyphs = [c for c in el if c.tag == SVG + "use" and self._glyph(c) is not None]
            label = Label(style.owner, self.next_order()) if glyphs else None
            for child in el:
                if label is not None and child in glyphs:
                    self._add_glyph(label, child, matrix)
                elif label is not None and child.tag == SVG + "rect":  # a rule: a fraction bar
                    box = _rect_box(child, matrix)
                    if box is not None:
                        label.glyphs.append(box)
                else:
                    self.walk(child, matrix, style)
            if label is not None and label.glyphs:
                self.figure.labels.append(label)
        elif tag == "use":
            target = self.by_id.get((el.get(XLINK) or el.get("href") or "").removeprefix("#"))
            if target is not None:
                offset = (1.0, 0.0, 0.0, 1.0, _float(el.get("x"), 0), _float(el.get("y"), 0))
                self.walk(target, _mul(matrix, offset), style)
        else:
            polylines = _shape(el, tag)
            if polylines:
                self._add_shape([[_apply(matrix, *p) for p in poly] for poly in polylines],
                                matrix, style)

    def _glyph(self, use: ET.Element) -> str | None:
        ref = (use.get(XLINK) or use.get("href") or "").removeprefix("#")
        return ref if ref in self.glyph_boxes else None

    def _add_glyph(self, label: Label, use: ET.Element, matrix: Matrix) -> None:
        ref = self._glyph(use)
        box = self.glyph_boxes.get(ref or "")
        label.ids.append(ref or "")
        if box is None:
            return
        offset = (1.0, 0.0, 0.0, 1.0, _float(use.get("x"), 0), _float(use.get("y"), 0))
        m = _mul(_mul(matrix, _transform(use.get("transform"))), offset)
        corners = [_apply(m, x, y) for x in (box.x0, box.x1) for y in (box.y0, box.y1)]
        label.glyphs.append(Box.around(corners))

    def _add_shape(self, polylines: list[list[Point]], matrix: Matrix, style: _Style) -> None:
        order = self.next_order()
        if style.opacity < 0.5:
            return
        fill = _color(style.fill)
        if fill is not None:  # filled (a pattern fill reads as none)
            for poly in polylines:
                if len(poly) > 2:
                    self.figure.covers.append(Cover(Box.around(poly), order))
        stroke = _color(style.stroke)
        scale = math.sqrt(abs(matrix[0] * matrix[3] - matrix[1] * matrix[2]))
        if stroke is not None and not _pale(stroke):
            width = style.width * scale
        elif fill is not None and not _pale(fill):
            width = 0.0  # a dark fill's outline: an arrow head, a dot
        else:
            return
        for poly in polylines:
            if len(poly) > 1:
                self.figure.lines.append(Line(style.owner, poly, width, order, style.clip))


# -- finding clashes ----------------------------------------------------------------------


def clashes(figure: Figure) -> list[Clash]:
    found: list[Clash] = []
    labels = figure.labels
    for i, a in enumerate(labels):
        box = a.box
        for b in labels[i + 1:]:
            if box.overlap(b.box) and _ink_overlap(a, b) > 0.05:
                found.append(Clash(a, b))
    grid = _Grid(figure.lines)
    for label in labels:
        seen: set[str | None] = set()
        for line in grid.near(label.box):
            if line.owner in seen:
                continue
            if _crosses(line, label, figure.covers):
                seen.add(line.owner)
                found.append(Clash(label, line))
    order = {id(label): n for n, label in enumerate(labels)}
    found.sort(key=lambda c: order[id(c.label)])
    return found


def _ink_overlap(a: Label, b: Label) -> float:
    """How much two labels cover each other: their glyphs' boxes with a little air,
    so glyphs that interleave (a minus between the bars of an equals sign) count."""
    return sum(ga.grow(AIR).overlap(gb.grow(AIR)) for ga in a.glyphs for gb in b.glyphs)


def _crosses(line: Line, label: Label, covers: list[Cover]) -> bool:
    for outline in label.glyphs:
        glyph = _shrink(outline)
        box = glyph.grow(line.width / 2).clip(line.clip)
        if box is None:
            continue
        hidden = any(c.order > line.order and glyph.within(c.box) for c in covers)
        if hidden:
            continue
        if any(_segment_hits(p, q, box) for p, q in zip(line.points, line.points[1:])):
            return True
    return False


def _segment_hits(p: Point, q: Point, box: Box) -> bool:
    """Liang–Barsky: does the segment p–q meet the box?"""
    x, y = p
    dx, dy = q[0] - x, q[1] - y
    t0, t1 = 0.0, 1.0
    for edge, dist in ((-dx, x - box.x0), (dx, box.x1 - x), (-dy, y - box.y0), (dy, box.y1 - y)):
        if edge == 0:
            if dist < 0:
                return False
            continue
        t = dist / edge
        if edge < 0:
            if t > t1:
                return False
            t0 = max(t0, t)
        else:
            if t < t0:
                return False
            t1 = min(t1, t)
    return t0 <= t1


class _Grid:
    """Lines bucketed by the cells their segments cover, to find the ones near a label."""

    CELL = 12.0  # pt

    def __init__(self, lines: list[Line]):
        self.cells: dict[tuple[int, int], list[int]] = {}
        self.lines = lines
        for n, line in enumerate(lines):
            for p, q in zip(line.points, line.points[1:]):
                pad = line.width / 2
                for cell in self._cells(Box.around([p, q]).grow(pad)):
                    bucket = self.cells.setdefault(cell, [])
                    if not bucket or bucket[-1] != n:
                        bucket.append(n)

    def _cells(self, box: Box) -> Iterator[tuple[int, int]]:
        c = self.CELL
        for i in range(math.floor(box.x0 / c), math.floor(box.x1 / c) + 1):
            for j in range(math.floor(box.y0 / c), math.floor(box.y1 / c) + 1):
                yield i, j

    def near(self, box: Box) -> list[Line]:
        found: set[int] = set()
        for cell in self._cells(box):
            found.update(self.cells.get(cell, ()))
        return [self.lines[n] for n in sorted(found)]


# -- geometry -----------------------------------------------------------------------------


def _shrink(box: Box) -> Box:
    """A glyph's box, less the margin its outline rarely fills (round letters,
    serifs), so a line that grazes a glyph passes. A thin glyph (a minus) keeps
    its thickness."""
    dx = min(0.15 * (box.x1 - box.x0), 0.6)
    dy = min(0.15 * (box.y1 - box.y0), 0.6)
    return Box(box.x0 + dx, box.y0 + dy, box.x1 - dx, box.y1 - dy)


def _mul(m: Matrix, n: Matrix) -> Matrix:
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2,
            a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def _apply(m: Matrix, x: float, y: float) -> Point:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


_TRANSFORM = re.compile(r"(matrix|translate|scale|rotate)\s*\(([^)]*)\)")
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _transform(text: str | None) -> Matrix:
    m = IDENTITY
    for name, args in _TRANSFORM.findall(text or ""):
        v = [float(x) for x in _NUMBER.findall(args)]
        if name == "matrix" and len(v) == 6:
            n: Matrix = (v[0], v[1], v[2], v[3], v[4], v[5])
        elif name == "translate" and v:
            n = (1.0, 0.0, 0.0, 1.0, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale" and v:
            n = (v[0], 0.0, 0.0, v[1] if len(v) > 1 else v[0], 0.0, 0.0)
        elif name == "rotate" and v:
            r = math.radians(v[0])
            n = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0.0, 0.0)
            if len(v) == 3:  # about (cx, cy)
                to, back = (1.0, 0.0, 0.0, 1.0, v[1], v[2]), (1.0, 0.0, 0.0, 1.0, -v[1], -v[2])
                n = _mul(_mul(to, n), back)
        else:
            continue
        m = _mul(m, n)
    return m


def _float(text: str | None, default: float) -> float:
    try:
        return float(text) if text is not None else default
    except ValueError:
        return default


_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _path(d: str, steps: int = 8) -> list[list[Point]]:
    """A path's subpaths as polylines, curves sampled at `steps` points."""
    tokens = _PATH_TOKEN.findall(d)
    polys: list[list[Point]] = []
    cur: list[Point] = []
    i, cmd = 0, ""
    x = y = sx = sy = 0.0
    ctrl: Point | None = None

    def num() -> float:
        nonlocal i
        i += 1
        return float(tokens[i - 1])

    def cubic(p1: Point, p2: Point, p3: Point) -> None:
        p0 = cur[-1] if cur else (x, y)
        for k in range(1, steps + 1):
            t = k / steps
            w = ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t**3)
            cur.append((w[0] * p0[0] + w[1] * p1[0] + w[2] * p2[0] + w[3] * p3[0],
                        w[0] * p0[1] + w[1] * p1[1] + w[2] * p2[1] + w[3] * p3[1]))

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    cur.append((sx, sy))
                    polys.append(cur)
                cur, (x, y), ctrl = [], (sx, sy), None
                continue
        if not cmd:
            break
        try:
            rel = cmd.islower()
            ox, oy = (x, y) if rel else (0.0, 0.0)
            c = cmd.upper()
            if c == "M":
                if cur:
                    polys.append(cur)
                x, y = num() + ox, num() + oy
                sx, sy, cur, ctrl = x, y, [(x, y)], None
                cmd = "l" if rel else "L"
            elif c == "L":
                x, y = num() + ox, num() + oy
                cur.append((x, y))
                ctrl = None
            elif c == "H":
                x = num() + ox
                cur.append((x, y))
                ctrl = None
            elif c == "V":
                y = num() + oy
                cur.append((x, y))
                ctrl = None
            elif c in "CS":
                p1 = ((num() + ox, num() + oy) if c == "C" else
                      (2 * x - ctrl[0], 2 * y - ctrl[1]) if ctrl else (x, y))
                p2 = (num() + ox, num() + oy)
                p3 = (num() + ox, num() + oy)
                cubic(p1, p2, p3)
                (x, y), ctrl = p3, p2
            elif c in "QT":
                q = (num() + ox, num() + oy) if c == "Q" else (x, y)
                p3 = (num() + ox, num() + oy)
                cubic((x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y)),
                      (p3[0] + 2 / 3 * (q[0] - p3[0]), p3[1] + 2 / 3 * (q[1] - p3[1])), p3)
                (x, y), ctrl = p3, None
            elif c == "A":
                for _ in range(5):
                    num()
                x, y = num() + ox, num() + oy
                cur.append((x, y))
                ctrl = None
            else:
                i += 1
        except (IndexError, ValueError):
            break
    if cur:
        polys.append(cur)
    return polys


def _outline_box(d: str) -> Box | None:
    points = [p for poly in _path(d, 4) for p in poly]
    return Box.around(points) if points else None


def _shape(el: ET.Element, tag: str) -> list[list[Point]]:
    g = lambda k: _float(el.get(k), 0.0)  # noqa: E731
    if tag == "path":
        return _path(el.get("d", ""))
    if tag == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]]
    if tag == "line":
        return [[(g("x1"), g("y1")), (g("x2"), g("y2"))]]
    if tag in ("polyline", "polygon"):
        v = [float(n) for n in _NUMBER.findall(el.get("points", ""))]
        poly = list(zip(v[0::2], v[1::2]))
        return [poly + poly[:1] if tag == "polygon" and poly else poly]
    if tag in ("circle", "ellipse"):
        cx, cy = g("cx"), g("cy")
        rx = g("r") if tag == "circle" else g("rx")
        ry = g("r") if tag == "circle" else g("ry")
        return [[(cx + rx * math.cos(t * math.pi / 16), cy + ry * math.sin(t * math.pi / 16))
                 for t in range(33)]]
    return []


def _rect_box(el: ET.Element, matrix: Matrix) -> Box | None:
    poly = _shape(el, "rect")[0]
    box = Box.around([_apply(matrix, *p) for p in poly])
    return box if box.x1 > box.x0 or box.y1 > box.y0 else None


def _clip_box(el: ET.Element) -> Box | None:
    points: list[Point] = []
    for child in el.iter():
        tag = child.tag.removeprefix(SVG)
        if tag in ("path", "rect", "circle", "ellipse", "polygon"):
            m = _transform(child.get("transform"))
            points += [_apply(m, *p) for poly in _shape(child, tag) for p in poly]
    return Box.around(points) if points else None


_NAMED = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
          "blue": (0, 0, 255), "green": (0, 128, 0), "gray": (128, 128, 128),
          "grey": (128, 128, 128)}


def _color(value: str | None) -> tuple[int, int, int] | None:
    """An SVG paint as RGB; None for no paint (`none`, a pattern)."""
    if value is None:
        return None
    value = value.strip().lower()
    if value in _NAMED:
        return _NAMED[value]
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        return tuple(int(c * 2, 16) for c in value[1:])  # type: ignore[return-value]
    if re.fullmatch(r"#[0-9a-f]{6}", value):
        return tuple(int(value[k:k + 2], 16) for k in (1, 3, 5))  # type: ignore[return-value]
    if m := re.fullmatch(r"rgb\((\d+),\s*(\d+),\s*(\d+)\)", value):
        return tuple(int(c) for c in m.groups())  # type: ignore[return-value]
    return None


def _pale(rgb: tuple[int, int, int]) -> bool:
    """A light grey, as grids are drawn: it doesn't hide a label."""
    r, g, b = (c / 255 for c in rgb)
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luminance > 0.6 and max(r, g, b) - min(r, g, b) < 0.2
