from fractions import Fraction

import pytest

from napkin.blocks import SpecError
from napkin.components.markov import GAP, Chain, Markov
from napkin.theme import Theme


def test_table_states_rows_and_stationary_distribution():
    chain = Chain.from_spec({"P": {"S": {"S": 0.7, "R": 0.3}, "R": {"S": 0.4, "R": 0.6}}})
    assert chain.states == ["S", "R"]
    assert chain.stationary() == {"S": Fraction(4, 7), "R": Fraction(3, 7)}


def test_a_matrix_is_read_by_the_sums_that_are_one():
    cols = Chain.from_spec({"states": [0, 1], "matrix": [["2/3", "1/2"], ["1/3", "1/2"]]})
    assert cols.rows["0"]["1"].value == Fraction(1, 3)  # column 0 holds the way out of 0
    rows = Chain.from_spec({"states": [0, 1], "matrix": [["2/3", "1/3"], ["1/2", "1/2"]]})
    assert rows.rows["0"]["1"].value == Fraction(1, 3)


def test_a_gap_turns_the_edges_across_it_into_stubs():
    spec = {"states": [0, 1, "L"], "gap": [1, "L"], "P": {
        0: {0: "1/2", 1: "1/2"}, 1: {0: "1/2", "L": "1/2"}, "L": {1: "1/2", "L": "1/2"}}}
    chain = Chain.from_spec(spec)
    assert chain.states == ["0", "1", GAP, "L"]
    assert {("1", GAP), (GAP, "L"), ("L", GAP), (GAP, "1")} <= set(chain.edges)
    tex = Markov.tex(Markov.__new__(Markov), spec, Theme())
    assert tex.count("napkin id=1-L]") == 1 and "\\cdots" in tex


@pytest.mark.parametrize("spec,message", [
    ({"P": {0: {0: "1/2", 1: "1/3"}, 1: {1: 1}}}, "out of `0` sum to 5/6, not 1"),
    ({"P": {0: {1: "3/2"}}}, "at most 1"),
    ({"states": [0, 1], "matrix": [[0.5, 0.5], [0.5, 0.4]]}, "rows nor the columns"),
    ({"states": [0, 1], "matrix": [["p", "1-p"], ["1-p", "p"]]}, "needs `stochastic"),
    ({"states": [0, 1, 2], "gap": [0, 2], "P": {0: {0: 1}, 1: {1: 1}, 2: {2: 1}}},
     "between neighbours"),
    ({"states": [0, 1, 2], "gap": [1, 2], "P": {0: {2: 1}, 1: {1: 1}, 2: {2: 1}}},
     "crosses the gap"),
])
def test_errors(spec, message):
    with pytest.raises(SpecError, match=message):
        Chain.from_spec(spec)


def test_symbolic_probabilities_are_tex_and_unchecked():
    chain = Chain.from_spec({"P": {0: {0: "1-p", 1: "p"}, 1: {0: "q", 1: "1-q"}}})
    assert chain.edges[("0", "1")].labels == ["p"] and chain.stationary() is None
