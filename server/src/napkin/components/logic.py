"""logic: gate diagrams drawn from boolean functions with circuitikz.

`outputs` maps names to boolean expressions, as in `table`. A name used in
another output's expression is an internal signal: its gate is drawn once,
its net is labelled, and every use connects to it. `not (A and B)` is a NAND
gate; any other negated operand is a bubble at the gate input that takes it.

`flipflops` makes it a synchronous circuit, given by its excitation
equations (`Q1: {J: Q0, K: Q0}`). A flip-flop is laid out like a gate whose
inputs are its pins; it stands in a column after the gates, its output is
fed back over the top to an input rail, and one clock line reaches all.

Layout: inputs are vertical rails on the left, outputs line up on the right,
and gates sit as far right as their consumers allow. Every gate's operands
are stacked in disjoint horizontal bands, so wires only cross rails and the
vertical runs of other wires, never a gate. Where a band cannot line up with
its pin the wire jogs on a track in front of the gate; tracks are ordered so
that one gate's wires never cross each other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import boolean
from ..blocks import SpecError
from ..theme import Theme
from .base import Component, Info, Rendered
from .digital import natural

MAX_FAN_IN = 8
NEGATED = {"and": "nand", "or": "nor", "xor": "xnor"}

# Port geometry in cm, measured from circuitikz 1.6: `in k` to `out` of the widest
# port (an IEEE NOT is narrower and keeps its output in line), and the body height.
# Inputs spread evenly over the body with half a gap at each edge.
WIDTH = {"iec": 1.96, "ieee": 2.162}
BODY = {"iec": 0.91, "ieee": 1.12}
RLEN = 1.4  # circuitikz's bipole length, the unit of port sizes
IEC_PITCH = 0.35  # an IEC box grows so its inputs stay this far apart

LEAF = 0.1  # half the room a tap row needs
MARGIN = 0.15  # around a gate body
RAIL = 0.45  # between input rails
TRACK0 = 0.3  # from a gate's inputs to its nearest jog track
TRACK = 0.22  # between tracks
PAD = 0.45  # from a column's outputs to the next column's furthest track
LEAD = 0.6  # output lead beyond the last column
MIN_JOG = 0.15  # shorter jogs look like drawing errors
EPS = 1e-6

# Flip-flops: circuitikz `flipflop` shapes, made smaller (FF_SETTINGS). Their
# pins are 1-3 on the left, top to bottom, 6-4 on the right (Q on 6).
FF_PITCH = 0.5 * RLEN  # pin spacing
FF_HALF = 0.5 * RLEN + 0.2 * RLEN  # centre to a pin's end: half the body and a pin
FF_BODY = 3 * FF_PITCH
FF_SETTINGS = "\\ctikzset{multipoles/flipflop/pin spacing=0.5, multipoles/flipflop/width=1.0}"
# Per type: the inputs with their pin, the clock's pin, and Q⁺ as a function of
# the inputs and Q (the characteristic equation).
FF_TYPES: dict[str, tuple[tuple[tuple[str, int], ...], int, Any]] = {
    "D": ((("D", 1),), 3, lambda v, q: v["D"]),
    "T": ((("T", 1),), 3, lambda v, q: v["T"] ^ q),
    "JK": ((("J", 1), ("K", 3)), 2, lambda v, q: (v["J"] & (1 - q)) | ((1 - v["K"]) & q)),
    "SR": ((("S", 1), ("R", 3)), 2, lambda v, q: v["S"] | ((1 - v["R"]) & q)),
}
NEXT_STATE_VARS = 6  # Q⁺ is minimized over at most this many signals
FB_GAP = 0.35  # from a flip-flop's Q to its feedback run, at least
FB_LABEL_AIR = 0.2  # between the output's name on its Q lead and the feedback run
FB_TRACK = 0.4  # between feedback runs over the top: room for the rail name
CLOCK_X = 0.15  # the clock line, in front of the flip-flops' pins


@dataclass(eq=False)
class Arg:
    """One gate input: an input name, a constant or a gate's output."""

    source: str | int | Gate
    negated: bool = False
    local: bool = False  # the source gate is laid out in this band
    row: float = 0.0  # where the wire arrives: relative to the gate, then absolute
    track: int | None = None  # its jog track in front of the gate, if it jogs


