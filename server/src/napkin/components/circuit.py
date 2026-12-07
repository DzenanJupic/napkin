"""circuit: Lcapy netlist -> circuitikz -> SVG, with one id group per part.

We keep Lcapy's netlist parser, its layout solver (node positions from the
`right/up/...` hints) and its per-component circuitikz code. We own the
picture around it: id groups, value labels, highlight, theme and the TeX
pipeline. See docs/decisions.md, "Netlist -> schematic".
"""

from __future__ import annotations

import contextlib
import difflib
import io
import re
import threading
import warnings
from dataclasses import dataclass
from typing import Any

from ..blocks import SpecError
from ..tex import TexError
from ..theme import Theme, tex_color
from ..units import SuffixError, format_si, format_si_tex, parse_quantity
from .base import Component, Info, Rendered

TYPE_NAMES = {
    "R": "resistor", "C": "capacitor", "L": "inductor", "V": "voltage source",
    "I": "current source", "D": "diode", "Q": "bipolar transistor", "J": "JFET",
    "M": "MOSFET", "E": "voltage-controlled voltage source",
    "F": "current-controlled current source",
    "G": "voltage-controlled current source", "H": "current-controlled voltage source",
    "W": "wire", "SW": "switch", "TF": "transformer", "K": "coupling", "P": "port",
    "O": "open circuit", "Z": "impedance", "Y": "admittance", "U": "chip", "FB": "ferrite bead",
    "XT": "crystal", "TP": "test point", "A": "annotation",
}
UNITS = {"R": "Ω", "C": "F", "L": "H", "V": "V", "I": "A", "Z": "Ω", "Y": "S"}
_REVERSED = {"V", "I", "E", "F", "G", "H", "BAT"}
LABELS = {"both": (True, True), "names": (True, False), "values": (False, True),
          "none": (False, False)}

_lcapy_lock = threading.Lock()
_lcapy: Any = None


def lcapy_schematic() -> Any:
    """Import Lcapy lazily: it pulls in SymPy and takes ~1 s."""
    global _lcapy
    with _lcapy_lock:
        if _lcapy is None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                from lcapy import schematic
            _guard_layout_cycles()
            _lcapy = schematic
    return _lcapy


def _guard_layout_cycles() -> None:
    """Lcapy 1.26 follows a layout graph's longest path until it ends, and only
    notices a cycle of one edge: a longer one (contradictory hints) appends to
    the path until memory runs out. Stop at the first node seen twice."""
    from lcapy.schemgraph import Graph, GraphPath

    def makepath(self: Any, from_gnode: Any) -> Any:
        path, gnode, seen = GraphPath(), from_gnode, {id(from_gnode)}
        while gnode.next is not None:
            path.append(gnode.next)
            gnode = gnode.next.to_gnode
            if id(gnode) in seen:
                raise ValueError(f"the {self.name} graph has a loop")
            seen.add(id(gnode))
        return path

    Graph.makepath = makepath


@dataclass
class Part:
    name: str
    type: str
    classname: str
    nodes: list[str]
    value: str | None
    line: int  # 1-based netlist line


@dataclass
class Schematic:
    """A netlist parsed and laid out by Lcapy."""

    sch: Any
    parts: dict[str, Part]
    lines: dict[str, int]  # element name -> netlist line


def _known_hints(cpt_class: Any) -> set[str]:
    keys = set(cpt_class.special_keys) | set(cpt_class.color_keys) | set(cpt_class.linestyle_keys)
    return keys | {"color", "fill", "bodydiode", "dashed", "dotted"}


