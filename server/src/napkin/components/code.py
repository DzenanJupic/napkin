"""code: a listing with line numbers and highlighted lines.

Pygments lexes the code; token colours come from the theme's palette, so
listings match the course's figures and stay colour-blind safe. The figure
is TikZ, one scope per line (`L5`), so lines are clickable and
`napkin_update {highlight: [7]}` steps through the code.
"""

from __future__ import annotations

import re
from typing import Any

from pygments.lexers import get_lexer_by_name
from pygments.token import Comment, Keyword, Name, Number, String, Token, _TokenType
from pygments.util import ClassNotFound

from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

PITCH = 1.25  # em between baselines (in the typewriter font, a character is 0.5em)
ASCENT, DESCENT = 0.85, 0.4  # em of a highlight above and below the baseline
LANGS = "c, cpp, python, rust, vhdl, verilog, gas, armasm, matlab"
# Token kind -> palette index, or "helper" (grey, italic) for comments.
COLORS: dict[_TokenType, int | str] = {
    Keyword: 0, Name.Builtin: 0, String: 2, Number: 1, Comment: "helper",
    Comment.Preproc: 3, Comment.PreprocFile: 2, Name.Decorator: 3, Name.Attribute: 3,
}
# Typewriter glyphs by code point: OT1 typewriter has ASCII in place, except
# the straight quote (13) and the grave (18); `\ ` is a fixed-width space.
ESCAPE = {c: f"{{\\char{ord(c)}}}" for c in "\\{}$&#^_%~"}
ESCAPE |= {"'": "{\\char13}", "`": "{\\char18}", " ": "\\ "}
RANGE = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$")
INFO_CHARS = 60


def _color(kind: _TokenType) -> int | str | None:
    while kind is not Token:
        if kind in COLORS:
            return COLORS[kind]
        kind = kind.parent
    return None


def _escape(text: str, where: str) -> str:
    for c in text:
        if not (" " <= c <= "~" or (c.isalpha() and 0xC0 <= ord(c) <= 0xFF)):  # ASCII, ä é ß
            raise SpecError(f"`{c}` can't be typeset in a listing; write it in ASCII", where)
    return "".join(ESCAPE.get(c, c) for c in text)


class Listing:
    """The checked spec: lines of tokens, numbers, highlighted lines."""

    def __init__(self, spec: dict[str, Any]):
        lang = str(spec.get("lang", "text"))
        try:
            lexer = get_lexer_by_name(lang, stripnl=False, ensurenl=False)
        except ClassNotFound:
            raise SpecError(f"unknown language `{lang}`; Pygments names like {LANGS}",
                            "lang") from None
        code = str(spec["code"]).expandtabs(4).rstrip("\n")
        self.first = int(spec.get("first", 1))
        self.numbers = bool(spec.get("numbers", True))
        self.text = code.split("\n")
        self.lines: list[list[tuple[_TokenType, str]]] = [[]]
        for kind, value in lexer.get_tokens(code):
            for k, part in enumerate(value.split("\n")):
                if k:
                    self.lines.append([])
                if part:
                    self.lines[-1].append((kind, part))
        self.lines = self.lines[:len(self.text)]
        self.highlight = self._lines(spec.get("highlight", []))

    def number(self, k: int) -> int:
        return self.first + k

    def _lines(self, value: Any) -> set[int]:
        """`[3, "5-7"]` or `"3, 5-7"` -> {3, 5, 6, 7}, as displayed numbers."""
        items = value.split(",") if isinstance(value, str) else value
        last = self.number(len(self.text) - 1)
        out: set[int] = set()
        for item in items:
            m = RANGE.match(str(item))
            if not m:
                raise SpecError(f"expected line numbers like 3 or \"5-7\" (got `{item}`)",
                                "highlight")
            lo, hi = int(m[1]), int(m[2] or m[1])
            for n in (lo, hi):
                if not self.first <= n <= last:
                    raise SpecError(f"line {n} is not in the listing (lines {self.first}–"
                                    f"{last})", "highlight")
            out |= set(range(lo, hi + 1))
        return out


class Code(Component):
    kind = "code"
    layout_checked = False  # a listing: lines of text, set in a grid

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        listing = Listing(spec)
        for k, tokens in enumerate(listing.lines):
            for _, text in tokens:
                _escape(text, f"code: line {listing.number(k)}")
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        listing = Listing(spec)
        info = {}
        for k, text in enumerate(listing.text):
            n = listing.number(k)
            shown = text.strip()
            if len(shown) > INFO_CHARS:
                shown = shown[:INFO_CHARS - 1] + "…"
            mark = ", highlighted" if n in listing.highlight else ""
            info[f"L{n}"] = Info(f"L{n}", f"line {n}{mark}: {shown}")
        return Rendered(info=info, svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        listing = Listing(spec)
        width = max((len(t) for t in listing.text), default=0) * 0.5
        out = [tex_color("napkinaccent", theme.accent), tex_color("napkinhelper", theme.helper),
               "{\\fontencoding{OT1}\\ttfamily\\small\\selectfont%",
               "\\begin{tikzpicture}[every node/.style={inner sep=0pt}]"]
        for k, tokens in enumerate(listing.lines):
            n, y = listing.number(k), -k * PITCH
            out.append(f"\\begin{{scope}}[napkin id=L{n}]")
            if n in listing.highlight:
                out.append(f"\\fill[napkinaccent!18] (-0.4em, {y - DESCENT:.2f}em) rectangle "
                           f"({width + 0.8:.2f}em, {y + ASCENT:.2f}em);")
            if listing.numbers:
                out.append(f"\\node[anchor=base east, text=napkinhelper] at (-1.2em, {y:.2f}em) "
                           f"{{{n}}};")
            text = "".join(self._token(kind, value, theme, f"code: line {n}")
                           for kind, value in tokens)
            out.append(f"\\node[anchor=base west] at (0, {y:.2f}em) {{\\strut{{}}{text}}};")
            out.append("\\end{scope}")
        out += ["\\end{tikzpicture}}"]
        return "\n".join(out)

    @staticmethod
    def _token(kind: _TokenType, value: str, theme: Theme, where: str) -> str:
        text = _escape(value, where)
        color = _color(kind)
        if color == "helper":
            return f"\\textcolor{{napkinhelper}}{{\\itshape {text}}}"
        if isinstance(color, int):
            hex_color = theme.palette[color % len(theme.palette)][1:].upper()
            return f"\\textcolor[HTML]{{{hex_color}}}{{{text}}}"
        return text
