"""KiCad board files (`.kicad_pcb`, KiCad 6 and later) read into absolute
geometry: footprints with their pads, tracks, vias, filled zones, board
graphics and text. Coordinates stay KiCad's: millimetres, y pointing down,
angles counter-clockwise as seen on screen.

The format: https://dev-docs.kicad.org/en/file-formats/sexpr-pcb/
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

Point = tuple[float, float]
Node = list  # an S-expression: [head, arg, …]; args are str or Node

FIRST_V6 = 20211014  # the first board version of KiCad 6 (arcs as start/mid/end)
ARC_STEP = math.radians(10)  # arcs become polylines with segments of at most this angle


class BoardError(ValueError):
    """The file is not a board this reader understands."""


@dataclass
class Shape:
    """A drawn line, outline or area: a polyline (closed if `closed`) or, with
    `radius`, a circle around `points[0]`."""

    layer: str
    points: list[Point]
    width: float = 0.0
    closed: bool = False
    fill: bool = False
    radius: float | None = None
    corner: float = 0.0  # rounding of a closed outline's corners (roundrect pads)


@dataclass
class Text:
    text: str
    at: Point
    angle: float
    layer: str
    size: float  # character height, mm
    justify: frozenset[str] = frozenset()  # left right top bottom mirror


@dataclass
class Pad:
    ref: str
    number: str
    kind: str  # smd thru_hole np_thru_hole connect
    shape: str  # rect roundrect circle oval trapezoid custom
    at: Point
    angle: float
    size: tuple[float, float]
    layers: list[str]
    net: str = ""
    shapes: list[Shape] = field(default_factory=list)  # the copper, filled
    drill: tuple[float, float] | None = None  # width, height (equal: round)
    drill_at: Point | None = None

    @property
    def id(self) -> str:
        return f"{self.ref}.{self.number}"

    def on(self, layer: str) -> bool:
        return (layer in self.layers or (layer.endswith(".Cu") and "*.Cu" in self.layers)
                or (layer in ("F.Cu", "B.Cu") and "F&B.Cu" in self.layers))


@dataclass
class Footprint:
    ref: str
    value: str
    lib: str
    layer: str
    at: Point
    angle: float
    description: str = ""
    pads: list[Pad] = field(default_factory=list)
    shapes: list[Shape] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)


@dataclass
class Track:
    net: str
    layer: str
    width: float
    points: list[Point]

    @property
    def length(self) -> float:
        return sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:], strict=False))


@dataclass
class Via:
    net: str
    at: Point
    size: float
    drill: float
    layers: list[str]


@dataclass
class Zone:
    net: str
    layer: str
    polygons: list[list[Point]]  # the filled areas; empty if not filled


@dataclass
class Board:
    version: int
    copper: list[str]  # front to back
    layers: list[str]  # every layer the file defines
    thickness: float
    nets: list[str]
    footprints: list[Footprint] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    shapes: list[Shape] = field(default_factory=list)  # board graphics, outline included
    texts: list[Text] = field(default_factory=list)

    def outline(self) -> list[Shape]:
        return [s for s in [*self.shapes, *(s for f in self.footprints for s in f.shapes)]
                if s.layer == "Edge.Cuts"]


def load_board(path: Path) -> Board:
    """The board at `path`, parsed once per version of the file."""
    stat = path.stat()
    return _load(path.resolve(), stat.st_mtime_ns, stat.st_size)


@cache
def _load(path: Path, _mtime: int, _size: int) -> Board:
    return parse_board(path.read_text(encoding="utf-8"))


# -- S-expressions -------------------------------------------------------------------

_TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def parse_sexpr(text: str) -> Node:
    stack: list[Node] = [[]]
    pos, end = 0, len(text.rstrip())
    while pos < end:
        m = _TOKEN.match(text, pos)
        if not m:
            line = text.count("\n", 0, pos) + 1
            raise BoardError(f"line {line}: cannot read `{text[pos:pos + 20].strip()}`")
        pos = m.end()
        if m.group(1):
            stack.append([])
        elif m.group(2):
            if len(stack) == 1:
                line = text.count("\n", 0, pos) + 1
                raise BoardError(f"line {line}: unbalanced `)`")
            node = stack.pop()
            stack[-1].append(node)
        elif m.group(3) is not None:
            stack[-1].append(re.sub(r"\\(.)", r"\1", m.group(3)))
        else:
            stack[-1].append(m.group(4))
    if len(stack) != 1 or len(stack[0]) != 1 or not isinstance(stack[0][0], list):
        raise BoardError("unbalanced parentheses" if len(stack) != 1
                         else "expected one S-expression")
    return stack[0][0]


def _all(node: Node, head: str) -> list[Node]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == head]


def _one(node: Node, head: str) -> Node | None:
    return next(iter(_all(node, head)), None)


def _num(node: Node | None, i: int = 1, default: float = 0.0) -> float:
    return float(node[i]) if node is not None and len(node) > i else default


def _xy(node: Node | None) -> Point:
    return (_num(node, 1), _num(node, 2))


def _str(node: Node | None, i: int = 1) -> str:
    return node[i] if node is not None and len(node) > i and isinstance(node[i], str) else ""


def _flag(node: Node, name: str) -> bool:
    """A bare `hide`, or `(hide yes)` (KiCad 8), on the node or in its effects."""
    for n in (node, _one(node, "effects") or []):
        if name in n[1:] or _str(_one(n, name)) == "yes":
            return True
    return False


# -- geometry ------------------------------------------------------------------------

def rotate(p: Point, degrees: float) -> Point:
    """KiCad's rotation: counter-clockwise on screen, where y points down."""
    if not degrees:
        return p
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return (p[0] * c + p[1] * s, -p[0] * s + p[1] * c)


