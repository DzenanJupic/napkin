"""pinout: a board or IC package view drawn from part data, one id group per pin."""

from __future__ import annotations

from typing import Any

from ..blocks import SpecError
from ..parts import numbered, pin_number
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered, tex_escape

DEFAULT_GROUPS = ("adc", "uart", "usb", "strap", "board")
ALL_GROUPS = ("adc", "uart", "spi", "i2c", "jtag", "usb", "clock", "strap", "board", "arduino")

# fill, text colour. Pin-type colours name the pin; group colours tag functions.
COLORS = {
    "power": ("C62828", "white"), "gnd": ("212121", "white"), "io": ("E0E0E0", "black"),
    "nc": ("FFFFFF", "black"), "other": ("BDBDBD", "black"),
    "adc": ("F9A825", "black"), "uart": ("455A64", "white"), "spi": ("6A1B9A", "white"),
    "i2c": ("00838F", "white"), "jtag": ("8D6E63", "white"), "usb": ("1565C0", "white"),
    "clock": ("9E9D24", "white"), "strap": ("D84315", "white"), "board": ("FFF176", "black"),
    "arduino": ("B3E5FC", "black"),
}

MM = 0.3  # cm per board millimetre
PITCH = 2.54  # mm
DIP_WIDTH = 6.35  # mm: the body of a 300 mil DIP
DIP_END = 1.0  # mm of body beyond the outer pins
DIP_LEAD = 1.2  # mm a lead sticks out


def _color_name(key: str) -> str:
    return "napkin" + key.replace("-", "")


def _source_keys(src: str, sources: dict[str, Any]) -> list[str]:
    """`ds Table 3-3, sch` -> [ds, sch]."""
    keys = (segment.split()[0] for segment in src.split(","))
    return [key for key in keys if key in sources]


class Pinout(Component):
    kind = "pinout"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        part = self.env.parts.get(spec["part"])
        for pin in spec.get("highlight", []):
            if pin not in part["pins"]:
                raise SpecError(f"no pin `{pin}` on {spec['part']} "
                                f"(pins: {', '.join(part['pins'])})", "highlight")
        labels = spec.get("labels")
        if isinstance(labels, list):
            for group in labels:
                if group not in ALL_GROUPS:
                    raise SpecError(f"unknown group `{group}` (groups: {', '.join(ALL_GROUPS)})",
                                    "labels")
        return spec

    def groups(self, spec: dict[str, Any]) -> tuple[str, ...]:
        labels = spec.get("labels")
        if labels == "all":
            return ALL_GROUPS
        return tuple(labels) if isinstance(labels, list) else DEFAULT_GROUPS

    def info(self, part: dict[str, Any]) -> dict[str, Info]:
        sources = part["sources"]
        out = {}
        numbers = _numbers(part["board"])
        for pin_id, pin in part["pins"].items():
            lines: list[str] = []
            if pin.get("fn"):
                lines.append("Functions: " + ", ".join(pin["fn"]))
            notes = list(pin.get("notes", []))
            if pin["type"] == "io":
                notes += part.get("io_limits", [])
            cited: list[str] = []
            for note in notes:
                lines.append(f"{note['text']} [{note['src']}]")
                cited += [k for k in _source_keys(note["src"], sources) if k not in cited]
            refs = [{"label": k, **sources[k]} for k in cited]
            silk = pin.get("silk")
            where = [f"pin {numbers[pin_id]}"] if pin_id in numbers else []
            where += [f"silkscreen “{silk}”"] if silk and silk != pin_id else []
            title = pin.get("name", pin_id) + (f" ({', '.join(where)})" if where else "")
            out[pin_id] = Info(title, pin["summary"], lines, refs)
        return out

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        part = self.env.parts.get(spec["part"])
        svg = await self.static_svg(spec, theme)
        return Rendered(info=self.info(part), svg=svg, data={"part": part["name"]})

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        part = self.env.parts.get(spec["part"])
        board = part["board"]
        dip = board.get("style") == "dip"
        rows = board["rows"]
        per_row = max(len(row) for row in rows.values())
        if dip:
            w, h = DIP_WIDTH * MM, ((per_row - 1) * PITCH + 2 * DIP_END) * MM
        else:
            w, h = (v * MM for v in board["size"])
        groups = self.groups(spec)
        highlight = set(spec.get("highlight", []))
        numbers = _numbers(board)
        lines = [tex_color(_color_name(k), "#" + fill) for k, (fill, _) in COLORS.items()]
        lines += [
            tex_color("napkinaccent", theme.accent),
            tex_color("napkinpcb", "#1F2A30"),
            tex_color("napkinpad", "#D4A537"),
            tex_color("napkinic", "#2B2B2B"),
            tex_color("napkinlead", "#A7A9AC"),
            "\\begin{tikzpicture}[font=\\sffamily,",
            "  chip/.style={rounded corners=1.5pt, inner xsep=2.5pt, inner ysep=0pt,"
            " minimum height=0.46cm, font=\\sffamily\\scriptsize},",
            "  lead/.style={line width=0.5pt, black!45}]",
        ]
        lines += _dip_body(w, h) if dip else _board_body(board, part["name"], w, h)
        if dip:
            label = "\\\\".join(tex_escape(t) for t in board.get("label", [part["name"]]))
            lines.append(f"\\node[white, align=center, rotate=90, font=\\sffamily\\small] at "
                         f"({w / 2:.3f},{h / 2:.3f}) {{{label}}};")
        for side, row in rows.items():
            top = h / 2 + (len(row) - 1) * PITCH * MM / 2
            for i, pin_id in enumerate(row):
                y = top - i * PITCH * MM
                lines += self._pin(part["pins"][pin_id], pin_id, side, w, y, groups,
                                   pin_id in highlight, f"{side[0]}{i}", dip,
                                   numbers.get(pin_id))
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def _pin(self, pin: dict[str, Any], pin_id: str, side: str, w: float, y: float,
             groups: tuple[str, ...], highlighted: bool, key: str, dip: bool,
             number: int | None) -> list[str]:
        left = side == "left"
        anchor, step = ("east", "west") if left else ("west", "east")
        shift = "-1.2pt" if left else "1.2pt"
        inner = "west" if left else "east"  # text inside the body starts at its edge
        ring = "napkinaccent" if highlighted else "napkinpad"
        lines = [f"\\napkinbegin{{{pin_id}}}%"]
        if dip:  # a lead out of the body, its number inside
            out = -DIP_LEAD * MM if left else w + DIP_LEAD * MM
            edge = out
            lead = "napkinaccent" if highlighted else "napkinlead"
            lines.append(f"\\fill[{lead}] ({0 if left else w:.3f},{y - 0.07:.3f}) rectangle "
                         f"({out:.3f},{y + 0.07:.3f});")
            text_x = 0.1 if left else w - 0.1
        else:  # a pad on the board, the silkscreen (or number) beside it
            px = 1.5 * MM if left else w - 1.5 * MM
            edge = -0.25 if left else w + 0.25
            lines.append(f"\\draw[lead] ({px:.3f},{y:.3f}) -- ({edge:.3f},{y:.3f});")
            lines.append(f"\\fill[{ring}] ({px:.3f},{y:.3f}) circle (0.17);")
            lines.append(f"\\fill[napkinpcb] ({px:.3f},{y:.3f}) circle (0.08);")
            text_x = px + (0.22 if left else -0.22)
        silk = pin.get("silk") or (str(number) if number else None)
        if silk:
            lines.append(f"\\node[white, anchor={inner}, font=\\sffamily\\tiny] at "
                         f"({text_x:.3f},{y:.3f}) {{{tex_escape(silk)}}};")
        _, ink = COLORS.get(pin["type"], COLORS["other"])
        border = ", draw=napkinaccent, line width=1.2pt" if highlighted else ""
        lines.append(f"\\node[chip, fill={_color_name(pin['type'])}, text={ink}{border}, "
                     f"anchor={anchor}] ({key}c0) at ({edge:.3f},{y:.3f}) "
                     f"{{\\strut {tex_escape(pin.get('name', pin_id))}}};")
        prev = f"{key}c0"
        for j, (name, group) in enumerate(pin.get("fn", {}).items(), 1):
            if group not in groups:
                continue
            _, ink = COLORS.get(group, COLORS["other"])
            lines.append(f"\\node[chip, fill={_color_name(group if group in COLORS else 'other')},"
                         f" text={ink}, anchor={anchor}, xshift={shift}] ({key}c{j}) at "
                         f"({prev}.{step}) {{\\strut {tex_escape(name)}}};")
            prev = f"{key}c{j}"
        lines.append("\\napkinend%")
        return lines


