"""code: lexing, highlighted lines, escaping and errors."""

from __future__ import annotations

import re

import pytest

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.code import Listing, _escape
from napkin.theme import Theme

C = {"lang": "c", "code": "int x = 1; // one\n\tchar *s = \"a\";\n"}


def test_lines_keep_tokens_and_drop_the_trailing_newline():
    listing = Listing(C)
    assert listing.text == ["int x = 1; // one", "    char *s = \"a\";"]
    assert len(listing.lines) == 2
    assert "".join(v for _, v in listing.lines[1]) == listing.text[1]


def test_highlight_ranges_use_displayed_numbers():
    spec = {"code": "\n".join("abcdef"), "first": 10}
    assert Listing({**spec, "highlight": [10, "12-13"]}).highlight == {10, 12, 13}
    assert Listing({**spec, "highlight": "11, 14-15"}).highlight == {11, 14, 15}


def test_escape_keeps_typewriter_glyphs():
    assert _escape("a{b}\\", "code") == "a{\\char123}b{\\char125}{\\char92}"
    assert _escape("'x' `y`  z", "code") == "{\\char13}x{\\char13}\\ {\\char18}y{\\char18}\\ \\ z"
    assert _escape("Zähler", "code") == "Zähler"


def test_tex_colours_tokens_from_the_theme():
    tex = COMPONENTS["code"](None).tex({**C, "highlight": [2]}, Theme())
    assert "\\textcolor[HTML]{0072B2}{int}" in tex  # a keyword: the palette's first colour
    assert "\\textcolor{napkinhelper}{\\itshape //\\ one}" in tex
    assert tex.count("napkinaccent!18") == 1 and "napkin id=L2" in tex
    assert "anchor=base east" in tex
    assert "anchor=base east" not in COMPONENTS["code"](None).tex({**C, "numbers": False},
                                                                  Theme())


async def test_info_names_each_line():
    code = COMPONENTS["code"](None)

    async def svg(spec, theme):
        return "<svg/>"

    code.static_svg = svg  # type: ignore[method-assign]
    info = (await code.render({**C, "highlight": [1]}, Theme())).info
    assert info["L1"].summary == "line 1, highlighted: int x = 1; // one"
    assert info["L2"].summary == "line 2: char *s = \"a\";"


@pytest.mark.parametrize("spec,message", [
    ({"code": "x", "lang": "klingon"}, "lang: unknown language `klingon`"),
    ({"code": "a\nb", "highlight": [3]}, "highlight: line 3 is not in the listing (lines 1–2)"),
    ({"code": "a\nb", "highlight": ["1..2"]}, "highlight: expected line numbers like 3"),
    ({"code": "a\nwait 5 µs"}, "code: line 2: `µ` can't be typeset in a listing"),
])
def test_errors(spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["code"](None).normalize(spec)
