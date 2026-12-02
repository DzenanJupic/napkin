"""pinout: a board view drawn from part data, one id group per pin."""

from __future__ import annotations

from typing import Any

from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered, tex_escape

DEFAULT_GROUPS = ("adc", "uart", "usb", "strap", "board")
ALL_GROUPS = ("adc", "touch", "pwm", "uart", "spi", "i2c", "jtag", "usb", "nfc", "clock", "strap", "board",
              "arduino")

# fill, text colour. Pin-type colours name the pin; group colours tag functions.
COLORS = {
    "power": ("C62828", "white"), "gnd": ("212121", "white"), "io": ("E0E0E0", "black"),
    "nc": ("FFFFFF", "black"), "other": ("BDBDBD", "black"),
    "adc": ("F9A825", "black"), "uart": ("455A64", "white"), "spi": ("6A1B9A", "white"),
    "i2c": ("00838F", "white"), "jtag": ("8D6E63", "white"), "usb": ("1565C0", "white"),
    "clock": ("9E9D24", "white"), "strap": ("D84315", "white"), "board": ("FFF176", "black"),
    "arduino": ("B3E5FC", "black"), "pwm": ("AD1457", "white"), "touch": ("C0CA33", "black"),
    "nfc": ("00897B", "white"),
}

MM = 0.3  # cm per board millimetre
PITCH = 2.54  # mm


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
            title = pin_id if not silk or silk == pin_id else f"{pin_id} (silkscreen “{silk}”)"
            out[pin_id] = Info(title, pin["summary"], lines, refs)
        return out

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        part = self.env.parts.get(spec["part"])
        svg = await self.static_svg(spec, theme)
        return Rendered(info=self.info(part), svg=svg, data={"part": part["name"]})

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        part = self.env.parts.get(spec["part"])
        board = part["board"]
        width, height = board["size"]
        groups = self.groups(spec)
        highlight = set(spec.get("highlight", []))
        w, h = width * MM, height * MM
        lines = [tex_color(_color_name(k), "#" + fill) for k, (fill, _) in COLORS.items()]
        lines += [
            tex_color("napkinaccent", theme.accent),
            tex_color("napkinpcb", "#1F2A30"),
            tex_color("napkinpad", "#D4A537"),
            "\\begin{tikzpicture}[font=\\sffamily,",
            "  chip/.style={rounded corners=1.5pt, inner xsep=2.5pt, inner ysep=0pt,"
            " minimum height=0.46cm, font=\\sffamily\\scriptsize},",
            "  lead/.style={line width=0.5pt, black!45}]",
            f"\\fill[napkinpcb, rounded corners=0.25cm] (0,0) rectangle ({w:.3f},{h:.3f});",
        ]
        if board.get("connector") in ("usb-c", "micro-usb"):
            cw, ch = 9.0 * MM, 3.2 * MM
            lines.append(f"\\fill[black!30, rounded corners=0.08cm] ({(w - cw) / 2:.3f},"
                         f"{h - ch + 0.35:.3f}) rectangle ({(w + cw) / 2:.3f},{h + 0.35:.3f});")
        label = board.get("label", [part["name"]])
        text = "\\\\".join(tex_escape(t) for t in label)
        lines.append(f"\\node[white, align=center, font=\\sffamily\\small] at "
                     f"({w / 2:.3f},{h * 0.42:.3f}) {{{text}}};")
        for side, row in board["rows"].items():
            n = len(row)
            top = h / 2 + (n - 1) * PITCH * MM / 2
            for i, pin_id in enumerate(row):
                y = top - i * PITCH * MM
                lines += self._pin(part["pins"][pin_id], pin_id, side, w, y, groups,
                                   pin_id in highlight, f"{side[0]}{i}")
        lines.append("\\end{tikzpicture}")
        return "\n".join(lines)

    def _pin(self, pin: dict[str, Any], pin_id: str, side: str, w: float, y: float,
             groups: tuple[str, ...], highlighted: bool, key: str) -> list[str]:
        left = side == "left"
        inset = 1.5 * MM
        px = inset if left else w - inset
        edge = -0.25 if left else w + 0.25
        anchor, step = ("east", "west") if left else ("west", "east")
        shift = "-1.2pt" if left else "1.2pt"
        silk_anchor = "west" if left else "east"
        silk_x = px + (0.22 if left else -0.22)
        lines = [f"\\napkinbegin{{{pin_id}}}%"]
        lines.append(f"\\draw[lead] ({px:.3f},{y:.3f}) -- ({edge:.3f},{y:.3f});")
        ring = "napkinaccent" if highlighted else "napkinpad"
        lines.append(f"\\fill[{ring}] ({px:.3f},{y:.3f}) circle (0.17);")
        lines.append(f"\\fill[napkinpcb] ({px:.3f},{y:.3f}) circle (0.08);")
        if pin.get("silk"):
            lines.append(f"\\node[white, anchor={silk_anchor}, font=\\sffamily\\tiny] at "
                         f"({silk_x:.3f},{y:.3f}) {{{tex_escape(pin['silk'])}}};")
        _, ink = COLORS.get(pin["type"], COLORS["other"])
        border = ", draw=napkinaccent, line width=1.2pt" if highlighted else ""
        lines.append(f"\\node[chip, fill={_color_name(pin['type'])}, text={ink}{border}, "
                     f"anchor={anchor}] ({key}c0) at ({edge:.3f},{y:.3f}) "
                     f"{{\\strut {tex_escape(pin_id)}}};")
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