@dataclass(eq=False)
class Gate:
    op: str  # and or xor nand nor xnor not
    args: list[Arg]
    node: boolean.Node
    name: str | None = None  # an output or a named signal
    id: str = ""
    tex_name: str = ""
    column: int = 0
    x: float = 0.0  # the out anchor
    y: float = 0.0
    box: tuple[float, float] = (0.0, 0.0)  # extent of its subtree around y
    laid: bool = False
    consumers: list[Gate] = field(default_factory=list)

    def height(self, style: str) -> float:
        n = len(self.args)
        return max(BODY[style], IEC_PITCH * n) if style == "iec" else BODY[style]

    def pins(self, style: str) -> list[float]:
        """Input offsets from the output, downward, first input on top."""
        n, h = len(self.args), self.height(style)
        return [(k + 0.5 - n / 2) * h / n for k in range(n)]

    def text(self) -> str:
        return boolean.to_text(self.node)

    def anchor(self, k: int, negated: bool) -> str:
        """Where the wire to input k ends."""
        return f"({self.tex_name}N{k + 1}.west)" if negated else f"({self.tex_name}.bin {k + 1})"


@dataclass(eq=False)
class FlipFlop(Gate):
    """A clocked flip-flop: its args drive its input pins (D, T, J and K, S and R)."""

    type: str = "D"
    exprs: dict[str, boolean.Node] = field(default_factory=dict)

    def height(self, style: str) -> float:
        return FF_BODY

    def pins(self, style: str) -> list[float]:
        return [(pin - 2) * FF_PITCH for _, pin in FF_TYPES[self.type][0]]

    @property
    def clock_row(self) -> float:
        return self.y + (FF_TYPES[self.type][1] - 2) * FF_PITCH

    @property
    def q_row(self) -> float:
        return self.y - FF_PITCH  # pin 6

    def anchor(self, k: int, negated: bool) -> str:
        return f"({self.tex_name}.pin {FF_TYPES[self.type][0][k][1]})"

    def support(self, names: list[str]) -> list[str]:
        """The signals its next state depends on, in the order of `names`."""
        used = {self.name}
        for e in self.exprs.values():
            used.update(boolean.variables(e))
        return [n for n in names if n in used]

    def next_state(self, names: list[str]) -> str | None:
        """Q⁺ as a minimal sum of products, unless it depends on too many signals."""
        names = self.support(names)
        if len(names) > NEXT_STATE_VARS:
            return None
        rule = FF_TYPES[self.type][2]
        ones = []
        for k, values in enumerate(boolean.rows(names)):
            pins = {pin: boolean.evaluate(e, values) for pin, e in self.exprs.items()}
            if rule(pins, values[self.name]):
                ones.append(k)
        return _sop_text(boolean.minimize(names, ones, []))

    def forbidden(self, names: list[str]) -> bool:
        """An SR flip-flop whose S and R can both be 1."""
        if self.type != "SR" or len(names := self.support(names)) > NEXT_STATE_VARS:
            return False
        return any(boolean.evaluate(self.exprs["S"], v) and boolean.evaluate(self.exprs["R"], v)
                   for v in boolean.rows(names))


def _sop_text(terms: list[boolean.Term]) -> str:
    if not terms:
        return "0"
    if terms == [boolean.Term({})]:
        return "1"
    return " or ".join(" and ".join(n if bit else f"not {n}" for n, bit in t.literals.items())
                       for t in terms)