def parse_netlist(netlist: str) -> Schematic:
    lcapy = lcapy_schematic()
    from lcapy.schematics.components.cpt import Cpt

    known = _known_hints(Cpt)
    sch = lcapy.Schematic()
    lines: dict[str, int] = {}
    for n, raw in enumerate(netlist.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        before = set(sch.elements)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sch.add(line)
        except Exception as e:  # Lcapy raises ValueError and friends
            raise SpecError(_lcapy_message(e), f"netlist line {n}") from None
        for name in set(sch.elements) - before:
            lines[name] = n
            for key in sch.elements[name].opts:
                if key in known:
                    continue
                close = difflib.get_close_matches(key, sorted(known), n=1)
                if close:
                    raise SpecError(f"unknown hint `{key}`; did you mean `{close[0]}`?",
                                    f"netlist line {n}")
    if not lines:
        raise SpecError("no components", "netlist")
    sch.debug, sch.dpi, sch.cpt_size, sch.node_spacing, sch.scale = 0, 150, 1.5, 2.5, 1.0
    said = io.StringIO()  # Lcapy prints what it finds wrong with the layout
    try:
        with warnings.catch_warnings(), contextlib.redirect_stdout(said):
            warnings.simplefilter("ignore")
            sch._positions_calculate("graph", 0)
    except Exception as e:
        raise _size_conflict(said.getvalue(), netlist) or \
            SpecError(_layout_message(e), "netlist") from None
    parts = {}
    for name, elt in sch.elements.items():
        if getattr(elt, "directive", False) or getattr(elt, "ignore", False):
            continue
        parts[name] = Part(name, elt.type, type(elt).__name__, list(elt.node_names),
                           str(elt.args[0]) if elt.args and elt.args[0] is not None else None,
                           lines.get(name, 0))
    return Schematic(sch, parts, lines)


def _lcapy_message(e: Exception) -> str:
    text = str(e).replace("\n", " ").strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r" (while|when) parsing .*?(Expected format:)", r"; \2", text)
    text = re.sub(r" (while|when) parsing \".*\"$", "", text)
    return text.removeprefix("Syntax error: ")


SIZE_CONFLICT = re.compile(r"Component (fixed )?size violation for (?P<line>.+?), "
                           r"expected (?P<want>[\d.]+)")


def _size_conflict(said: str, netlist: str) -> SpecError | None:
    """The first part whose length contradicts a fixed distance (a transistor's
    or op-amp's pins, a parallel part), as an error naming its line and the
    length that fits."""
    for found in SIZE_CONFLICT.finditer(said):
        text, want = found["line"].strip(), float(found["want"])
        for n, raw in enumerate(netlist.splitlines(), 1):
            if raw.strip() != text:
                continue
            direction = re.search(r"\b(right|left|up|down)\b", text)
            hint = f"`{direction[1]}={want:g}`" if direction else f"a length of {want:g}"
            return SpecError(f"`{text}` must be {want:g} long here, the distance the parts "
                             f"beside it fix; write {hint} or connect it elsewhere",
                             f"netlist line {n}")
    return None


def _draw_message(e: Exception) -> str:
    found = re.match(r"Invalid expression (.+)", str(e))
    if found:
        return (f"the value `{found[1]}` is not an expression: write a number with an SI "
                "suffix (4.7k) or a symbol like r_be, g_m*u_be (no braces); put LaTeX in "
                "`l=$...$`")
    return _lcapy_message(e)


def _layout_message(e: Exception) -> str:
    text = str(e)
    if "has a loop" in text:
        axis = "horizontal" if "horizontal" in text else "vertical"
        hint = "left/right" if axis == "horizontal" else "up/down"
        return (f"the {axis} layout is contradictory: some node would be on both sides of "
                f"another. Check the {hint} hints and node names")
    return _lcapy_message(e)


def is_anonymous(name: str) -> bool:
    return "anon" in name


