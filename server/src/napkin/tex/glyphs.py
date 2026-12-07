"""Which character a glyph of a compiled figure is.

dvisvgm draws glyphs as paths (`--no-fonts`) with ids `g<font>-<code>`: the code
is the character's slot in its TeX font, but which font the number stands for,
and so which encoding the slot is in, isn't recorded. An atlas of the Computer
Modern fonts, compiled once, tells the encodings apart by the glyphs' shapes.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

# The fonts a figure's labels use (standalone's default fonts, at the sizes
# \tiny to \Large reach), by encoding.
FONTS = {
    "OT1": [f"cmr{s}" for s in (5, 6, 7, 8, 9, 10, 12, 17)] + ["cmbx10", "cmss10", "cmti10"],
    "OML": [f"cmmi{s}" for s in (5, 6, 7, 8, 9, 10, 12)],
    "OMS": [f"cmsy{s}" for s in (5, 6, 7, 8, 9, 10)],
    "OMX": ["cmex10"],
}

_GREEK_UPPER = "ΓΔΘΛΞΠΣΥΦΨΩ"
_LATIN = {**{48 + i: str(i) for i in range(10)}, **{65 + i: chr(65 + i) for i in range(26)},
          **{97 + i: chr(97 + i) for i in range(26)}}
# Slots to characters. Accents (and anything without a plain-text form) are left
# out: the text names a label, it doesn't reproduce it.
ENCODINGS: dict[str, dict[int, str]] = {
    "OT1": {**dict(enumerate(_GREEK_UPPER)), **_LATIN, 11: "ff", 12: "fi", 13: "fl",
            14: "ffi", 15: "ffl", 25: "ß", **{c: chr(c) for c in b"!#$%&()*+,-./:;=?@[]"},
            34: "”", 39: "’", 92: "“", 96: "‘", 123: "–", 124: "—"},
    "OML": {**dict(enumerate(_GREEK_UPPER)), **_LATIN,
            **{11 + i: c for i, c in enumerate("αβγδϵζηθικλμνξπρστυϕχψωεϑϖϱςφ")},
            58: ".", 59: ",", 60: "<", 61: "/", 62: ">", 63: "⋆", 64: "∂", 96: "ℓ"},
    "OMS": {**dict(enumerate("−·×∗÷⋄±∓⊕⊖⊗⊘⊙◯∘•≍≡⊆⊇≤≥⪯⪰∼≈⊂⊃≪≫≺≻←→↑↓↔↗↘≃⇐⇒⇑⇓⇔↖↙∝′∞∈∋△▽")),
            56: "∀", 57: "∃", 58: "¬", 59: "∅", 60: "ℜ", 61: "ℑ", 62: "⊤", 63: "⊥",
            **{65 + i: chr(65 + i) for i in range(26)}, 91: "∪", 92: "∩", 94: "∧", 95: "∨",
            102: "{", 103: "}", 104: "⟨", 105: "⟩", 106: "|", 107: "‖", 112: "√", 114: "∇",
            115: "∫"},
    "OMX": {},
}

_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_COMMANDS = re.compile(r"[A-Za-z]")
GLYPH_ID = re.compile(r"(?:^|-)(g\d+)-(\d+)$")


def signature(d: str) -> str:
    """A glyph outline's shape, independent of size and position: its commands
    and its points scaled to a unit box. Close sizes of one design may share a
    signature; they share an encoding too."""
    numbers = [float(n) for n in _NUMBER.findall(d)]
    xs, ys = numbers[0::2], numbers[1::2]
    if not xs or not ys:
        return ""
    x0, y0 = min(xs), min(ys)
    size = max(max(xs) - x0, max(ys) - y0) or 1.0
    points = ",".join(f"{(x - x0) / size:.1f} {(y - y0) / size:.1f}" for x, y in zip(xs, ys))
    return "".join(_COMMANDS.findall(d)) + "|" + points


def atlas_body() -> str:
    """A figure body with every slot of every font, grouped by encoding."""
    lines = ["\\vbox{%"]
    n = 0
    for encoding, fonts in FONTS.items():
        lines.append(f"\\napkinbegin{{{encoding}}}%")
        for font in fonts:
            name = f"\\napkinatlas{chr(97 + n // 26)}{chr(97 + n % 26)}"  # a control word: letters
            n += 1
            chars = "".join(f"\\char{code}" for code in range(128))
            lines.append(f"\\font{name}={font}\\hbox{{{name}{chars}}}%")
        lines.append("\\napkinend%")
    lines.append("}%")
    return "\n".join(lines)


class Atlas:
    """Glyph shapes to encodings, from the compiled atlas body."""

    def __init__(self, shapes: dict[str, str]):
        self.shapes = shapes

    @classmethod
    def from_svg(cls, svg: str) -> Atlas:
        """`svg` is the compiled `atlas_body()`: glyph outlines in `<defs>`, used
        inside one `data-napkin-id` group per encoding."""
        outlines = dict(re.findall(r"""<path id=['"]([^'"]+)['"] d=['"]([^'"]+)['"]""", svg))
        shapes: dict[str, str] = {}
        groups = re.split(r"""<g data-napkin-id=['"]""", svg)[1:]
        for group in groups:
            encoding = group.split("'", 1)[0].split('"', 1)[0]
            for ref in re.findall(r"""href=['"]#([^'"]+)['"]""", group):
                if ref in outlines:
                    shapes.setdefault(signature(outlines[ref]), encoding)
        return cls(shapes)

    def encodings(self, outlines: dict[str, str]) -> dict[str, str]:
        """The encoding of each font of a figure, by majority of its glyphs'
        shapes. `outlines`: glyph id -> path data."""
        votes: dict[str, Counter[str]] = {}
        for glyph, d in outlines.items():
            m = GLYPH_ID.search(glyph)
            if m is None:
                continue
            encoding = self.shapes.get(signature(d))
            if encoding:
                votes.setdefault(m.group(1), Counter())[encoding] += 1
        return {font: counts.most_common(1)[0][0] for font, counts in votes.items()}


def decode(glyphs: Iterable[str], encodings: dict[str, str]) -> str:
    """The text of a run of glyph ids. A font the atlas doesn't know reads as
    Latin letters and digits only."""
    out = []
    for glyph in glyphs:
        m = GLYPH_ID.search(glyph)
        if m is None:
            continue
        code = int(m.group(2))
        encoding = encodings.get(m.group(1))
        out.append(ENCODINGS[encoding].get(code, "") if encoding else _LATIN.get(code, ""))
    return "".join(out)
