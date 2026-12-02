"""Document themes: symbol standard and palette, shared by all renderers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from .blocks import SpecError

# Okabe–Ito: distinguishable with the common colour-vision deficiencies.
OKABE_ITO = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000")


@dataclass(frozen=True)
class Theme:
    symbols: str = "iec"  # iec (European) | ieee (American) circuit symbols
    palette: tuple[str, ...] = OKABE_ITO
    accent: str = "#D55E00"  # agent highlights
    FIELDS: ClassVar[tuple[str, ...]] = ("symbols", "palette", "accent")

    def color(self, i: int) -> str:
        return self.palette[i % len(self.palette)]

    def to_json(self) -> dict[str, Any]:
        return {"symbols": self.symbols, "palette": list(self.palette), "accent": self.accent}

    @classmethod
    def from_meta(cls, meta: dict[str, Any] | None) -> Theme:
        """Build a theme from a document's front matter `theme:` mapping."""
        raw = (meta or {}).get("theme") or {}
        if not isinstance(raw, dict):
            raise SpecError("expected a mapping like {symbols: iec}", "theme")
        unknown = set(raw) - set(cls.FIELDS)
        if unknown:
            raise SpecError(f"unknown field `{min(unknown)}` "
                            f"(allowed: {', '.join(cls.FIELDS)})", "theme")
        symbols = raw.get("symbols", "iec")
        if symbols not in ("iec", "ieee"):
            raise SpecError("must be iec or ieee", "theme.symbols")
        palette = raw.get("palette", OKABE_ITO)
        if not (isinstance(palette, list | tuple) and palette and all(_is_hex(c) for c in palette)):
            raise SpecError("expected a list of #rrggbb colours", "theme.palette")
        accent = raw.get("accent", cls.accent)
        if not _is_hex(accent):
            raise SpecError("expected a #rrggbb colour", "theme.accent")
        return cls(symbols=symbols, palette=tuple(palette), accent=accent)


def _is_hex(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 7 and value[0] == "#" and all(
        c in "0123456789abcdefABCDEF" for c in value[1:])


def tex_color(name: str, hex_color: str) -> str:
    return f"\\definecolor{{{name}}}{{HTML}}{{{hex_color[1:].upper()}}}"