class Circuit(Component):
    kind = "circuit"
    layout_hint = "give the parts more room (`right=2`) or show fewer labels (`labels: names`)"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        schematic = parse_netlist(spec["netlist"])
        for key in ("notes",):
            for name in spec.get(key, {}):
                if name not in schematic.parts:
                    raise SpecError(f"no part `{name}` in the netlist", f"{key}.{name}")
        for name in spec.get("highlight", []):
            if name not in schematic.parts:
                raise SpecError(f"no part `{name}` in the netlist", "highlight")
        return spec

    def info(self, spec: dict[str, Any], schematic: Schematic) -> dict[str, Info]:
        notes = spec.get("notes", {})
        out = {}
        for name, part in schematic.parts.items():
            if is_anonymous(name):
                continue
            kind = TYPE_NAMES.get(part.type, part.classname)
            if part.classname == "Eopamp":
                kind = "op-amp"
            value = _value_text(part)
            nodes = "–".join(part.nodes[:2]) if len(part.nodes) <= 2 else ", ".join(part.nodes)
            summary = ", ".join(x for x in (kind, value, f"nodes {nodes}", notes.get(name)) if x)
            out[name] = Info(name, summary)
        return out

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        body, schematic, line_of = self._tex(spec, theme)
        try:
            svg = await self.env.tex.svg(body)
        except TexError as e:
            raise _tex_spec_error(e, line_of) from None
        return Rendered(info=self.info(spec, schematic), svg=svg)

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return self._tex(spec, theme)[0]

    def _tex(self, spec: dict[str, Any], theme: Theme) -> tuple[str, Schematic, list[int]]:
        """TikZ body, the schematic, and the netlist line for each body line."""
        schematic = parse_netlist(spec["netlist"])
        sch = schematic.sch
        lcapy = lcapy_schematic()
        show_names, show_values = LABELS[spec.get("labels", "both")]
        kwargs = dict(lcapy.SchematicOpts().items())
        # What Lcapy's own _tikz_draw consumes before drawing components.
        for key in ("style", "dpi", "cpt_size", "node_spacing", "scale", "help_lines",
                    "voltage_dir"):
            kwargs.pop(key, None)
        kwargs.update(label_ids=show_names, label_values=False, draw_nodes="connections",
                      label_nodes="primary" if spec.get("nodes") else False)
        if show_values:
            _add_value_labels(schematic, show_names, theme.decimal)
        _place_labels(schematic, turn_sources=theme.symbols == "iec")
        # DIN 5489: the voltage arrow points from + to − (circuitikz EF); American
        # schematics mark + and −, which both settings place alike.
        style = ("european currents, european voltages, european resistors, european inductors, "
                 "voltage dir=EF" if theme.symbols == "iec" else
                 "american currents, american voltages, voltage dir=RP")
        highlight = set(spec.get("highlight", []))
        out: list[tuple[str, int]] = [
            (tex_color("napkinaccent", theme.accent), 0),
            (f"\\begin{{tikzpicture}}[scale=1, transform shape, /tikz/circuitikz/bipoles/length="
             f"{sch.cpt_size:.2f}cm, {style}]", 0),
            (sch._write_coordinates().rstrip("\n"), 0),
        ]
        if theme.voltages == "straight":
            out.insert(2, ("\\ctikzset{voltage=straight}", 0))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for name, elt in sch.elements.items():
                if elt.ignore:
                    continue
                if elt.directive:
                    kwargs.update(elt.opts)
                    continue
                line = schematic.lines.get(name, 0)
                try:
                    code = elt.draw(**kwargs).rstrip("\n")
                except Exception as e:  # Lcapy parses values only now, for the label
                    raise SpecError(_draw_message(e), f"netlist line {line}") from None
                if theme.symbols == "iec":  # Lcapy always picks the American diamond with ±
                    code = code.replace("american controlled", "european controlled")
                if name in highlight:
                    code = f"\\begin{{scope}}[color=napkinaccent]\n{code}\n\\end{{scope}}"
                if not is_anonymous(name):
                    code = f"\\napkinbegin{{{name}}}%\n{code}\n\\napkinend%"
                out.append((code, line))
            out.append((sch._draw_nodes(**kwargs).rstrip("\n"), 0))
            out.append((sch._draw_node_labels(**kwargs).rstrip("\n"), 0))
        out.append(("\\end{tikzpicture}", 0))
        body_lines: list[str] = []
        line_of: list[int] = []
        for code, line in out:
            for text in code.splitlines():
                body_lines.append(text)
                line_of.append(line)
        return "\n".join(body_lines), schematic, line_of


def _value_text(part: Part) -> str:
    if part.value is None:
        return ""
    unit = UNITS.get(part.type)
    try:
        q = parse_quantity(part.value)
        return format_si(q.value, unit or q.unit)
    except SuffixError:
        return part.value


