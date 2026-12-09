"""venn: set expressions, statements, the layout honouring them, and errors."""

from __future__ import annotations

import math

import pytest

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.venn import Diagram, SetExpr
from napkin.theme import Theme

ABC = ["A", "B", "C"]


def regions(text: str, names: list[str] = ABC) -> set[int]:
    return set(SetExpr(text, names, "x").regions)


def test_set_expressions_in_the_texts_notation():
    assert regions("A") == {1, 3, 5, 7}
    assert regions("A ∩ B") == {3, 7}
    assert regions(r"A \cap B") == regions("A & B")
    assert regions("(A ∪ B) ∩ C") == {5, 6, 7}
    assert regions("A^c") == {0, 2, 4, 6} == regions("~A") == regions("A^{\\mathsf{c}}")
    assert regions("A \\ B") == {1, 5} == regions(r"A \setminus B")
    assert regions("∅") == set() and regions("Ω") == set(range(8))
    assert regions("(A ∪ C)^c") == {0, 2}


def test_disjoint_sets_keep_apart_and_subsets_stay_inside():
    d = Diagram({"sets": ABC, "given": ["(A ∪ B) ∩ C = ∅"]})
    a, b, c = d.circles
    assert math.dist((a.x, a.y), (c.x, c.y)) > a.r + c.r
    assert math.dist((b.x, b.y), (c.x, c.y)) > b.r + c.r
    assert math.dist((a.x, a.y), (b.x, b.y)) < a.r + b.r  # A and B still cross
    d = Diagram({"sets": ["A", "B"], "given": ["B ⊆ A"]})
    a, b = d.circles
    assert math.dist((a.x, a.y), (b.x, b.y)) + b.r < a.r


def test_three_crossing_circles_without_a_common_point():
    d = Diagram({"sets": ABC, "given": ["A ∩ B ∩ C = ∅"]})
    assert d.exists == {1, 2, 3, 4, 5, 6}


def test_layout_reads_left_to_right():
    a, b = Diagram({"sets": ["A", "C"], "given": ["A ∩ C = ∅"]}).circles
    assert a.x < b.x and abs(a.y - b.y) < 1e-6


def test_errors_name_the_statement():
    with pytest.raises(SpecError, match="not one of the sets"):
        Diagram({"sets": ["A", "B"], "given": ["A ∩ D = ∅"]})
    with pytest.raises(SpecError, match="outside every set"):
        Diagram({"sets": ["A", "B"], "given": ["A ∪ B = Ω"]})
    with pytest.raises(SpecError, match="equal"):
        Diagram({"sets": ["A", "B"], "given": ["A = B"]})
    with pytest.raises(SpecError, match="empty"):
        Diagram({"sets": ["A", "B"], "given": ["A ⊆ B", "A ∩ B = ∅"]})
    with pytest.raises(SpecError, match="contradicts"):
        Diagram({"sets": ["A", "B"], "given": ["A ∩ B = ∅", "A ∩ B ≠ ∅"]})
    with pytest.raises(SpecError, match="expected a statement"):
        Diagram({"sets": ["A", "B"], "given": ["A ∩ B"]})


def test_shading_and_region_labels():
    tex = COMPONENTS["venn"](None).tex(
        {"sets": ABC, "given": ["C ⊆ A"], "shade": "(A ∩ B) ∪ C",
         "regions": {"A^c ∩ B^c": "\\frac{1}{4}"}, "universe": "S"}, Theme())
    assert tex.count("pattern=north east lines") == 3  # A∩B∩Cᶜ, A∩B∩C, A∩Bᶜ∩C
    assert "{$\\frac{1}{4}$}" in tex and "{$S$}" in tex
    assert "napkin id=shade" in tex and "napkin id=A" in tex
