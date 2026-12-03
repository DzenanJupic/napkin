"""graph: nodes from netlists, normal trees, fundamental loops and cut sets, layout."""

import math

import pytest

from napkin.blocks import SpecError
from napkin.components.graph import GROUP_CHORD, NetworkGraph, _cost
from napkin.theme import Theme

LADDER = """V1 1 0_1 ; down
R1 1 2 ; right
C1 2 0 ; down
W 0_1 0 ; right
R2 2 3 ; right
L1 3 0_2 ; down
W 0 0_2 ; right"""

BRIDGE = {"V1": [0, 1], "R1": [1, 2], "R2": [1, 3], "R3": [2, 0], "R4": [3, 0],
          "R5": [2, 3]}


def graph(spec: dict, theme: Theme | None = None) -> NetworkGraph:
    return NetworkGraph(spec, theme or Theme())


def test_netlist_merges_wires_and_aliases_and_keeps_the_schematic():
    g = graph({"netlist": LADDER})
    assert sorted(g.nodes) == ["0", "1", "2", "3"]
    assert [(b.name, b.tail, b.head) for b in g.branches] == [
        ("V1", "1", "0"), ("R1", "1", "2"), ("C1", "2", "0"), ("R2", "2", "3"),
        ("L1", "3", "0")]
    # node 0 is drawn at the centre of 0_1, 0 and 0_2: under node 2
    assert g.pos["0"][0] == pytest.approx(g.pos["2"][0])
    assert g.pos["0"][1] < g.pos["2"][1] == pytest.approx(g.pos["1"][1])


def test_an_alias_alone_is_named_after_its_node():
    g = graph({"netlist": "V1 1 0_1 ; down\nR1 1 2 ; right\nR2 2 0_2 ; down\n"
                          "W 0_1 0_2 ; right"})
    assert sorted(g.nodes) == ["0", "1", "2"]


def test_normal_tree_prefers_sources_and_capacitors():
    g = graph({"netlist": LADDER})
    assert g.tree == ["V1", "C1", "R2"]
    assert [b.name for b in g.links] == ["R1", "L1"]
    g = graph({"branches": {"I1": [0, 1], "R1": [1, 0], "L1": [1, 2], "C1": [2, 0]}})
    assert g.tree == ["R1", "C1"]  # the current source and the inductor are links


def test_click_texts_are_kcl_and_kvl():
    info = graph({"netlist": LADDER}).info()
    assert info["2"].summary == "node 2: i_C1 + i_R2 - i_R1 = 0 (KCL, leaving currents +)"
    assert info["0"].summary.startswith("node 0: i_V1 + i_C1 + i_L1 = 0")  # all entering
    assert info["1"].lines == ["4 nodes, 5 branches: 3 tree branches (independent node "
                               "equations), 2 links (independent loops)"]
    assert info["R1"].summary == ("link R1: fundamental loop R1, C1, V1: "
                                  "u_R1 + u_C1 - u_V1 = 0")
    assert info["C1"].summary == ("tree branch C1: fundamental cut set C1, R1, L1: "
                                  "i_C1 + i_L1 - i_R1 = 0")
    ieee = graph({"netlist": LADDER}, Theme(symbols="ieee")).info()
    assert ieee["L1"].summary.endswith("v_L1 + v_R2 - v_C1 = 0")


@pytest.mark.parametrize("spec", [{"netlist": LADDER}, {"branches": BRIDGE},
                                  {"branches": BRIDGE, "tree": ["R3", "R4", "R1"]}])
def test_loops_and_cut_sets_are_orthogonal(spec):
    """Every fundamental loop meets every fundamental cut set in an even number
    of branches with opposite signs: B·Qᵀ = 0, i.e. KVL and KCL agree."""
    g = graph(spec)
    loops = [dict((b.name, s) for b, s in g.fundamental_loop(link.name)) for link in g.links]
    cuts = [dict((b.name, s) for b, s in g.fundamental_cutset(t)) for t in g.tree]
    assert len(loops) == len(g.branches) - len(g.nodes) + 1
    for loop in loops:
        for cut in cuts:
            assert sum(loop[b] * cut[b] for b in loop.keys() & cut.keys()) == 0
        # a loop walks each node in once and out once
        for node in g.nodes:
            flow = sum(s * (1 if g.by_name[b].tail == node else -1 if g.by_name[b].head == node
                            else 0) for b, s in loop.items())
            assert flow == 0