def _add_value_labels(schematic: Schematic, show_names: bool, decimal: str) -> None:
    """Label numeric values as `R_1 = 1 kΩ` (or `1 kΩ` without names), unless
    the line brings its own label. One label per part keeps the other side free
    for voltage arrows. Lcapy reads labels at parse time, so this sets its
    label objects directly."""
    from lcapy.label import Label
    from lcapy.labelmaker import LabelMaker

    for name, part in schematic.parts.items():
        elt = schematic.sch.elements[name]
        labels = getattr(elt, "labels", None)
        if part.value is None or part.type not in UNITS or labels is None:
            continue
        if labels.label is not None or labels.annotation is not None:
            continue
        try:
            q = parse_quantity(part.value)
        except SuffixError:
            continue  # symbolic value: Lcapy's id label already names it
        text = format_si_tex(q.value, UNITS[part.type], decimal=decimal)
        if show_names:
            text = f"{LabelMaker().make(elt)[0].strip('$')} = {text}"
        labels.label = Label("l", f"{{${text}$}}")  # braces: `=` inside a key value


def _place_labels(schematic: Schematic, turn_sources: bool) -> None:
    """On the circuit's outline, put a part's label outside and its voltage
    arrow inside, as textbooks do. Explicit sides (`l^`, `v_`) are kept.

    Lcapy draws sources from their second node, which puts + at the first
    under circuitikz's `voltage dir=RP` but not under `EF` (DIN arrows):
    there (`turn_sources`) a source's voltage arrow is turned around. On a
    source, circuitikz turns the current arrow with it, which keeps it as
    under RP: out of the + terminal, the generator convention."""
    nodes = [n for n in schematic.sch.nodes.values() if not getattr(n, "auxiliary", False)]
    if not nodes:
        return
    xs, ys = [n.pos.x for n in nodes], [n.pos.y for n in nodes]
    box = (min(xs), max(xs), min(ys), max(ys))
    for name in schematic.parts:
        elt = schematic.sch.elements[name]
        labels = getattr(elt, "labels", None)
        if labels is None or len(elt.nodes) < 2:
            continue
        start, end = elt.nodes[0].pos, elt.nodes[1].pos
        if elt.type in _REVERSED:  # Lcapy draws sources from the second node
            start, end = end, start
        side = _outside_side(start, end, box)
        if side is not None:
            inside = "_" if side == "^" else "^"
            if labels.label is not None and labels.label.key in ("l", "l2"):
                labels.label.key += side
            if labels.voltage is not None and labels.voltage.key == "v":
                labels.voltage.key += inside
        voltage = labels.voltage
        if turn_sources and elt.type in _REVERSED and voltage is not None \
                and not {"<", ">"} & set(voltage.key):
            if not {"^", "_"} & set(voltage.key):  # Lcapy's side, which it would append last
                voltage.key += "_" if elt.left or elt.down else "^"
            voltage.key += "<"


def _outside_side(p1: Any, p2: Any, box: tuple[float, float, float, float]) -> str | None:
    """`^` or `_` (circuitikz: left/right of the drawing direction) facing out
    of the circuit, or None if the part is not on the outline."""
    xmin, xmax, ymin, ymax = box
    dx, dy = p2.x - p1.x, p2.y - p1.y
    eps = 1e-6
    if abs(dx) < eps and abs(dy) > eps:  # vertical
        out = (-1, 0) if abs(p1.x - xmin) < eps else (1, 0) if abs(p1.x - xmax) < eps else None
    elif abs(dy) < eps and abs(dx) > eps:  # horizontal
        out = (0, -1) if abs(p1.y - ymin) < eps else (0, 1) if abs(p1.y - ymax) < eps else None
    else:
        out = None
    if out is None:
        return None
    left = (-dy, dx)  # circuitikz `^` is left of the drawing direction
    return "^" if out[0] * left[0] + out[1] * left[1] > 0 else "_"


def _tex_spec_error(e: TexError, line_of: list[int]) -> SpecError:
    if e.line and 0 < e.line <= len(line_of) and line_of[e.line - 1]:
        return SpecError(f"TeX: {e.message}", f"netlist line {line_of[e.line - 1]}")
    return SpecError(f"TeX: {e.message}", "netlist")
