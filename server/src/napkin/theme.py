"""Document themes: the drawing conventions a course uses, shared by all renderers.

A document sets them in its front matter, as a preset name or a mapping:

    theme: din
    theme: {preset: din, axes: box}
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any

from .blocks import SpecError

# Okabe–Ito: distinguishable with the common colour-vision deficiencies.
OKABE_ITO = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000")

CHOICES = {
    "symbols": ("iec", "ieee"),  # European (DIN EN 60617) or American circuit symbols
    "voltages": ("curved", "straight"),  # voltage arrows beside elements: curved or straight
    "decimal": ("point", "comma"),
    "units": ("slash", "in"),  # axis labels `t / ms` (ISO 80000) or `t in ms` (DIN 461)
    "axes": ("box", "middle"),  # plots: framed with a grid, or axes through the origin
    "vectors": ("arrow", "bold", "plain"),  # vector labels: \vec a, bold a, or a
}


@dataclass(frozen=True)
class Theme:
    symbols: str = "iec"
    voltages: str = "curved"
    decimal: str = "point"
    units: str = "slash"
    axes: str = "box"
    vectors: str = "arrow"
    palette: tuple[str, ...] = OKABE_ITO
    accent: str = "#D55E00"  # agent highlights and emphasis
    helper: str = "#6B7280"  # helper lines, secondary marks

    def color(self, i: int) -> str:
        return self.palette[i % len(self.palette)]

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {f.name: getattr(self, f.name) for f in fields(self)}
        out["palette"] = list(self.palette)
        return out

    @classmethod
    def from_meta(cls, meta: dict[str, Any] | None) -> Theme:
        """The theme from a document's front matter (`theme:`)."""
        raw = (meta or {}).get("theme") or {}
        if isinstance(raw, str):
            raw = {"preset": raw}
        if not isinstance(raw, dict):
            raise SpecError("expected a preset name or a mapping like {preset: din}", "theme")
        raw = dict(raw)
        preset = raw.pop("preset", "default")
        if preset not in PRESETS:
            raise SpecError(f"unknown preset `{preset}` (presets: {', '.join(PRESETS)})",
                            "theme.preset")
        allowed = [f.name for f in fields(cls)]
        unknown = set(raw) - set(allowed)
        if unknown:
            raise SpecError(f"unknown field `{min(unknown)}` (allowed: preset, "
                            f"{', '.join(allowed)})", "theme")
        for key, options in CHOICES.items():
            if key in raw and raw[key] not in options:
                raise SpecError(f"must be one of {', '.join(options)}", f"theme.{key}")
        for key in ("accent", "helper"):
            if key in raw and not _is_hex(raw[key]):
                raise SpecError("expected a #rrggbb colour", f"theme.{key}")
        if "palette" in raw:
            palette = raw["palette"]
            if not (isinstance(palette, list) and palette and all(map(_is_hex, palette))):
                raise SpecError("expected a list of #rrggbb colours", "theme.palette")
            raw["palette"] = tuple(palette)
        return replace(PRESETS[preset], **raw)


PRESETS = {
    "default": Theme(),
    # German textbook conventions: DIN EN 60617 symbols with straight voltage
    # arrows, decimal comma, `t in ms`, axes through the origin, drawn for print
    # (black first, then a dark blue and a dark red).
    "din": Theme(symbols="iec", voltages="straight", decimal="comma", units="in", axes="middle",
                 palette=("#000000", "#1F3A5F", "#9B1C1C", "#6B7280"), accent="#1F3A5F",
                 helper="#6B7280"),
}


def _is_hex(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 7 and value[0] == "#" and all(
        c in "0123456789abcdefABCDEF" for c in value[1:])


def tex_color(name: str, hex_color: str) -> str:
    """A colour definition for a figure's first lines. The `%` keeps the line end
    from adding a space before the picture (figures are set in an hbox)."""
    return f"\\definecolor{{{name}}}{{HTML}}{{{hex_color[1:].upper()}}}%"
