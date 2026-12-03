"""Boolean functions (napkin.boolean) and the digital components: table,
kmap, timing."""

import re
from itertools import product

import pytest

from napkin import boolean
from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.theme import Theme


def test_parse_flattens_chains_and_keeps_precedence():
    node = boolean.parse("not A and B and C or D xor E", "f")
    assert node == boolean.Op("or", (
        boolean.Op("and", (boolean.Not(boolean.Var("A")), boolean.Var("B"), boolean.Var("C"))),
        boolean.Op("xor", (boolean.Var("D"), boolean.Var("E")))))
    assert boolean.variables(node) == ["A", "B", "C", "D", "E"]
    assert boolean.to_tex(boolean.parse("not (A or B) and C", "f")) == \
        "\\overline{A + B} \\, C"
    assert boolean.to_tex(boolean.parse("(A or B) and (C xor D)", "f")) == \
        "(A + B) \\, (C \\oplus D)"


@pytest.mark.parametrize(("src", "message"), [
    ("A + B", "boolean functions use names, 0, 1, not, and, xor, or"),
    ("A and 2", "boolean functions use names"),
    ("pi and A", "`pi` is a constant"),
    ("A and", "f:"),
])
def test_parse_errors(src, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        boolean.parse(src, "f")


@pytest.mark.parametrize("src", ["not B and not D or A and C", "A xor B xor C", "A or not A",
                                 "A and not A", "not (A and B) or C and D"])
@pytest.mark.parametrize("pos", [False, True])
def test_minimal_forms_are_equivalent(src, pos):
    node = boolean.parse(src, "f")
    names = boolean.variables(node)
    ones = [k for k, r in enumerate(boolean.rows(names)) if boolean.evaluate(node, r)]
    terms = boolean.minimize(names, ones, [], pos)
    for k, values in enumerate(boolean.rows(names)):
        covered = any(t.covers(values, pos) for t in terms)
        assert (not covered if pos else covered) == (k in ones)


def test_minimize_uses_dont_cares():
    terms = boolean.minimize(["A", "B", "C"], [1, 3], [5, 7])
    assert [t.literals for t in terms] == [{"C": 1}]
    assert boolean.form_tex(terms, False) == "C"
    assert boolean.form_tex([], False) == "0" and boolean.form_tex([], True) == "1"


async def test_table_rows_and_columns(env):
    table = COMPONENTS["table"](env)
    spec = table.normalize({"outputs": {"Y": "B and not A", "Z": [0, 1, "x", 1]}, "inputs": ["A", "B"]})
    info = (await table.render(spec, Theme())).info
    assert info["m1"].summary == "A=0, B=1 → Y=1, Z=1"
    assert info["m2"].summary == "A=1, B=0 → Y=0, Z=x"
    assert info["Y"].summary == "= B and not A" and info["A"].summary == "input"
    # Inputs default to the expressions' names in natural order.
    inputs, _ = table._build({"outputs": {"Y": "x10 or x2 and x1"}})
    assert inputs == ["x1", "x2", "x10"]


@pytest.mark.parametrize(("kind", "spec", "message"), [
    ("table", {"outputs": {"Y": [0, 1]}}, "outputs.Y: give `inputs` when an output is a list"),
    ("table", {"inputs": ["A"], "outputs": {"Y": [0, 1, 1]}}, "expected 2 values"),
    ("table", {"inputs": ["A"], "outputs": {"Y": "A or B"}}, "`B` is not an input"),
    ("table", {"outputs": {"A": "A or B"}}, "`A` is both an input and an output"),
    ("table", {"outputs": {"Y": " or ".join(f"x{k}" for k in range(7))}}, "at most 6 inputs"),
    ("kmap", {"f": "A", "minterms": [1]}, "not both"),
    ("kmap", {}, "missing field `f` or `minterms`"),
    ("kmap", {"f": "A or B or C or D or E"}, "vars: a map has 2 to 4 inputs, got 5"),
    ("kmap", {"vars": ["A", "B"], "minterms": [4]}, "minterms: minterm 4 is outside 0…3"),
    ("kmap", {"vars": ["A", "B"], "minterms": [1], "dontcare": [1]}, "both a 1 and a don't care"),
    ("timing", {"signal": [{"name": "a", "wave": "01y"}]}, "unknown wave character `y` at 3"),
    ("timing", {"signal": [{"name": "D[7:0]", "wave": "x="}]}, "add `id: D70`"),
    ("timing", {"signal": [{"name": "a", "wave": "=", "data": ["A", "B"]}]},
     "2 data labels but only 1 data segments"),
    ("timing", {"signal": [{"name": "a", "wave": ".1"}]}, "`.` at the start continues nothing"),
    ("timing", {"signal": [{"name": "a", "wave": "01"}, {"name": "a", "wave": "10"}]},
     "two signals have the id `a`"),
    ("timing", {"signal": [{"name": "a", "wave": "01", "node": ".x"}], "edge": ["x->y"]},
     "edge[0]: no node `y`"),
])
async def test_errors_name_the_field(env, kind, spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS[kind](env).normalize(spec)


async def test_kmap_groups_wrap_and_name_their_cells(env):
    kmap = COMPONENTS["kmap"](env)
    spec = kmap.normalize({"f": "not B and not D", "vars": ["A", "B", "C", "D"]})
    info = (await kmap.render(spec, Theme())).info
    assert info["g1"].summary == "not B and not D: groups the ones in cells 0, 2, 8, 10"
    assert info["m10"].summary == "A=1, B=0, C=1, D=0 → Y=1"
    tex = kmap.tex(spec, Theme())
    assert tex.count("rounded corners") == 4  # the four corners, one group
    assert "Y = \\napkinbegin{g1}{\\overline{B} \\, \\overline{D}}\\napkinend" in tex
    pos = kmap.normalize({"minterms": [0, 1, 2], "vars": ["A", "B"], "form": "pos",
                          "name": "Q"})
    assert (await kmap.render(pos, Theme())).info["g1"].summary == \
        "(not A or not B): groups the zeros in cells 3"


def test_kmap_runs():
    from napkin.components.digital import _runs

    assert _runs({0, 1, 2, 3}, 4) == [(0, 3, False, False)]
    assert _runs({1, 2}, 4) == [(1, 2, False, False)]
    assert _runs({0, 3}, 4) == [(0, 0, True, False), (3, 3, False, True)]


async def test_timing_pieces_and_ids(env):
    timing = COMPONENTS["timing"](env)
    spec = timing.normalize({"signal": [
        {"name": "clk", "wave": "p.."},
        ["grp", {"name": "bus", "wave": "x=.3", "data": "A B", "node": ".a.b"}],
        {},
        {"node": "..c", "phase": 0.5},
    ], "edge": ["a-|>c t", "b~c"]})
    diagram = timing._model(spec)
    clk, bus = diagram.signals
    assert [(p.kind, p.start, p.end, p.edge) for p in clk.pieces] == [
        ("1", 0, 0.5, "sharp"), ("0", 0.5, 1, "sharp"), ("1", 1, 1.5, "sharp"),
        ("0", 1.5, 2, "sharp"), ("1", 2, 2.5, "sharp"), ("0", 2.5, 3, "sharp")]
    assert [(p.kind, p.label, p.start, p.end) for p in bus.pieces] == [
        ("x", "", 0, 1), ("data", "A", 1, 3), ("data", "B", 3, 4)]
    assert diagram.groups == [("grp", 1, 1, 0)] and diagram.rows == 4
    assert diagram.anchors == {"a": (1, 1), "b": (3, 1), "c": (1.5, 3)}
    info = (await timing.render(spec, Theme())).info
    assert info["bus.1"].summary == "bus = B, cycles 3–4"
    assert info["a-c"].summary == "edge a → c: t"
    assert set(info) == {"clk", "bus", "bus.0", "bus.1", "a-c", "b-c"}


@pytest.mark.parametrize("wave", ["01xz=2345", "pPnN", "hlHL", "0.1|.0"])
def test_timing_wave_characters_compile(env, wave):
    timing = COMPONENTS["timing"](env)
    spec = timing.normalize({"signal": [{"name": "s", "wave": wave}]})
    ids = re.findall(r"napkin id=([^,\]]+)", timing.tex(spec, Theme()))
    segments = sum(c in "=2345" for c in wave)
    assert ids == ["s"] + [f"s.{k}" for k in range(segments)]


def test_rows_order_matches_minterms():
    rows = boolean.rows(["A", "B", "C"])
    assert [tuple(r.values()) for r in rows] == list(product((0, 1), repeat=3))