def _numbers(board: dict[str, Any]) -> dict[str, int]:
    """Pin id → its number, for a part whose pins are numbered."""
    if not numbered(board):
        return {}
    per_row = max(len(row) for row in board["rows"].values())
    return {pin: pin_number(side, i, per_row) for side, row in board["rows"].items()
            for i, pin in enumerate(row)}


def _board_body(board: dict[str, Any], name: str, w: float, h: float) -> list[str]:
    """A PCB with its connector and its name."""
    lines = [f"\\fill[napkinpcb, rounded corners=0.25cm] (0,0) rectangle ({w:.3f},{h:.3f});"]
    if board.get("connector") in ("usb-c", "micro-usb"):
        cw, ch = 9.0 * MM, 3.2 * MM
        lines.append(f"\\fill[black!30, rounded corners=0.08cm] ({(w - cw) / 2:.3f},"
                     f"{h - ch + 0.35:.3f}) rectangle ({(w + cw) / 2:.3f},{h + 0.35:.3f});")
    text = "\\\\".join(tex_escape(t) for t in board.get("label", [name]))
    lines.append(f"\\node[white, align=center, font=\\sffamily\\small] at "
                 f"({w / 2:.3f},{h * 0.42:.3f}) {{{text}}};")
    return lines


def _dip_body(w: float, h: float) -> list[str]:
    """A DIP body, top view: the notch at the top, the dot by pin 1."""
    notch = 0.75 * MM
    return [f"\\fill[napkinic, rounded corners=0.06cm] (0,0) rectangle ({w:.3f},{h:.3f});",
            f"\\draw[white!55!napkinic, line width=0.8pt] ({w / 2 - notch:.3f},{h:.3f}) "
            f"arc (180:360:{notch:.3f});",
            f"\\fill[white!55!napkinic] ({0.42:.3f},{h - 0.32:.3f}) circle (0.07);"]
