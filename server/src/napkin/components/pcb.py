"""pcb: a KiCad board drawn from its own file. Footprints (`R1`), pads (`R1.2`)
and nets (`GND`) are clickable; the spec picks layers, highlights and a focus."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..blocks import SpecError
from ..kicad import Board, BoardError, Footprint, Pad, Point, Shape, Text, load_board, rotate
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered, tex_escape

FIT = 12.0  # cm: the drawing fits a FIT × FIT square
MAX_SCALE = 0.6  # cm per mm, so a small board is not blown up
MARGIN = 0.3  # mm around the board
FOCUS_MARGIN = 1.5  # mm around the focused items
CAP = 0.7  # cap height per em of the sans font; KiCad sizes text by its capitals
FONT = 10.0  # pt: texts are this font, scaled
PT_PER_CM = 72.27 / 2.54
LIST = 8  # pads named in a click text before "and N more"

COLORS = {
    "board": "#E2ECD9",  # solder mask, light for print
    "F.Cu": "#C83434", "B.Cu": "#4D7FC4",  # KiCad's layer colours
    "pad": "#D4A537",  # exposed copper, as in pinout
    "via": "#6E6E6E", "silk": "#2B2B2B", "edge": "#1A1A1A", "dim": "#A3A3A3",
}
INNER = ("#B39B00", "#A000A0", "#009A9A", "#6B6B00")  # In1.Cu, In2.Cu, …
SHADE = {"F.Cu": 100, "B.Cu": 55}  # % of a layer's colour over the board; inner: 70
ZONE_OPACITY = {"F.Cu": 0.4}  # other layers: 0.3; zones let what lies below show
HIGHLIGHT_ZONE_OPACITY = 0.2  # a highlighted pour often covers the whole board
THROUGH = ("thru_hole", "np_thru_hole")

_UNSAFE = re.compile(r"[^A-Za-z0-9_.:+()-]+")


def ident(name: str) -> str:
    """An element id for a KiCad name: `/VIN` → `VIN`, `~{RST}` → `_RST_`."""
    return _UNSAFE.sub("_", name.lstrip("/")) or "_"


class Pcb(Component):
    kind = "pcb"
    layout_checked = False  # silkscreen and copper sit where the board file puts them

    def board(self, spec: dict[str, Any]) -> Board:
        if self.env.files is None:
            raise SpecError("this napkin server cannot read files; run napkin locally "
                            "to show a board", "file")
        path = self.env.files / Path(spec["file"]).expanduser()
        try:
            return load_board(path)
        except OSError as e:
            raise SpecError(f"cannot read {spec['file']}: {e.strerror}", "file") from None
        except (BoardError, UnicodeDecodeError) as e:
            raise SpecError(f"{spec['file']}: {e}", "file") from None

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        View(self.board(spec), spec, Theme())  # checks layers, highlight and focus
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        view = View(self.board(spec), spec, theme)
        return Rendered(info=view.info(), svg=await self.viewer_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return View(self.board(spec), spec, theme).tex()


class View:
    """A board as the spec wants it drawn: its ids, colours, layers and frame."""

    def __init__(self, board: Board, spec: dict[str, Any], theme: Theme):
        self.board = board
        self.theme = theme
        self.title = spec.get("title")
        layers = spec.get("layers") or [*board.copper, "F.SilkS"]
        for i, name in enumerate(layers):
            if name not in board.layers:
                raise SpecError(f"no layer `{name}` on this board (layers: "
                                f"{', '.join(board.layers)})", f"layers[{i}]")
        self.copper = [name for name in board.copper if name in layers]  # front to back
        self.other = [name for name in layers if name not in board.copper
                      and name != "Edge.Cuts"]

        self.footprints: dict[str, Footprint] = {}  # id → footprint
        self.pads: dict[str, list[Pad]] = defaultdict(list)  # id → pads (numbers repeat)
        for fp in board.footprints:
            if fp.ref and ident(fp.ref) not in self.footprints:
                self.footprints[ident(fp.ref)] = fp
        self.fp_id = {id(fp): fid for fid, fp in self.footprints.items()}
        for fid, fp in self.footprints.items():
            for pad in fp.pads:
                if pad.number:
                    self.pads[f"{fid}.{ident(pad.number)}"].append(pad)
        self.pad_id = {id(pad): pid for pid, pads in self.pads.items() for pad in pads}
        self.net_id: dict[str, str] = {}
        for net in board.nets:
            nid = ident(net)
            while nid in self.footprints or nid in self.pads or nid in self.net_id.values():
                nid = f"net:{nid}"
            self.net_id[net] = nid

        names = {**self.net_id, **{nid: nid for nid in self.net_id.values()},
                 **{pid: pid for pid in self.pads},
                 **{fp.ref: fid for fid, fp in self.footprints.items()},
                 **{fid: fid for fid in self.footprints}}
        self.color: dict[str, str] = {}  # highlighted id → colour name
        for i, name in enumerate(spec.get("highlight", [])):
            self.color[self._resolve(names, name, f"highlight[{i}]")] = f"napkinc{i}"
        focus = [self._resolve(names, name, f"focus[{i}]")
                 for i, name in enumerate(spec.get("focus", []))]

        board_box = _box(p for s in board.outline() for p in _extent(s)) or _box(
            p for fp in board.footprints for pad in fp.pads for s in pad.shapes
            for p in _extent(s))
        if board_box is None:
            raise SpecError("the board has no outline and no pads to draw", "file")
        self.box = _grow(board_box, MARGIN)
        if focus:
            box = _box(p for name in focus for p in self._points(name))
            if box is None:
                raise SpecError("nothing of the focus lies on the drawn layers", "focus")
            box = _grow(box, FOCUS_MARGIN)
            self.box = (max(box[0], self.box[0]), max(box[1], self.box[1]),
                        min(box[2], self.box[2]), min(box[3], self.box[3]))
        width, height = self.box[2] - self.box[0], self.box[3] - self.box[1]
        self.scale = min(FIT / width, FIT / height, MAX_SCALE)  # cm per mm
        self.drawn: set[str] = set()

    @staticmethod
    def _resolve(names: dict[str, str], name: str, field: str) -> str:
        if name in names:
            return names[name]
        close = [n for n in names if n.lower() == name.lower()]
        hint = f"; did you mean `{close[0]}`?" if close else ""
        raise SpecError(f"no footprint, pad or net `{name}` on this board{hint}", field)

    def _points(self, element: str) -> Iterable[Point]:
        """Where an element lies, for the focus."""
        if element in self.footprints:
            fp = self.footprints[element]
            yield from (p for pad in fp.pads for s in pad.shapes for p in _extent(s))
            yield from (p for s in fp.shapes if s.layer in self.other for p in _extent(s))
        elif element in self.pads:
            yield from (p for pad in self.pads[element] for s in pad.shapes for p in _extent(s))
        else:
            net = next(n for n, nid in self.net_id.items() if nid == element)
            yield from (p for t in self.board.tracks if t.net == net and t.layer in self.copper
                        for p in t.points)
            yield from (v.at for v in self.board.vias if v.net == net)
            yield from (pad.at for fp in self.board.footprints for pad in fp.pads
                        if pad.net == net)

    # -- drawing ---------------------------------------------------------------------

    def tex(self) -> str:
        x0, y0, x1, y1 = self.box
        w, h = _n((x1 - x0) / 2), _n((y1 - y0) / 2)
        frame = f"(-{w},-{h}) rectangle ({w},{h})"
        lines = [tex_color(f"napkin{key}", value) for key, value in COLORS.items()
                 if "." not in key]
        lines += [tex_color(f"napkincu{i}", self._layer_hex(name))
                  for i, name in enumerate(self.board.copper)]
        lines += [tex_color(f"napkinc{i}", self.theme.color(i)) for i in range(len(self.color))]
        lines += [tex_color("napkinhelper", self.theme.helper),
                  f"\\begin{{tikzpicture}}[x={_n(self.scale)}cm, y=-{_n(self.scale)}cm, "
                  "line cap=round, line join=round]",
                  f"\\path {frame};",
                  # the board is cut to the frame and leaves the picture's size alone
                  f"\\begin{{scope}}\\clip {frame};\\pgfinterruptboundingbox"]
        back = [x for name in self.other if name.startswith("B.") for x in self._graphics(name)]
        front = [x for name in self.other if not name.startswith("B.")
                 for x in self._graphics(name)]
        lines += self._board_fill()
        if "B.Cu" not in self.copper:
            lines += back
        # Back to front. Silkscreen goes under the pads: it never covers them on a
        # board, and so a pad stays clickable inside its footprint's outline.
        for layer in reversed(self.copper):
            lines += self._copper(layer)
            if layer == "F.Cu":
                lines += front
            lines += self._pads(lambda pad, on=layer: pad.kind not in THROUGH and pad.on(on),
                                layer)
            if layer == "B.Cu":
                lines += back
        if "F.Cu" not in self.copper:
            lines += front
        lines += self._through_pads()
        lines += self._vias()
        lines += [f"\\draw[napkinedge, line width={self._cm(s.width or 0.1)}] {self._path(s)};"
                  for s in self.board.outline()]
        lines.append("\\endpgfinterruptboundingbox\\end{scope}")
        if self.title:
            lines.append(f"\\node[anchor=south] at (0,-{h}) {{{self.title}}};")
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def _layer_hex(self, name: str) -> str:
        if name in COLORS:
            return COLORS[name]
        return INNER[(self.board.copper.index(name) - 1) % len(INNER)]

    def _shade(self, color: str, layer: str) -> str:
        """A copper colour as it shows on `layer`: front layers full, back ones paler."""
        share = SHADE.get(layer, 70)
        return color if share == 100 else f"{color}!{share}!napkinboard"

    def _net_color(self, net: str, base: str) -> str:
        """A net's colour: its highlight, grey beside other highlights, else `base`."""
        nid = self.net_id.get(net, "")
        return self.color.get(nid, "napkindim" if self.color else base)

    def _board_fill(self) -> list[str]:
        rings, circles = _contours(self.board.outline())
        if not rings and not circles:
            return []
        paths = [" -- ".join(map(self._pt, ring)) + " -- cycle" for ring in rings]
        paths += [f"{self._pt(c.points[0])} circle[radius={_n(c.radius or 0)}]" for c in circles]
        return [f"\\fill[napkinboard, even odd rule] {' '.join(paths)};"]

    def _copper(self, layer: str) -> list[str]:
        """A copper layer's pours and tracks (its pads come after the silkscreen)."""
        base = f"napkincu{self.board.copper.index(layer)}"
        out: list[str] = []
        for net, zones in _by_net(z for z in self.board.zones if z.layer == layer):
            polys = [p for z in zones for p in z.polygons if self._sees(p)]
            if polys:
                color = self._net_color(net, base)
                opacity = (HIGHLIGHT_ZONE_OPACITY if self.net_id.get(net) in self.color
                           else ZONE_OPACITY.get(layer, 0.3))
                body = " ".join(" -- ".join(map(self._pt, p)) + " -- cycle" for p in polys)
                out += self._group(self.net_id.get(net), [
                    f"\\fill[{color}, fill opacity={opacity}] {body};"])
        for net, tracks in _by_net(t for t in self.board.tracks if t.layer == layer):
            widths: dict[float, list[str]] = defaultdict(list)
            for t in tracks:
                for a, b in zip(t.points, t.points[1:], strict=False):
                    if self._sees((a, b)):
                        widths[t.width].append(f"{self._pt(a)} -- {self._pt(b)}")
            body = [f"\\draw[{self._shade(self._net_color(net, base), layer)}, "
                    f"line width={self._cm(width)}] {' '.join(segments)};"
                    for width, segments in sorted(widths.items())]
            out += self._group(self.net_id.get(net), body)
        return out

    def _through_pads(self) -> list[str]:
        return self._pads(lambda pad: pad.kind in THROUGH, "F.Cu") if self.copper else []

    def _pads(self, wanted, layer: str) -> list[str]:
        out: list[str] = []
        for fp in self.board.footprints:
            fid = self.fp_id.get(id(fp))
            body: list[str] = []
            for pad in fp.pads:
                if not wanted(pad) or not any(self._sees(_extent(s)) for s in pad.shapes):
                    continue
                pid = self.pad_id.get(id(pad))
                key = next((k for k in (pid, fid, self.net_id.get(pad.net)) if k in self.color),
                           None)
                color = self._shade(self.color[key] if key else
                                    "napkindim" if self.color else "napkinpad", layer)
                shapes = [self._fill(s, color) for s in pad.shapes if pad.kind != "np_thru_hole"]
                if pad.drill:
                    shapes.append(self._fill(self._hole(pad), "white"))
                body += self._group(pid, shapes)
            out += self._group(fid, body)
        return out

    def _hole(self, pad: Pad) -> Shape:
        w, h = pad.drill or (0, 0)
        center = pad.drill_at or pad.at
        if w == h:
            return Shape("", [center], closed=True, fill=True, radius=w / 2)
        corners = [rotate(p, pad.angle) for p in ((-w / 2, -h / 2), (w / 2, -h / 2),
                                                  (w / 2, h / 2), (-w / 2, h / 2))]
        return Shape("", [(center[0] + x, center[1] + y) for x, y in corners], closed=True,
                     fill=True, corner=min(w, h) / 2)

    def _vias(self) -> list[str]:
        if not self.copper:
            return []
        out: list[str] = []
        for net, vias in _by_net(v for v in self.board.vias if self._sees([v.at])):
            nid = self.net_id.get(net)
            ring = self._net_color(net, "napkinvia")
            out += self._group(nid, [
                line for v in vias for line in (
                    f"\\fill[{ring}] {self._pt(v.at)} circle[radius={_n(v.size / 2)}];",
                    f"\\fill[white] {self._pt(v.at)} circle[radius={_n(v.drill / 2)}];")])
        return out

    def _graphics(self, layer: str) -> list[str]:
        """Silkscreen, fabrication and user layers: per footprint, then the board's."""
        base = "napkinsilk" if layer.endswith("SilkS") else "napkinhelper"
        out: list[str] = []
        for fp in self.board.footprints:
            fid = self.fp_id.get(id(fp))
            color = self.color.get(fid or "", base)
            body = [self._stroke_or_fill(s, color) for s in fp.shapes
                    if s.layer == layer and self._sees(_extent(s))]
            body += [self._text(t, color) for t in fp.texts
                     if t.layer == layer and self._sees([t.at])]
            out += self._group(fid, body)
        out += [self._stroke_or_fill(s, base) for s in self.board.shapes
                if s.layer == layer and self._sees(_extent(s))]
        out += [self._text(t, base) for t in self.board.texts
                if t.layer == layer and self._sees([t.at])]
        return out

    def _group(self, element: str | None, body: list[str]) -> list[str]:
        if not body:
            return []
        if element is None:
            return body
        self.drawn.add(element)
        return [f"\\begin{{scope}}[napkin id={element}]", *body, "\\end{scope}"]

    def _fill(self, s: Shape, color: str) -> str:
        corner = f", rounded corners={self._cm(s.corner)}" if s.corner else ""
        return f"\\fill[{color}{corner}] {self._path(s)};"

    def _stroke_or_fill(self, s: Shape, color: str) -> str:
        if s.fill:
            return f"\\filldraw[{color}, line width={self._cm(s.width)}] {self._path(s)};"
        return f"\\draw[{color}, line width={self._cm(s.width)}] {self._path(s)};"

    def _text(self, t: Text, color: str) -> str:
        horizontal = "west" if "left" in t.justify else "east" if "right" in t.justify else ""
        vertical = "north" if "top" in t.justify else "south" if "bottom" in t.justify else ""
        anchor = f"{vertical} {horizontal}".strip() or "center"
        scale = t.size * self.scale * PT_PER_CM / CAP / FONT
        mirror = ", xscale=-1" if "mirror" in t.justify else ""
        return (f"\\node[{color}, font=\\sffamily, inner sep=0, anchor={anchor}, "
                f"rotate={_n(t.angle)}, scale={_n(scale)}{mirror}] at {self._pt(t.at)} "
                f"{{{tex_escape(t.text)}}};")

    def _path(self, s: Shape) -> str:
        if s.radius is not None:
            return f"{self._pt(s.points[0])} circle[radius={_n(s.radius)}]"
        path = " -- ".join(map(self._pt, s.points))
        return f"{path} -- cycle" if s.closed else path

    def _pt(self, p: Point) -> str:
        """Relative to the frame's centre: dvisvgm sizes the page by the ink and counts a
        scaled or rotated glyph at the origin, so the origin must lie inside."""
        cx, cy = (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2
        return f"({_n(p[0] - cx)},{_n(p[1] - cy)})"

    def _cm(self, mm: float) -> str:
        return f"{_n(mm * self.scale)}cm"

    def _sees(self, points: Iterable[Point]) -> bool:
        box = _box(points)
        return box is not None and not (box[2] < self.box[0] or box[0] > self.box[2]
                                        or box[3] < self.box[1] or box[1] > self.box[3])

    # -- click texts -----------------------------------------------------------------

    def info(self) -> dict[str, Info]:
        if not self.drawn:
            self.tex()
        out: dict[str, Info] = {}
        pads_of: dict[str, list[str]] = defaultdict(list)
        for pid, pads in sorted(self.pads.items(), key=lambda item: _natural(item[0])):
            for net in dict.fromkeys(pad.net for pad in pads if pad.net):
                pads_of[net].append(pid)
        for fid, fp in self.footprints.items():
            if fid in self.drawn:
                out[fid] = self._footprint_info(fp)
        for pid, pads in self.pads.items():
            if pid in self.drawn:
                out[pid] = _pad_info(pid, pads[0])
        for net, nid in self.net_id.items():
            if nid in self.drawn or any(p in self.drawn for p in pads_of[net]):
                out[nid] = self._net_info(net, pads_of[net])
        return out

    def _footprint_info(self, fp: Footprint) -> Info:
        side = "top" if fp.layer == "F.Cu" else "bottom"
        name = fp.lib.split(":")[-1]
        pads = ", ".join(f"{pad.number} {pad.net or '–'}" for pad in fp.pads if pad.number)
        connections = (f"; {pads}" if len(fp.pads) <= LIST else
                       f"; {len(fp.pads)} pads on {len({p.net for p in fp.pads if p.net})} nets")
        lines = [f"Footprint {fp.lib}" + (f": {fp.description}" if fp.description else ""),
                 f"At ({_n(fp.at[0])}, {_n(fp.at[1])}) mm, rotated {_n(fp.angle % 360)}°, "
                 f"on the {side}"]
        if fp.pads:
            lines.append(f"Pads: {pads}")
        return Info(f"{fp.ref}: {fp.value}" if fp.value else fp.ref,
                    f"{fp.value or name}, {name} ({side}){connections}", lines)

    def _net_info(self, net: str, pads: list[str]) -> Info:
        length: dict[str, float] = defaultdict(float)
        widths: set[float] = set()
        for t in self.board.tracks:
            if t.net == net:
                length[t.layer] += t.length
                widths.add(t.width)
        vias = sum(v.net == net for v in self.board.vias)
        zones = sorted({z.layer for z in self.board.zones if z.net == net})
        named = ", ".join(pads[:LIST]) + (f" and {len(pads) - LIST} more"
                                          if len(pads) > LIST else "")
        parts = [f"{len(pads)} pad{'s' * (len(pads) != 1)} ({named})" if pads else "no pads"]
        if length:
            parts.append("track " + ", ".join(f"{_n(v, 1)} mm on {k}"
                                              for k, v in sorted(length.items())))
        if vias:
            parts.append(f"{vias} via{'s' * (vias != 1)}")
        if zones:
            parts.append(f"zone on {', '.join(zones)}")
        lines = [f"Track widths: {', '.join(f'{_n(w)} mm' for w in sorted(widths))}"] if widths \
            else []
        return Info(net, "; ".join(parts), lines)


def _pad_info(pid: str, pad: Pad) -> Info:
    ref, number = pid.rsplit(".", 1)
    w, h = pad.size
    size = f"⌀{_n(w)} mm" if pad.shape == "circle" else f"{_n(w)} × {_n(h)} mm"
    kind = {"smd": "SMD", "thru_hole": "through-hole", "np_thru_hole": "unplated hole",
            "connect": "connector"}.get(pad.kind, pad.kind)
    drill = ""
    if pad.drill:
        dw, dh = pad.drill
        drill = f", drill ⌀{_n(dw)} mm" if dw == dh else f", drill {_n(dw)} × {_n(dh)} mm"
    summary = f"net {pad.net}" if pad.net else "no net"
    return Info(f"{ref} pad {number}", f"{summary}; {kind} {pad.shape} {size}{drill}",
                [f"At ({_n(pad.at[0])}, {_n(pad.at[1])}) mm, layers {', '.join(pad.layers)}"])


def _by_net(items) -> list[tuple[str, list]]:
    groups: dict[str, list] = defaultdict(list)
    for item in items:
        groups[item.net].append(item)
    return sorted(groups.items())


def _extent(s: Shape) -> list[Point]:
    if s.radius is None:
        return s.points
    (x, y), r = s.points[0], s.radius
    return [(x - r, y - r), (x + r, y + r)]


def _box(points: Iterable[Point]) -> tuple[float, float, float, float] | None:
    xs, ys = [], []
    for x, y in points:
        xs.append(x)
        ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def _grow(box: tuple[float, float, float, float], by: float):
    return (box[0] - by, box[1] - by, box[2] + by, box[3] + by)


def _contours(shapes: list[Shape], tol: float = 1e-3) -> tuple[list[list[Point]], list[Shape]]:
    """The closed outlines the Edge.Cuts pieces form, chained end to end, and the
    circles (holes) among them. Pieces that close no outline are left out."""
    rings = [list(s.points) for s in shapes if s.closed and s.radius is None]
    circles = [s for s in shapes if s.radius is not None]
    pieces = [list(s.points) for s in shapes if not s.closed and len(s.points) > 1]
    while pieces:
        ring = pieces.pop()
        while math.dist(ring[0], ring[-1]) > tol:
            k = next((i for i, p in enumerate(pieces)
                      if min(math.dist(ring[-1], p[0]), math.dist(ring[-1], p[-1])) <= tol), None)
            if k is None:
                break
            piece = pieces.pop(k)
            ring += piece[1:] if math.dist(ring[-1], piece[0]) <= tol else piece[-2::-1]
        else:
            rings.append(ring)
    return rings, circles


def _natural(name: str) -> list:
    """Sorts R2 before R10."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def _n(v: float, digits: int = 3) -> str:
    """A number for TeX: rounded, without trailing zeros."""
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s