class Network:
    """The gates of a spec's outputs, laid out for one symbol style."""

    def __init__(self, spec: dict[str, Any], style: str = "iec"):
        self.style = style
        outputs = spec.get("outputs", {})
        self.nodes = {n: boolean.parse(src, f"outputs.{n}") for n, src in outputs.items()}
        self.excitation = self._excitation(spec)
        self.exprs = {f"outputs.{n}": node for n, node in self.nodes.items()}
        self.exprs.update({f"flipflops.{f}.{pin}": e for f, (_, pins) in self.excitation.items()
                           for pin, e in pins.items()})
        self.inputs = self._inputs(spec)
        self.clock = self._clock(spec)
        self.gates: list[Gate] = []
        self.named: dict[str, Gate] = {}
        self._pending: set[str] = set()
        used = {v for node in self.exprs.values() for v in boolean.variables(node)}
        self.roots = [self._function(n) for n in outputs if n not in used]
        for n in outputs:  # signals no output reaches form a cycle: report it
            self._function(n)
        self.flipflops = [self._flipflop(n, t, pins) for n, (t, pins) in self.excitation.items()]
        self.sinks: list[Gate] = [*self.flipflops, *self.roots]  # top to bottom
        self._columns()
        self._layout()
        self._ids()
        self._tracks()
        self._x()

    # -- building -------------------------------------------------------------

    def _excitation(self, spec: dict[str, Any]) -> dict[str, tuple[str, dict[str, boolean.Node]]]:
        """Per flip-flop: its type, from the inputs given, and their functions."""
        out = {}
        for name, raw in spec.get("flipflops", {}).items():
            path = f"flipflops.{name}"
            if name in self.nodes:
                raise SpecError(f"`{name}` is both a flip-flop and an output", path)
            kind = next((k for k, (pins, _, _) in FF_TYPES.items()
                         if set(raw) == {pin for pin, _ in pins}), None)
            if kind is None:
                raise SpecError("give D, T, J and K, or S and R", path)
            out[name] = (kind, {pin: boolean.parse(raw[pin], f"{path}.{pin}")
                                for pin, _ in FF_TYPES[kind][0]})
        if not out and not self.nodes:
            raise SpecError("give `outputs`, `flipflops` or both")
        return out

    def _inputs(self, spec: dict[str, Any]) -> list[str]:
        """The rails: inputs, then the flip-flops fed back, the last one leftmost so
        that the feedback wires do not cross."""
        found: list[str] = []
        for node in self.exprs.values():
            boolean.variables(node, found)
        internal = set(self.nodes) | set(self.excitation)
        fed_back = [f for f in reversed(self.excitation) if f in found]
        if "inputs" not in spec:
            external = [n for n in found if n not in internal]
            if not external and not self.excitation:
                raise SpecError("no input names in the expressions", "outputs")
            return natural(external) + fed_back
        names = list(spec["inputs"])
        if len(set(names)) != len(names):
            raise SpecError("an input is listed twice", "inputs")
        clash = [n for n in names if n in internal]
        if clash:
            what = "an output" if clash[0] in self.nodes else "a flip-flop"
            raise SpecError(f"`{clash[0]}` is both an input and {what}", "inputs")
        for path, node in self.exprs.items():
            missing = [v for v in boolean.variables(node) if v not in names and v not in internal]
            if missing:
                raise SpecError(f"`{missing[0]}` is not an input, output or flip-flop "
                                f"(inputs: {', '.join(names)})", path)
        return names + fed_back

    def _clock(self, spec: dict[str, Any]) -> str | None:
        if not self.excitation:
            if "clock" in spec:
                raise SpecError("`clock` goes with `flipflops`", "clock")
            return None
        name = spec.get("clock", "clk")
        if name in self.inputs or name in self.nodes or name in self.excitation:
            raise SpecError(f"`{name}` is already a signal; name the clock differently", "clock")
        return name

    def _function(self, name: str) -> Gate:
        if name in self.named:
            return self.named[name]
        path = f"outputs.{name}"
        if name in self._pending:
            raise SpecError(f"`{name}` depends on itself", path)
        self._pending.add(name)
        node = self.nodes[name]
        arg = self._arg(node, path)
        if isinstance(arg.source, Gate) and not arg.negated and arg.source.name is None:
            gate = arg.source
        elif arg.negated:
            gate = self._gate("not", [Arg(arg.source)], node, path)
        else:
            src = boolean.to_text(node)
            raise SpecError(f"{name} = {src} needs no gate; use `{src}` where {name} is used",
                            path)
        gate.name = name
        self._pending.discard(name)
        self.named[name] = gate
        return gate

    def _arg(self, node: boolean.Node, path: str) -> Arg:
        match node:
            case boolean.Var(name) if name in self.nodes:
                return Arg(self._function(name))
            case boolean.Var(name):
                return Arg(name)
            case boolean.Const(value):
                return Arg(value)
            case boolean.Not(boolean.Op(op, args)):
                return Arg(self._gate(NEGATED[op], [self._arg(a, path) for a in args], node,
                                      path))
            case boolean.Not(inner):
                arg = self._arg(inner, path)
                if arg.negated:  # not not x: an inverter with a negated input
                    return Arg(self._gate("not", [arg], node, path))
                return Arg(arg.source, negated=True)
            case boolean.Op(op, args):
                return Arg(self._gate(op, [self._arg(a, path) for a in args], node, path))
        raise TypeError(node)

    def _flipflop(self, name: str, kind: str, exprs: dict[str, boolean.Node]) -> FlipFlop:
        args: list[Arg] = []
        for pin, _ in FF_TYPES[kind][0]:
            path = f"flipflops.{name}.{pin}"
            if args and exprs[pin] == exprs[FF_TYPES[kind][0][0][0]]:  # J = K: one gate, tied
                args.append(Arg(args[0].source))
                continue
            arg = self._arg(exprs[pin], path)
            if arg.negated:  # an inverter: the pins take no bubbles
                arg = Arg(self._gate("not", [Arg(arg.source)], exprs[pin], path))
            args.append(arg)
        made = sum(isinstance(g, FlipFlop) for g in self.gates)
        ff = FlipFlop("ff", args, boolean.Var(name), name=name, tex_name=f"F{made}", type=kind,
                      exprs=exprs)
        for a in args:
            if isinstance(a.source, Gate) and ff not in a.source.consumers:
                a.source.consumers.append(ff)
        self.gates.append(ff)
        return ff

    def _gate(self, op: str, args: list[Arg], node: boolean.Node, path: str) -> Gate:
        if len(args) > MAX_FAN_IN:
            raise SpecError(f"a gate with {len(args)} inputs (at most {MAX_FAN_IN}): give "
                            "part of it a name of its own in `outputs`", path)
        gate = Gate(op, args, node, tex_name=f"G{len(self.gates)}")
        for a in args:
            if isinstance(a.source, Gate):
                a.source.consumers.append(gate)
        self.gates.append(gate)
        return gate

    def _columns(self) -> None:
        """Outputs in the last gate column, flip-flops in one after it, every other
        gate just before its first consumer."""
        depth: dict[int, int] = {}

        def asap(g: Gate) -> int:
            if id(g) not in depth:
                depth[id(g)] = 1 + max((asap(a.source) for a in g.args
                                        if isinstance(a.source, Gate)), default=0)
            return depth[id(g)]

        feeding = [a.source for f in self.flipflops for a in f.args if isinstance(a.source, Gate)]
        last = max((asap(g) for g in [*self.roots, *feeding]), default=0)
        for g in self.gates:
            g.column = 0
        for r in self.roots:
            r.column = last
        self.ff_column = last + 1 if self.flipflops else None
        for f in self.flipflops:
            f.column = last + 1

        def alap(g: Gate) -> int:
            if not g.column:
                g.column = min(alap(c) for c in g.consumers) - 1
            return g.column

        for g in self.gates:
            alap(g)
        self.last = self.ff_column or last

    # -- layout ---------------------------------------------------------------

    def _layout(self) -> None:
        y = 0.0
        for r in self.sinks:
            self._lay(r)
            self._place(r, y - r.box[0])
            y += r.box[1] - r.box[0]

    def _lay(self, g: Gate) -> None:
        """Stack the gate's operand bands; set their rows (relative) and the gate's box."""
        g.laid = True
        bands = []
        for a in g.args:
            if isinstance(a.source, Gate) and not a.source.laid:
                self._lay(a.source)
                a.local = True
                bands.append(a.source.box)
            else:
                bands.append((-LEAF, LEAF))
        pins = g.pins(self.style)
        rows = _stack(bands, pins)
        local = [k for k, a in enumerate(g.args) if a.local]
        c = _centre(rows, pins, local)
        rows = _settle(bands, rows, [p + c for p in pins], local)
        half = g.height(self.style) / 2 + MARGIN
        top, bottom = -half, half
        for a, r, (t, b) in zip(g.args, rows, bands, strict=True):
            a.row = r - c
            top, bottom = min(top, a.row + t), max(bottom, a.row + b)
        g.box = (top, bottom)

    def _place(self, g: Gate, y: float) -> None:
        g.y = y
        for a in g.args:
            a.row += y
            if a.local:
                self._place(a.source, a.row)  # type: ignore[arg-type]

    def _ids(self) -> None:
        """Named gates by name, the others g1, g2, … in reading order."""
        taken = set(self.named) | set(self.inputs)
        k = 0
        for g in sorted(self.gates, key=lambda g: (g.column, g.y)):
            if g.name:
                g.id = g.name
                continue
            k += 1
            while f"g{k}" in taken:
                k += 1
            g.id = f"g{k}"

    def _tracks(self) -> None:
        """Jog tracks per gate: index 0 nearest the gate. Wires going down take tracks
        top to bottom, wires going up bottom to top, so none crosses another."""
        for g in self.gates:
            pins = [g.y + p for p in g.pins(self.style)]
            down = [a for a, p in zip(g.args, pins, strict=True) if a.row < p - EPS]
            up = [a for a, p in zip(g.args, pins, strict=True) if a.row > p + EPS]
            for i, a in enumerate(down):
                a.track = i
            for i, a in enumerate(reversed(up)):
                a.track = i

    def _x(self) -> None:
        """Column positions from the tracks each channel needs: its gates' jogs, then
        one per fan-out branching off the previous column."""
        self.jogs = {c: 0 for c in range(1, self.last + 1)}
        self.branches = dict(self.jogs)
        for g in self.gates:
            used = [a.track for a in g.args if a.track is not None]
            self.jogs[g.column] = max(self.jogs[g.column], max(used, default=-1) + 1)
            for a in g.args:
                if isinstance(a.source, Gate) and not a.local:
                    self.branches[a.source.column + 1] += 1
        width = WIDTH[self.style]
        self.rail_x: dict[str, float] = {}
        x = 0.0
        for i, n in enumerate(self.inputs):  # labels sit on top of the rails
            if i:
                x += max(RAIL, (_label_width(self.inputs[i - 1]) + _label_width(n)) / 2 + 0.15)
            self.rail_x[n] = x
        self.x_in: dict[int, float] = {}
        for c in range(1, self.last + 1):
            x += PAD + TRACK0 + max(self.jogs[c] + self.branches[c] - 1, 0) * TRACK
            self.x_in[c] = x
            x += 2 * FF_HALF if c == self.ff_column else width
        for g in self.gates:  # the out anchor, a flip-flop's centre
            g.x = self.x_in[g.column] + (FF_HALF if isinstance(g, FlipFlop) else width)
        self.fed_back = [f for f in self.flipflops if f.name in self.rail_x]
        # The runs start right of the outputs' names, which sit on the Q leads.
        gap = max([FB_GAP, *(_label_width(f.name) + FB_LABEL_AIR for f in self.fed_back)])
        self.x_fb = {f.name: x + gap + k * TRACK for k, f in enumerate(self.fed_back)}
        self.x_end = max([x + LEAD, *(xf + LEAD for xf in self.x_fb.values())])

    def track_x(self, column: int, index: int) -> float:
        return self.x_in[column] - TRACK0 - index * TRACK

    # -- what the user sees ---------------------------------------------------

    def info(self) -> dict[str, Info]:
        out: dict[str, Info] = {}
        users: dict[str, list[str]] = {n: [] for n in self.inputs}
        for g in self.gates:
            for a in g.args:
                if isinstance(a.source, str) and g.id not in users[a.source]:
                    users[a.source].append(g.id)
        for n in self.inputs:
            feeds = ", ".join(users[n]) or "nothing"
            out[n] = Info(n, f"input {n} → {feeds}")
        names = [n for n in self.inputs if n not in self.excitation] + list(self.excitation)
        for f in self.flipflops:
            pins = ", ".join(f"{pin} = {boolean.to_text(e)}" for pin, e in f.exprs.items())
            text = f"{f.type} flip-flop {f.name}: {pins}"
            if (q := f.next_state(names)) is not None:
                text += f"; {f.name}⁺ = {q}"
            if f.forbidden(names):
                text += "; S = R = 1 can occur, which is not allowed"
            out[f.name] = Info(f.name, text)
        if self.clock:
            out[self.clock] = Info(self.clock, f"clock {self.clock} → "
                                   f"{', '.join(f.name for f in self.flipflops)} (rising edge)")
        for g in self.gates:
            if isinstance(g, FlipFlop):
                continue
            kind = g.op.upper() + " gate"
            if g in self.roots:
                out[g.id] = Info(g.id, f"output {g.name} = {g.text()} ({kind})")
            elif g.name:
                out[g.id] = Info(g.id, f"signal {g.name} = {g.text()} ({kind})")
            else:
                out[g.id] = Info(g.id, f"{kind}: {g.text()}")
        return out


