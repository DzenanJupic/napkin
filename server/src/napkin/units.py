"""SI-suffixed number literals (`4.7k`, `100nF`, `5ms`) and their formatting.

The grammar is shared with the browser (`web/renderer/src/units.ts`) and pinned
by `conformance/expr.json`. See `docs/expressions.md`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

PREFIXES: dict[str, float] = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "M": 1e6,
    "meg": 1e6,
    "Meg": 1e6,
    "MEG": 1e6,
    "G": 1e9,
    "T": 1e12,
}

UNITS: frozenset[str] = frozenset(
    {"s", "Hz", "V", "A", "Ω", "Ohm", "F", "H", "W", "S", "C", "J", "K", "eV"}
)

# Longest prefixes first so `meg` wins over `m`.
_PREFIX_ORDER = sorted(PREFIXES, key=len, reverse=True)

NUMBER_RE = re.compile(r"(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
SUFFIX_RE = re.compile(r"[A-Za-zµΩ]+")


class SuffixError(ValueError):
    pass


@dataclass(frozen=True)
class Quantity:
    value: float
    unit: str | None = None


def split_suffix(suffix: str) -> tuple[float, str | None]:
    """`ms` -> (1e-3, "s"), `k` -> (1e3, None), `F` -> (1, "F")."""
    if suffix in UNITS:
        return 1.0, _canonical_unit(suffix)
    for prefix in _PREFIX_ORDER:
        if suffix.startswith(prefix):
            rest = suffix[len(prefix) :]
            if rest == "":
                return PREFIXES[prefix], None
            if rest in UNITS:
                return PREFIXES[prefix], _canonical_unit(rest)
    raise SuffixError(
        f"unknown suffix `{suffix}`: use an SI prefix (f p n u m k M G T) and/or a unit "
        f"({' '.join(sorted(UNITS - {'Ohm'}))}); write `*` to multiply"
    )


def _canonical_unit(unit: str) -> str:
    return "Ω" if unit == "Ohm" else unit


def parse_quantity(text: str | float) -> Quantity:
    """Parse a bare literal such as `4.7k`, `-5ms` or `3.3`."""
    if isinstance(text, bool):
        raise SuffixError(f"expected a number, got `{text}`")
    if isinstance(text, (int, float)):
        return Quantity(float(text))
    s = text.strip()
    sign = 1.0
    if s[:1] in "+-":
        sign = -1.0 if s[0] == "-" else 1.0
        s = s[1:].lstrip()
    m = NUMBER_RE.match(s)
    if not m:
        raise SuffixError(f"expected a number like `4.7k` or `5ms`, got `{text}`")
    value = float(m.group(0))
    rest = s[m.end() :]
    if not rest:
        return Quantity(sign * value)
    if not SUFFIX_RE.fullmatch(rest):
        raise SuffixError(f"expected a number like `4.7k` or `5ms`, got `{text}`")
    scale, unit = split_suffix(rest)
    return Quantity(sign * value * scale, unit)


# Display prefixes, in the order engineers read them.
_DISPLAY = [(1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"),
            (1e-6, "µ"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")]


def choose_prefix(magnitude: float) -> tuple[float, str]:
    """Scale and prefix that put `magnitude` into [1, 1000)."""
    if not math.isfinite(magnitude) or magnitude == 0:
        return 1.0, ""
    for scale, prefix in _DISPLAY:
        if magnitude >= scale * 0.9995:
            return scale, prefix
    return _DISPLAY[-1]


def _scaled(value: float, digits: int, unit: str | None) -> tuple[str, str]:
    """Mantissa text and display prefix: `0.0015, "s"` -> (`1.5`, `m`). Without a
    unit, a value below 1 stays a plain number (`0.8`, `1e-05`): `800m` reads as metres."""
    if not unit and abs(value) < 1:
        return f"{value:.{digits}g}", ""
    scale, prefix = choose_prefix(abs(value))
    text = f"{value / scale:.{digits}g}"
    if "e" in text:  # rounding pushed it over 1000; fall back to plain notation
        return f"{value:.{digits}g}", ""
    return text, prefix


def format_si(value: float, unit: str | None = None, digits: int = 3, ascii: bool = False,
              decimal: str = "point") -> str:
    """`0.0015, "s"` -> `1.5ms`; `0.8` -> `0.8`. `ascii` writes `u` for micro (for
    specs); `decimal="comma"` writes `1,5ms`."""
    if not math.isfinite(value):
        return str(value)
    text, prefix = _scaled(value, digits, unit)
    if ascii and prefix == "µ":
        prefix = "u"
    if decimal == "comma":
        text = text.replace(".", ",")
    return f"{text}{prefix}{unit or ''}"


def format_number_tex(value: float, digits: int = 4, decimal: str = "point") -> str:
    """A plain number for TeX, `{,}` as decimal comma."""
    text = f"{value:.{digits}g}"
    if "e" in text and value == round(value) and abs(value) < 1e6:
        text = str(round(value))  # 10000, not 1·10^4
    if "e" in text:
        mantissa, exp = text.split("e")
        text = f"{mantissa}\\cdot 10^{{{int(exp)}}}"
    return text.replace(".", "{,}") if decimal == "comma" else text


def unit_tex(prefix: str, unit: str | None) -> str:
    """`µ`, `F` -> `\\mu\\mathrm{F}`."""
    p = "\\mu" if prefix == "µ" else f"\\mathrm{{{prefix}}}" if prefix else ""
    u = "\\Omega" if unit == "Ω" else f"\\mathrm{{{unit}}}" if unit else ""
    return p + u


def format_si_tex(value: float, unit: str | None = None, digits: int = 3,
                  decimal: str = "point") -> str:
    """`1e-7, "F"` -> `100\\,\\mathrm{n}\\mathrm{F}` (TeX math)."""
    if not math.isfinite(value):
        return str(value)
    text, prefix = _scaled(value, digits, unit)
    if "e" in text:  # a plain number in e-notation
        text = format_number_tex(value, digits, decimal)
    elif decimal == "comma":
        text = text.replace(".", "{,}")
    units = unit_tex(prefix, unit)
    return f"{text}\\,{units}" if units else text