def test_highlights_draw_the_loop_and_the_cut_set():
    tex = graph({"branches": BRIDGE, "cutset": "R1"}).tex()
    lit = {line.split("napkin id=")[1].split("]")[0]
           for line, nxt in zip(tex.splitlines(), tex.splitlines()[1:])
           if "napkin id=" in line and "lit" in nxt}
    assert lit == {"R1", "R3", "R5"}
    tex = graph({"netlist": LADDER, "loop": "L1"}).tex()
    assert tex.count("lit]") + tex.count("lit,") == 3


@pytest.mark.parametrize("edges", [
    [(0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3)],  # K4
    [(a, b) for a, b in [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
                         (0, 4), (1, 5), (2, 6), (3, 7)]],  # cube
    [(0, k) for k in range(1, 6)] + [(k, k % 5 + 1) for k in range(1, 6)],  # wheel
    [(0, 1), (1, 2), (2, 3), (3, 0), (1, 3)],  # a square with a diagonal
])
def test_planar_graphs_are_drawn_without_crossings(edges):
    g = graph({"branches": {f"R{k}": [a, b] for k, (a, b) in enumerate(edges, 1)}})
    assert _cost(g.pos, [(b.tail, b.head) for b in g.branches])[0] == 0


def test_parallel_branches_arc_apart():
    g = graph({"branches": {"V1": [1, 0], "R1": [0, 1], "C1": [1, 2], "R2": [2, 0]}})
    assert g.bends["V1"] == 0 and abs(g.bends["R1"]) >= 15
    tex = g.tex()
    assert "to[bend" in tex.split("napkin id=R1]")[1].split("\\end{scope}")[0]
    g = graph({"branches": {"V1": [1, 0], "R1": [1, 0], "C1": [1, 0], "R2": [1, 2],
                            "R3": [2, 0]}})
    assert sorted(g.bends[n] for n in ("V1", "R1", "C1")) == [-40, 0, 40]
    assert math.dist(g.pos["1"], g.pos["0"]) >= 2 * GROUP_CHORD - 1e-9


@pytest.mark.parametrize(("spec", "field", "words"), [
    ({"netlist": LADDER, "branches": BRIDGE}, "branches", "not both"),
    ({}, None, "`netlist` or `branches`"),
    ({"branches": {"R1": [1, 1]}}, "branches.R1", "two different nodes"),
    ({"branches": {"R1": [1, 2], "R2": [3, 4]}}, None, "falls apart into 2 pieces"),
    ({"branches": {"R1": [1, 2], "2": [2, 1]}}, "branches", "names a node and a branch"),
    ({"branches": BRIDGE, "tree": ["R1", "R2"]}, "tree", "has 3 branches, not 2"),
    ({"branches": BRIDGE, "tree": ["R1", "R3", "V1"]}, "tree", "V1 closes a loop"),
    ({"branches": BRIDGE, "tree": ["R9"]}, "tree", "`R9` is not a branch"),
    ({"branches": BRIDGE, "loop": "R1"}, "loop", "`R1` is not a link (those are R3, R4, R5)"),
    ({"branches": BRIDGE, "cutset": "R5"}, "cutset", "is not a tree branch"),
    ({"netlist": "V1 1 0 ; down\nR1 1 2 ; right\nW 1 3 ; up\nW 3 4 ; right\nW 4 2 ; down\n"
                 "R2 2 0_1 ; down\nW 0 0_1 ; right"}, "netlist line 2", "R1 is shorted"),
    ({"netlist": "Q1 c b e npn ; up\nR1 c 0 ; down"}, "netlist line 1", "equivalent circuit"),
])
def test_errors_name_the_field(spec, field, words):
    with pytest.raises(SpecError) as e:
        graph(spec)
    assert words in str(e.value)
    assert e.value.path == field