def _label_width(name: str) -> float:
    """Roughly, in cm: a letter is 0.2, a subscript digit 0.14."""
    head = name.rstrip("0123456789")
    return 0.2 * len(head) + 0.14 * (len(name) - len(head))


def _stack(bands: list[tuple[float, float]], want: list[float]) -> list[float]:
    """Rows as close to `want` as stacking the bands top to bottom allows."""
    rows: list[float] = []
    bottom = -float("inf")
    for (top, bot), w in zip(bands, want, strict=True):
        rows.append(max(w, bottom - top))
        bottom = rows[-1] + bot
    return rows


def _centre(rows: list[float], pins: list[float], local: list[int]) -> float:
    """Where the gate goes relative to its stacked operands: one gate operand runs
    straight in; several centre the gate between the first and the last, unless that
    leaves a tiny jog and lining one of them up does not."""
    if not local:
        return 0.0
    i, j = local[0], local[-1]
    centre = (rows[i] + rows[j] - pins[i] - pins[j]) / 2
    options = [centre] + [rows[k] - pins[k] for k in local]

    def tiny(c: float) -> bool:
        return any(EPS < abs(rows[k] - pins[k] - c) < MIN_JOG for k in local)

    return min((c for c in options if not tiny(c)), key=lambda c: abs(c - centre),
               default=centre)


