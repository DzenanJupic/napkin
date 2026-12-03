"""timing: digital timing diagrams written in WaveDrom's WaveJSON, drawn with TikZ.

The spec *is* WaveJSON (`signal`, `edge`, `head`, `foot`, `config`), so a
diagram from a datasheet tool or a WaveDrom tutorial pastes in unchanged.
Supported: the wave characters `0 1 x z . | = 2-9 p n P N h l H L`, `data`,
`node` (also on a row of its own), `period`, `phase`, groups, spacers, `edge`
arrows (`-`, `~`, `-|`, `|-` with `<`/`>` heads), `head.text/tick`,
`foot.text/tock`, `config.hscale`.

Every signal is a napkin id: its `id`, or its name when that is a valid id.
A signal's data segments are `<id>.<k>` (k counts from 0 like `data`), an
edge is `<from>-<to>`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered, tex_text

WAVE_CHARS = "01xz.|=23456789pnPNhlHL"
ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
# WaveDrom's default skin for the data colours 3-9 (2 and = are white).
FILLS = {"3": "FFFFB4", "4": "FFE0B9", "5": "B9E0FF", "6": "CCFDFE", "7": "CDFDC5",
         "8": "F0C1FB", "9": "F5C2C0"}
CYCLE = 0.55  # cm per cycle at hscale 1
PITCH = 0.75  # cm from one signal to the next
HEIGHT = 0.45  # cm between low and high
SLOPE = 0.12  # cm a sloped transition takes
EDGE = re.compile(r"^([A-Za-z])\s*(<?)([-~|]+)(>?)\s*([A-Za-z])\s*(.*)$")


@dataclass
class Piece:
    """A stretch of one state: a level (0, 1, z) or a bus (data, x)."""

    kind: str  # "0", "1", "z", "x", "data"
    start: float  # in cycles
    end: float
    edge: str = "slope"  # how a level is entered: slope | sharp | arrow
    label: str = ""
    fill: str = ""  # a data colour 3-9, or white
    index: int = -1  # the data label's index, for its id

    @property
    def bus(self) -> bool:
        return self.kind in ("x", "data")


@dataclass
class Signal:
    id: str
    name: str
    wave: str
    pieces: list[Piece]
    gaps: list[float]  # cycle positions of `|`
    row: int


Edge = tuple[str, str, str, str, str, str]  # from, to, tail, shape, head, label


@dataclass
class Diagram:
    signals: list[Signal] = field(default_factory=list)
    groups: list[tuple[str, int, int, int]] = field(default_factory=list)  # label, rows, depth
    anchors: dict[str, tuple[float, int]] = field(default_factory=dict)  # node -> cycle, row
    edges: list[Edge] = field(default_factory=list)
    rows: int = 0


def _pieces(wave: str, data: list[str], period: float, path: str
            ) -> tuple[list[Piece], list[float], int]:
    pieces: list[Piece] = []
    gaps: list[float] = []
    labels = iter(data)
    used = 0
    clock: str | None = None  # the clock character being repeated by `.`
    for i, c in enumerate(wave):
        t0, t1 = i * period, (i + 1) * period
        if c not in WAVE_CHARS:
            raise SpecError(f"unknown wave character `{c}` at {i + 1} (allowed: 0 1 x z . | "
                            "= 2-9 p n P N h l H L)", path)
        if c in ".|":
            if not pieces:
                raise SpecError(f"`{c}` at the start continues nothing", path)
            if c == "|":
                gaps.append((t0 + t1) / 2)
            if clock:
                pieces += _clock(clock, t0, t1)
            else:
                pieces[-1].end = t1
            continue
        clock = c if c in "pnPN" else None
        if clock:
            pieces += _clock(c, t0, t1)
        elif c in "01":
            pieces.append(Piece(c, t0, t1))
        elif c in "hlHL":
            pieces.append(Piece("1" if c in "hH" else "0", t0, t1,
                                edge="arrow" if c in "HL" else "sharp"))
        elif c in "xz":
            pieces.append(Piece(c, t0, t1))
        else:
            label = next(labels, "")
            pieces.append(Piece("data", t0, t1, label=label, fill=c if c in FILLS else "",
                                index=used))
            used += 1
    return _merge(pieces), gaps, used


def _clock(c: str, t0: float, t1: float) -> list[Piece]:
    """One clock cycle: p/P rises at the start, n/N falls; P and N mark that edge."""
    mid = (t0 + t1) / 2
    first, second = ("1", "0") if c in "pP" else ("0", "1")
    marked = "arrow" if c in "PN" else "sharp"
    return [Piece(first, t0, mid, edge=marked), Piece(second, mid, t1, edge="sharp")]


def _merge(pieces: list[Piece]) -> list[Piece]:
    """Adjacent equal levels are one piece (`1` then `h` is one high stretch)."""
    out: list[Piece] = []
    for p in pieces:
        prev = out[-1] if out else None
        if prev and not p.bus and prev.kind == p.kind:
            prev.end = p.end
        else:
            out.append(p)
    return out


def _path(points: list[tuple[float, float]]) -> str:
    return " -- ".join(f"({x:.3f},{y:.3f})" for x, y in points)


class Timing(Component):
    kind = "timing"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        self._model(spec)
        return spec

    # -- model ------------------------------------------------------------------------

    def _model(self, spec: dict[str, Any]) -> Diagram:
        diagram = Diagram()

        def walk(entries: list[Any], path: str, depth: int) -> None:
            for i, entry in enumerate(entries):
                where = f"{path}[{i}]"
                if isinstance(entry, list):  # a group: [label, entries…]
                    label = entry[0] if entry and isinstance(entry[0], str) else ""
                    first = diagram.rows
                    walk(entry[1:] if entry and isinstance(entry[0], str) else entry,
                         where, depth + 1)
                    if label and diagram.rows > first:
                        diagram.groups.append((label, first, diagram.rows - 1, depth))
                    continue
                if entry.get("wave") is not None:
                    diagram.signals.append(self._signal(entry, where, diagram.rows))
                # Nodes mark points for edges, also on a row without a wave.
                period, phase = float(entry.get("period", 1)), float(entry.get("phase", 0))
                for k, c in enumerate(entry.get("node", "")):
                    if c.isalpha():
                        diagram.anchors[c] = (k * period - phase, diagram.rows)
                diagram.rows += 1

        walk(spec["signal"], "signal", 0)
        seen: dict[str, str] = {}
        for sig in diagram.signals:
            if sig.id in seen:
                raise SpecError(f"two signals have the id `{sig.id}`; give one an `id`",
                                seen[sig.id])
            seen[sig.id] = sig.name
        diagram.edges = self._edges(spec, diagram.anchors)
        return diagram

    @staticmethod
    def _signal(entry: dict[str, Any], path: str, row: int) -> Signal:
        name = str(entry.get("name", ""))
        sid = entry.get("id", name)
        if not ID.match(sid):
            hint = re.sub(r"[^A-Za-z0-9_]", "", name) or "s1"
            if not hint[0].isalpha():
                hint = "s" + hint
            raise SpecError(f"`{name}` is not an id; add `id: {hint}`", path)
        data = entry.get("data", [])
        data = data.split() if isinstance(data, str) else [str(d) for d in data]
        period = float(entry.get("period", 1))
        pieces, gaps, used = _pieces(str(entry["wave"]), data, period, f"{path}.wave")
        if used < len(data):
            raise SpecError(f"{len(data)} data labels but only {used} data segments "
                            "(`=` or 2-9) in the wave", f"{path}.data")
        phase = float(entry.get("phase", 0))
        for p in pieces:
            p.start, p.end = p.start - phase, p.end - phase
        return Signal(sid, name, str(entry["wave"]), pieces, [g - phase for g in gaps], row)

    @staticmethod
    def _edges(spec: dict[str, Any], nodes: dict[str, tuple[float, int]]) -> list[Edge]:
        """(from, to, tail, shape, head, label) per edge, nodes checked."""
        out = []
        for i, raw in enumerate(spec.get("edge", [])):
            m = EDGE.match(raw)
            if not m:
                raise SpecError("expected an edge like `a~>b label` or `a<->b`", f"edge[{i}]")
            a, tail, shape, head, b, label = m.groups()
            for n in (a, b):
                if n not in nodes:
                    raise SpecError(f"no node `{n}`; mark it in a row's `node`, e.g. "
                                    f"node: '..{n}.'", f"edge[{i}]")
            out.append((a, b, tail, shape, head, label.strip()))
        return out

    # -- render -----------------------------------------------------------------------

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        diagram = self._model(spec)
        info: dict[str, Info] = {}
        for s in diagram.signals:
            info[s.id] = Info(s.id, f"signal {s.name or s.id}, wave {s.wave}")
            for p in s.pieces:
                if p.kind == "data":
                    info[f"{s.id}.{p.index}"] = Info(
                        f"{s.id}.{p.index}",
                        f"{s.name or s.id} = {p.label or '(no label)'}, cycles "
                        f"{p.start:g}–{p.end:g}")
        for a, b, *_, label in diagram.edges:
            info[f"{a}-{b}"] = Info(f"{a}-{b}", f"edge {a} → {b}" + (f": {label}" if label else ""))
        return Rendered(info=info, svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        diagram = self._model(spec)
        signals = diagram.signals
        w = CYCLE * float(spec.get("config", {}).get("hscale", 1))
        cycles = max((p.end for s in signals for p in s.pieces), default=1)
        width = cycles * w
        bottom = -(diagram.rows - 1) * PITCH - HEIGHT
        out = [tex_color("napkinwave", theme.color(0)), tex_color("napkinrule", theme.helper)]
        out += [tex_color(f"napkinfill{k}", f"#{v}") for k, v in FILLS.items()]
        out.append("\\begin{tikzpicture}[font=\\small]")
        head, foot = spec.get("head", {}), spec.get("foot", {})
        if "tick" in head or "tock" in foot:  # cycle grid
            for k in range(int(cycles) + 1):
                out.append(f"\\draw[napkinrule!40, line width=0.3pt] ({k * w:.3f},0.15) -- "
                           f"({k * w:.3f},{bottom - 0.1:.3f});")
        if "tick" in head:
            out += [f"\\node[font=\\scriptsize, text=napkinrule, above] at ({k * w:.3f},0.1) "
                    f"{{{k + int(head['tick'])}}};" for k in range(int(cycles) + 1)]
        if "tock" in foot:
            out += [f"\\node[font=\\scriptsize, text=napkinrule, below] at "
                    f"({(k + 0.5) * w:.3f},{bottom - 0.1:.3f}) {{{k + int(foot['tock'])}}};"
                    for k in range(int(cycles))]
        if head.get("text"):
            out.append(f"\\node[above] at ({width / 2:.3f},{0.45 if 'tick' in head else 0.15}) "
                       f"{{{tex_text(str(head['text']))}}};")
        if foot.get("text"):
            out.append(f"\\node[below] at ({width / 2:.3f},"
                       f"{bottom - (0.45 if 'tock' in foot else 0.15):.3f}) "
                       f"{{{tex_text(str(foot['text']))}}};")
        for s in signals:
            out.append(self._signal_tex(s, w, width))
        depth = max((g[3] for g in diagram.groups), default=-1) + 1
        names = max((len(s.name) for s in signals), default=0) * 0.2 + 0.3  # cm, estimated
        for label, first, last, d in diagram.groups:
            x = -names - 0.45 * (depth - d)  # outer groups further left
            y0, y1 = -first * PITCH + 0.05, -last * PITCH - HEIGHT - 0.05
            out.append(f"\\draw[line width=0.5pt] ({x + 0.1:.3f},{y0:.3f}) -- ({x:.3f},{y0:.3f}) "
                       f"-- ({x:.3f},{y1:.3f}) -- ({x + 0.1:.3f},{y1:.3f});")
            out.append(f"\\node[rotate=90, above, font=\\footnotesize] at "
                       f"({x:.3f},{(y0 + y1) / 2:.3f}) {{{tex_text(label)}}};")
        out += self._edges_tex(diagram, w)
        out.append("\\end{tikzpicture}")
        return "\n".join(out)

    def _signal_tex(self, s: Signal, w: float, width: float) -> str:
        top = -s.row * PITCH
        y = {"1": top, "0": top - HEIGHT, "z": top - HEIGHT / 2}
        mid = top - HEIGHT / 2
        h = SLOPE / 2
        parts = [f"\\node[anchor=east] at (-0.15,{mid:.3f}) {{{tex_text(s.name)}}};",
                 f"\\begin{{scope}}\\clip (0,{top + 0.3:.3f}) rectangle "
                 f"({width:.3f},{top - HEIGHT - 0.3:.3f});"]
        pieces = s.pieces
        line: list[tuple[float, float]] = []  # the level path being built
        arrows = []

        def flush() -> None:
            if len(line) > 1:
                parts.append(f"\\draw[napkinwave, line width=0.9pt, line join=round] "
                             f"{_path(line)};")
            line.clear()

        for i, p in enumerate(pieces):
            prev = pieces[i - 1] if i else None
            nxt = pieces[i + 1] if i + 1 < len(pieces) else None
            a, b = p.start * w, p.end * w
            if not p.bus:
                yy = y[p.kind]
                if prev is None:
                    line.append((a, yy))
                elif prev.bus:
                    line.append((a + h, yy))
                elif p.edge == "slope":
                    line += [(a - h, y[prev.kind]), (a + h, yy)]
                else:  # a vertical edge
                    line += [(a, y[prev.kind]), (a, yy)]
                    if p.edge == "arrow":
                        arrows.append((a, y[prev.kind], yy))
                if nxt is None or nxt.bus:
                    line.append((b - h if nxt else b, yy))
                    flush()
                continue
            # A bus: a hexagon joined to its neighbours (a crossing between two buses).
            if prev is None:
                left = [(a, top), None, (a, top - HEIGHT)]
            elif prev.bus:
                left = [(a + h, top), (a, mid), (a + h, top - HEIGHT)]
            else:
                left = [(a + h, top), (a - h, y[prev.kind]), (a + h, top - HEIGHT)]
            if nxt is None:
                right = [(b, top), None, (b, top - HEIGHT)]
            elif nxt.bus:
                right = [(b - h, top), (b, mid), (b - h, top - HEIGHT)]
            else:
                right = [(b - h, top), (b + h, y[nxt.kind]), (b - h, top - HEIGHT)]
            outline = [pt for pt in (left[1], left[0], right[0], right[1], right[2], left[2])
                       if pt is not None]
            fill = ("pattern=north east lines, pattern color=napkinrule!70" if p.kind == "x"
                    else f"fill=napkinfill{p.fill}" if p.fill else "fill=white")
            upper = [left[1] or left[0], left[0], right[0], right[1] or right[0]]
            lower = [left[1] or left[2], left[2], right[2], right[1] or right[2]]
            body = (f"\\path[{fill}] {_path(outline)} -- cycle; "
                    f"\\draw[napkinwave, line width=0.9pt, line join=round] "
                    f"{_path(upper)} {_path(lower)};")
            if p.label:
                body += (f" \\node[font=\\scriptsize, inner sep=0pt] at ({(a + b) / 2:.3f},"
                         f"{mid:.3f}) {{{tex_text(p.label)}}};")
            parts.append(f"\\begin{{scope}}[napkin id={s.id}.{p.index}]{body}\\end{{scope}}"
                         if p.kind == "data" else body)
        flush()
        for x, y0, y1 in arrows:
            parts.append(f"\\draw[napkinwave, -{{Stealth[length=1.8mm]}}, line width=0.9pt] "
                         f"({x:.3f},{y0:.3f}) -- ({x:.3f},{(y0 + y1) / 2 + (y1 - y0) * 0.15:.3f});")
        for g in s.gaps:  # a break: two slanted white-filled strokes
            x = g * w
            parts.append(f"\\fill[white] ({x - 0.06:.3f},{top + 0.12:.3f}) -- "
                         f"({x + 0.04:.3f},{top + 0.12:.3f}) -- ({x + 0.06:.3f},"
                         f"{top - HEIGHT - 0.12:.3f}) -- ({x - 0.04:.3f},{top - HEIGHT - 0.12:.3f})"
                         f" -- cycle; \\draw[line width=0.5pt] ({x - 0.06:.3f},{top + 0.12:.3f}) "
                         f"-- ({x - 0.04:.3f},{top - HEIGHT - 0.12:.3f}) "
                         f"({x + 0.04:.3f},{top + 0.12:.3f}) -- "
                         f"({x + 0.06:.3f},{top - HEIGHT - 0.12:.3f});")
        parts.append("\\end{scope}")
        return f"\\begin{{scope}}[napkin id={s.id}]" + "\n".join(parts) + "\\end{scope}"

    @staticmethod
    def _edges_tex(diagram: Diagram, w: float) -> list[str]:
        where = {c: (t * w, -row * PITCH - HEIGHT / 2) for c, (t, row) in diagram.anchors.items()}
        out = []
        for a, b, tail, shape, head, label in diagram.edges:
            (xa, ya), (xb, yb) = where[a], where[b]
            tips = ("{Stealth[length=1.8mm]}" if tail else "") + "-" + \
                ("{Stealth[length=1.8mm]}" if head else "")
            if "~" in shape:
                path = (f"({xa:.3f},{ya:.3f}) .. controls ({(xa + xb) / 2:.3f},{ya:.3f}) and "
                        f"({(xa + xb) / 2:.3f},{yb:.3f}) .. ({xb:.3f},{yb:.3f})")
            elif shape.startswith("-|"):
                path = f"({xa:.3f},{ya:.3f}) -| ({xb:.3f},{yb:.3f})"
            elif shape.startswith("|-"):
                path = f"({xa:.3f},{ya:.3f}) |- ({xb:.3f},{yb:.3f})"
            else:
                path = f"({xa:.3f},{ya:.3f}) -- ({xb:.3f},{yb:.3f})"
            # On a square path, the label sits on the horizontal leg.
            at = "pos=0.25" if shape.startswith("-|") else "pos=0.75" if shape.startswith("|-") \
                else "midway"
            text = (f" node[{at}, above, inner sep=1.5pt, font=\\scriptsize] "
                    f"{{{tex_text(label)}}}" if label else "")
            out.append(f"\\begin{{scope}}[napkin id={a}-{b}]\\draw[{tips}, line width=0.6pt, "
                       f"napkinrule!80!black] {path}{text};\\end{{scope}}")
        return out
