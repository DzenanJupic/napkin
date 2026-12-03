"""numberline: interval notation, ranges, ticks, labels and errors."""

from __future__ import annotations

import math
import re

import pytest

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.numberline import Line, parse_set
from napkin.theme import Theme


def notation(text: str) -> list[tuple[float, bool, float, bool]]:
    return [(p.lo.value, p.lo.closed, p.hi.value, p.hi.closed) for p in parse_set(text, "s")]


def test_interval_notation():
    assert notation("(-1, 3]") == [(-1, False, 3, True)]
    assert notation("]0, 1[") == [(0, False, 1, False)]  # German open interval
    assert notation("[0, inf)") == [(0, True, math.inf, False)]
    assert notation("(-inf, -1) ∪ [2, sqrt(4)]") == [(-math.inf, False, -1, False),
                                                       (2, True, 2, True)]
    assert notation("(-oo, 0) u (0, ∞)") == [(-math.inf, False, 0, False),
                                             (0, False, math.inf, False)]
    assert notation("{1, 2}") == [(1, True, 1, True), (2, True, 2, True)]


def test_bounds_keep_their_exact_form():
    piece = parse_set("[-sqrt(2), pi/2)", "s")[0]
    assert piece.lo.tex == "-\\sqrt{2}" and piece.hi.tex == "\\frac{\\pi}{2}"
    assert piece.text() == "[-\\sqrt{2}, \\frac{\\pi}{2})"


def test_a_yaml_list_of_two_numbers_is_a_closed_interval():
    line = Line({"sets": {"A": [0, 1]}}, Theme())
    assert line.sets[0].text() == "[0, 1]"
    union = Line({"sets": {"A": ["(-inf, 0)", "(1, 2)"]}}, Theme())
    assert len(union.sets[0].pieces) == 2


def test_range_fits_the_content_and_ticks_step_nicely():
    line = Line({"sets": {"A": "(-1, 3)"}}, Theme())
    assert (line.lo, line.hi) == (-2, 4)
    assert [v for v, _ in line.ticks] == [-2, -1, 0, 1, 2, 3, 4]
    line = Line({"sets": {"A": "[0, 2*pi]"}, "ticks": ["0", "pi", "2*pi"]}, Theme())
    assert [t for _, t in line.ticks] == ["0", "\\pi", "2 \\pi"]
    line = Line({"sets": {"A": "[0, 2*pi]"}, "ticks": "pi/2"}, Theme())
    assert [t for _, t in line.ticks][1:5] == ["0", "\\frac{\\pi}{2}", "\\pi", "\\frac{3 \\pi}{2}"]


def test_labels_off_the_ticks_and_crowded_ones():
    tex = COMPONENTS["numberline"](None).tex(
        {"sets": {"A": "(-1, 3)", "B": "(-inf, -sqrt(2)]"}}, Theme())
    assert "{$-\\sqrt{2}$}" in tex  # an exact label where no tick says it
    assert "(-1.414" not in tex
    assert "dotted" in tex  # several sets: guides, and the label next to -1 drops a line
    single = COMPONENTS["numberline"](None).tex({"sets": {"D": {"set": "(1, inf)",
                                                                "label": "D"}}}, Theme())
    assert "anchor=south west" in single and "{$D$}" in single and "dotted" not in single


async def test_info():
    numberline = COMPONENTS["numberline"](None)

    async def svg(spec, theme):
        return "<svg/>"

    numberline.static_svg = svg  # type: ignore[method-assign]
    info = (await numberline.render({"sets": {"A": "]1, inf["}, "points": {
        "p": {"at": 2, "open": True}}}, Theme())).info
    assert info["A"].summary == "set A = (1, \\infty)"
    assert info["p"].summary == "point p = 2, open"


@pytest.mark.parametrize("spec,message", [
    ({"sets": {"A": "1, 2"}}, "sets.A: expected interval notation like (-1, 3]"),
    ({"sets": {"A": "(1, 2"}}, "sets.A: expected interval notation"),
    ({"sets": {"A": "(3, 1)"}}, "sets.A: `(3, 1)` is empty"),
    ({"sets": {"A": "(1, 1]"}}, "sets.A: `(1, 1]` is empty"),
    ({"sets": {"A": "[-inf, 0]"}}, "sets.A: `-inf` is not a number, so it can't be included"),
    ({"sets": {"A": "(0, q)"}}, "sets.A: `q`: column 1: unknown name `q`"),
    ({"points": {"p": "inf"}}, "points.p: a point needs a finite value"),
    ({}, "nothing to draw"),
    ({"sets": {"A": "(0, 5)"}, "range": [0, 3]}, "range: 5 is outside the range"),
    ({"sets": {"A": "(0, 1)"}, "points": {"A": 0}}, "points.A: `A` is both a set and a point"),
    ({"sets": {"A": "(0, 1)"}, "ticks": 0}, "ticks: a tick spacing is positive"),
])
def test_errors(spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["numberline"](None).normalize(spec)