def _settle(bands: list[tuple[float, float]], rows: list[float], want: list[float],
            fixed: list[int]) -> list[float]:
    """Move the free bands (taps) towards their pins, keeping the fixed ones."""
    rows = list(rows)
    n = len(rows)
    k = 0
    while k < n:
        if k in fixed:
            k += 1
            continue
        end = k
        while end < n and end not in fixed:
            end += 1
        lo = rows[k - 1] + bands[k - 1][1] if k else -float("inf")
        hi = rows[end] + bands[end][0] if end < n else float("inf")
        for i in range(k, end):  # downward from lo, then upward from hi
            above = lo if i == k else rows[i - 1] + bands[i - 1][1]
            rows[i] = max(want[i], above - bands[i][0])
        for i in reversed(range(k, end)):
            below = hi if i == end - 1 else rows[i + 1] + bands[i + 1][0]
            rows[i] = min(rows[i], below - bands[i][1])
        for i in range(k, end):  # a tiny jog becomes a clear one where there is room
            d = rows[i] - want[i]
            if EPS < abs(d) < MIN_JOG:
                r = want[i] + (MIN_JOG if d > 0 else -MIN_JOG)
                above = lo if i == k else rows[i - 1] + bands[i - 1][1]
                below = hi if i == end - 1 else rows[i + 1] + bands[i + 1][0]
                if r + bands[i][0] >= above - EPS and r + bands[i][1] <= below + EPS:
                    rows[i] = r
        k = end
    return rows