def arc_points(start: Point, mid: Point, end: Point) -> list[Point]:
    """The arc from `start` through `mid` to `end`, as a polyline."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:  # collinear: a straight line
        return [start, end]
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay)
          + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx)
          + (cx**2 + cy**2) * (bx - ax)) / d
    r = math.dist((ux, uy), start)
    a0, am, a1 = (math.atan2(p[1] - uy, p[0] - ux) for p in (start, mid, end))
    sweep = (a1 - a0) % (2 * math.pi)
    if (am - a0) % (2 * math.pi) > sweep:  # mid lies the other way round
        sweep -= 2 * math.pi
    n = max(2, math.ceil(abs(sweep) / ARC_STEP))
    pts = [(ux + r * math.cos(a0 + sweep * k / n), uy + r * math.sin(a0 + sweep * k / n))
           for k in range(n + 1)]
    pts[0], pts[-1] = start, end
    return pts


def _pts(node: Node | None) -> list[Point]:
    """A `(pts (xy …) (arc …) …)` list."""
    out: list[Point] = []
    for c in (node or [])[1:]:
        if c[0] == "xy":
            out.append(_xy(c))
        elif c[0] == "arc":
            out += arc_points(_xy(_one(c, "start")), _xy(_one(c, "mid")), _xy(_one(c, "end")))
    return out


def _shape(node: Node, place) -> Shape | None:
    """A gr_/fp_ line, arc, circle, rect or poly; `place` maps local to absolute points."""
    kind = node[0].split("_", 1)[1]
    layer = _str(_one(node, "layer"))
    width = _num(_one(_one(node, "stroke") or [], "width")) or _num(_one(node, "width"))
    fill = _str(_one(node, "fill")) in ("solid", "yes")
    start, end = _xy(_one(node, "start")), _xy(_one(node, "end"))
    if kind == "line":
        return Shape(layer, [place(start), place(end)], width)
    if kind == "arc":
        if _one(node, "mid") is None:
            raise BoardError("a KiCad 5 arc; open and save the board in KiCad 6 or later")
        return Shape(layer, [place(p) for p in arc_points(start, _xy(_one(node, "mid")), end)],
                     width)
    if kind == "circle":
        center = _xy(_one(node, "center"))
        return Shape(layer, [place(center)], width, True, fill, math.dist(center, end))
    if kind == "rect":
        corners = [start, (end[0], start[1]), end, (start[0], end[1])]
        return Shape(layer, [place(p) for p in corners], width, True, fill)
    if kind == "poly":
        return Shape(layer, [place(p) for p in _pts(_one(node, "pts"))], width, True, fill)
    return None  # text boxes, dimensions, curves: not drawn


def _text(node: Node, place, upright: bool) -> Text | None:
    """fp_text, property or gr_text; None if hidden or on no layer."""
    if _flag(node, "hide") or _one(node, "layer") is None:
        return None
    at = _one(node, "at")
    text = node[2] if node[0] in ("fp_text", "property") else node[1]
    angle = _num(at, 3) % 360  # absolute in the file, also inside footprints
    if upright and 90 < angle <= 270:  # KiCad keeps footprint text readable
        angle -= 180
    font = _one(_one(node, "effects") or [], "font")
    justify = _one(_one(node, "effects") or [], "justify")
    return Text(text, place(_xy(at)), angle, _str(_one(node, "layer")),
                _num(_one(font or [], "size"), 2, 1.0),
                frozenset(j for j in (justify or [])[1:] if isinstance(j, str)))


# -- the board -----------------------------------------------------------------------

def parse_board(text: str) -> Board:
    if not text.lstrip().startswith("(kicad_pcb"):
        raise BoardError("not a KiCad board (a .kicad_pcb file starts with `(kicad_pcb`)")
    root = parse_sexpr(text)
    version = int(_num(_one(root, "version")))
    if version < FIRST_V6:
        raise BoardError(f"a KiCad 5 board (version {version}); open and save it in "
                         "KiCad 6 or later")
    layers = [_str(n, 1) for n in (_one(root, "layers") or [])[1:]]
    copper = sorted((name for name in layers if name.endswith(".Cu")), key=_copper_order)
    numbers = {_str(n, 1): _str(n, 2) for n in _all(root, "net")}
    board = Board(version, copper, layers, _num(_one(_one(root, "general") or [], "thickness")),
                  sorted({name for name in numbers.values() if name}))

    def net(node: Node) -> str:
        n = _one(node, "net")
        if n is None:
            return ""
        return _str(n, 2) if len(n) > 2 else numbers.get(_str(n), _str(n))

    for node in root[1:]:
        if not isinstance(node, list):
            continue
        head = node[0]
        if head in ("footprint", "module"):
            board.footprints.append(_footprint(node, net))
        elif head == "segment":
            board.tracks.append(Track(net(node), _str(_one(node, "layer")),
                                      _num(_one(node, "width")),
                                      [_xy(_one(node, "start")), _xy(_one(node, "end"))]))
        elif head == "arc":
            board.tracks.append(Track(net(node), _str(_one(node, "layer")),
                                      _num(_one(node, "width")),
                                      arc_points(_xy(_one(node, "start")), _xy(_one(node, "mid")),
                                                 _xy(_one(node, "end")))))
        elif head == "via":
            board.vias.append(Via(net(node), _xy(_one(node, "at")), _num(_one(node, "size")),
                                  _num(_one(node, "drill")),
                                  [x for x in (_one(node, "layers") or [])[1:]]))
        elif head == "zone":
            board.zones += _zones(node, net(node), copper)
        elif head == "gr_text":
            if t := _text(node, lambda p: p, upright=False):
                board.texts.append(t)
        elif head.startswith("gr_") and (shape := _shape(node, lambda p: p)):
            board.shapes.append(shape)
    return board


def _copper_order(name: str) -> tuple[int, int]:
    if name == "F.Cu":
        return (0, 0)
    if name == "B.Cu":
        return (2, 0)
    digits = re.sub(r"\D", "", name)
    return (1, int(digits) if digits else 0)


def _footprint(node: Node, net) -> Footprint:
    at = _one(node, "at")
    origin, angle = _xy(at), _num(at, 3)

    def place(p: Point) -> Point:
        q = rotate(p, angle)
        return (origin[0] + q[0], origin[1] + q[1])

    fields: dict[str, str] = {}
    for n in _all(node, "fp_text") + _all(node, "property"):
        key = _str(n).lower()
        if key in ("reference", "value"):
            fields.setdefault(key, _str(n, 2))
    fp = Footprint(fields.get("reference", ""), fields.get("value", ""), _str(node),
                   _str(_one(node, "layer")), origin, angle, _str(_one(node, "descr")))
    for n in node[1:]:
        if not isinstance(n, list):
            continue
        if n[0] in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
            if shape := _shape(n, place):
                fp.shapes.append(shape)
        elif n[0] in ("fp_text", "property"):
            if t := _text(n, place, upright=True):
                t.text = t.text.replace("${REFERENCE}", fp.ref).replace("${VALUE}", fp.value)
                fp.texts.append(t)
        elif n[0] == "pad":
            fp.pads.append(_pad(n, fp, place, net))
    return fp


def _pad(node: Node, fp: Footprint, place, net) -> Pad:
    at = _one(node, "at")
    center, angle = place(_xy(at)), _num(at, 3)  # the angle includes the footprint's
    w, h = _num(_one(node, "size"), 1), _num(_one(node, "size"), 2)
    pad = Pad(fp.ref, _str(node, 1), _str(node, 2), _str(node, 3), center, angle, (w, h),
              [x for x in (_one(node, "layers") or [])[1:]], net(node))

    def place_pad(p: Point) -> Point:
        q = rotate(p, angle)
        return (center[0] + q[0], center[1] + q[1])

    layer = next((x for x in pad.layers if x.endswith(".Cu")), "")
    shape = pad.shape
    if shape == "custom":
        shape = "rect" if _str(_one(_one(node, "options") or [], "anchor")) == "rect" else "circle"
    if shape == "circle" or (shape == "oval" and w == h):
        pad.shapes.append(Shape(layer, [center], closed=True, fill=True, radius=w / 2))
    else:
        corner = (min(w, h) / 2 if shape == "oval" else
                  _num(_one(node, "roundrect_rratio")) * min(w, h) if shape == "roundrect" else 0)
        pad.shapes.append(Shape(layer, [place_pad(p) for p in _pad_corners(node, shape, w, h)],
                                closed=True, fill=True, corner=corner))
    for primitive in (_one(node, "primitives") or [])[1:]:  # a custom pad's extra copper
        if extra := _shape(primitive, place_pad):
            extra.layer, extra.fill = layer, extra.closed
            pad.shapes.append(extra)
    drill = _one(node, "drill")
    if drill is not None:
        args = [a for a in drill[1:] if isinstance(a, str)]
        oval = args[:1] == ["oval"]
        dw = float(args[1 if oval else 0])
        dh = float(args[2]) if oval and len(args) > 2 else dw
        pad.drill = (dw, dh)
        pad.drill_at = place_pad(_xy(_one(drill, "offset")))
    return pad


def _pad_corners(node: Node, shape: str, w: float, h: float) -> list[Point]:
    """A pad's corners in its own frame (a roundrect rounds them when drawn)."""
    if shape == "trapezoid":  # KiCad's BuildPadPolygon
        delta = _one(node, "rect_delta")
        dx, dy = _num(delta, 1) / 2, _num(delta, 2) / 2
        return [(-w / 2 - dy, h / 2 + dx), (-w / 2 + dy, -h / 2 - dx),
                (w / 2 - dy, -h / 2 + dx), (w / 2 + dy, h / 2 - dx)]
    corners = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    chamfer = _one(node, "chamfer")
    if chamfer is None:
        return corners
    c = _num(_one(node, "chamfer_ratio"), 1, 0.2) * min(w, h)
    names = ("top_left", "top_right", "bottom_right", "bottom_left")
    out: list[Point] = []
    for (x, y), name in zip(corners, names, strict=True):
        if name in chamfer[1:]:
            sx, sy = (1 if x < 0 else -1), (1 if y < 0 else -1)  # towards the centre
            out += [(x, y + sy * c), (x + sx * c, y)] if sx * sy > 0 else [
                (x + sx * c, y), (x, y + sy * c)]
        else:
            out.append((x, y))
    return out


def _zones(node: Node, net: str, copper: list[str]) -> list[Zone]:
    """One zone per layer it fills (a zone may span several layers)."""
    if _one(node, "keepout") is not None:
        return []
    layers = [_str(_one(node, "layer"))] if _one(node, "layer") else [
        x for x in (_one(node, "layers") or [])[1:]]
    layers = [x for name in layers for x in (copper if name == "*.Cu" else [name])]
    filled: dict[str, list[list[Point]]] = {name: [] for name in layers}
    for poly in _all(node, "filled_polygon"):
        layer = _str(_one(poly, "layer")) or layers[0]
        filled.setdefault(layer, []).append(_pts(_one(poly, "pts")))
    return [Zone(net, layer, polygons) for layer, polygons in filled.items()]