class Logic(Component):
    kind = "logic"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        Network(spec)
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        net = Network(spec, theme.symbols)
        return Rendered(info=net.info(), svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        net = Network(spec, theme.symbols)
        gates = [_flipflop_tex(g, net) if isinstance(g, FlipFlop) else _gate_tex(g, net)
                 for g in net.gates]  # first: wires end at their anchors
        taps: dict[str, list[tuple[float, str]]] = {n: [] for n in net.inputs}
        wires: dict[Gate, list[str]] = {g: [] for g in net.gates}
        branches = dict.fromkeys(net.branches, 0)
        for g in net.gates:
            pins = [g.y + p for p in g.pins(net.style)]
            for k, (a, pin) in enumerate(zip(g.args, pins, strict=True)):
                route = []
                owner = g
                if isinstance(a.source, Gate):
                    owner = a.source
                    if a.local:
                        route.append(f"({owner.tex_name}.bout)")
                    else:  # a fan-out from a gate laid out elsewhere
                        c = owner.column + 1
                        xb = net.track_x(c, net.jogs[c] + branches[c])
                        branches[c] += 1
                        route += [_pt(xb, owner.y), _pt(xb, a.row)]
                        wires[owner].append(f"\\fill {_pt(xb, owner.y)} circle (1.6pt);")
                elif isinstance(a.source, str):
                    route.append(_pt(net.rail_x[a.source], a.row))
                else:  # a constant: a short lead with its value
                    c = g.column
                    x0 = net.track_x(c, net.jogs[c] + net.branches[c]) - 0.1
                    route.append(f"{_pt(x0, a.row)} node[left] {{${a.source}$}}")
                if a.track is not None:
                    xt = net.track_x(g.column, a.track)
                    route += [_pt(xt, a.row), _pt(xt, pin)]
                route.append(g.anchor(k, a.negated))
                path = "\\draw " + " -- ".join(route) + ";"
                if isinstance(a.source, str):
                    taps[a.source].append((a.row, path))
                else:
                    wires[owner].append(path)

        top = min(r.y + r.box[0] for r in net.sinks) - 0.25
        rails = []
        for n in net.inputs:
            x = net.rail_x[n]
            rows = sorted(r for r, _ in taps[n])
            bottom = rows[-1] if rows else top + 0.3
            if n in net.x_fb:  # a flip-flop's output, fed back over the top
                k, f = next((k, f) for k, f in enumerate(net.fed_back) if f.name == n)
                xf, yt = net.x_fb[n], top - (k + 1) * FB_TRACK
                rail = (f"\\draw ({f.tex_name}.pin 6) -- {_pt(xf, f.q_row)} -- "
                        f"{_pt(xf, yt)} -- {_pt(x, yt)} -- {_pt(x, bottom)};\n"
                        f"\\node[below right, inner sep=1pt, font=\\small] at {_pt(x, yt)} "
                        f"{{${boolean.name_tex(n)}$}};")
            else:
                rail = (f"\\draw {_pt(x, top)} node[above] {{${boolean.name_tex(n)}$}} -- "
                        f"{_pt(x, bottom)};")
            rails += [f"\\begin{{scope}}[napkin id={n}]", rail,
                      *(path for _, path in taps[n]),
                      *(f"\\fill {_pt(x, r)} circle (1.6pt);" for r in rows[:-1]),
                      "\\end{scope}"]
        nets = []  # a gate's wires to its consumers: a second scope with its id
        for g in net.gates:
            if wires[g]:
                nets += [f"\\begin{{scope}}[napkin id={g.id}]", *wires[g], "\\end{scope}"]
        ports = "european ports" if net.style == "iec" else "ieee ports"
        return "\n".join([f"\\begin{{tikzpicture}}[{ports}, no leads]",
                          "\\ctikzset{tripoles/european not symbol=ieee circle}",
                          *([FF_SETTINGS] if net.flipflops else []),
                          *gates, *rails, *nets, *_clock_tex(net), "\\end{tikzpicture}"])


def _flipflop_tex(f: FlipFlop, net: Network) -> str:
    """The flip-flop and, unless it is fed back, its output lead."""
    opts = [f"flipflop {f.type}"] + (["flipflop def={c2=1}"] if f.type == "SR" else [])
    label = f"${boolean.name_tex(f.name)}$"
    out = [f"\\begin{{scope}}[napkin id={f.id}]",
           f"\\node[{', '.join(opts)}] ({f.tex_name}) at {_pt(f.x, f.y)} {{}};"]
    if f.name in net.x_fb:
        out.append(f"\\node[above right, inner sep=1pt, font=\\small] at ({f.tex_name}.pin 6) "
                   f"{{{label}}};")
    else:
        out.append(f"\\draw ({f.tex_name}.pin 6) -- {_pt(net.x_end, f.q_row)} "
                   f"node[right] {{{label}}};")
    out.append("\\end{scope}")
    return "\n".join(out)


def _clock_tex(net: Network) -> list[str]:
    """One line from the left, under everything, up in front of the flip-flops."""
    if not net.clock:
        return []
    xc = net.x_in[net.ff_column] - CLOCK_X  # type: ignore[index]
    yc = max(r.y + r.box[1] for r in net.sinks) + 0.3
    x0 = min(net.rail_x.values(), default=xc - 1.0) - 0.5
    rows = sorted(f.clock_row for f in net.flipflops)
    return [f"\\begin{{scope}}[napkin id={net.clock}]",
            f"\\draw {_pt(x0, yc)} node[left] {{${boolean.name_tex(net.clock)}$}} -- "
            f"{_pt(xc, yc)} -- {_pt(xc, rows[0])};",
            *(f"\\draw {_pt(xc, f.clock_row)} -- ({f.tex_name}.pin {FF_TYPES[f.type][1]});"
              for f in net.flipflops),
            *(f"\\fill {_pt(xc, r)} circle (1.6pt);" for r in rows[1:]),
            "\\end{scope}"]


def _pt(x: float, y: float) -> str:
    """A layout point (y downward) as TikZ coordinates."""
    return f"({x:.3f},{-y:.3f})"


def _gate_tex(g: Gate, net: Network) -> str:
    """The gate, its input bubbles, and its output lead or net label."""
    n, style = len(g.args), net.style
    opts = [f"{g.op} port"]
    if g.op != "not":
        opts.append(f"number inputs={n}")
        if style == "iec" and g.height(style) > BODY["iec"]:
            opts.append(f"circuitikz/tripoles/european {g.op} port/height="
                        f"{g.height(style) / RLEN:.4f}")
    opts.append("anchor=out")
    out = [f"\\begin{{scope}}[napkin id={g.id}]",
           f"\\node[{', '.join(opts)}] ({g.tex_name}) at {_pt(g.x, g.y)} {{}};"]
    out += [f"\\node[notcirc, anchor=east] ({g.tex_name}N{k + 1}) at "
            f"({g.tex_name}.bin {k + 1}) {{}};" for k, a in enumerate(g.args) if a.negated]
    label = f"${boolean.name_tex(g.name)}$" if g.name else ""
    if g in net.roots:
        out.append(f"\\draw ({g.tex_name}.bout) -- {_pt(net.x_end, g.y)} "
                   f"node[right] {{{label}}};")
    elif g.name:
        out.append(f"\\node[above right, inner sep=1pt, font=\\small] at ({g.tex_name}.out) "
                   f"{{{label}}};")
    out.append("\\end{scope}")
    return "\n".join(out)
