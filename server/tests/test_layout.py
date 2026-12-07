"""The layout check: labels that overlap or are crossed by a line, read from the
compiled SVG and named for the agent."""

import pytest

from napkin import layout


async def figure(env, body: str) -> str:
    return await env.tex.svg(f"\\begin{{tikzpicture}}\n{body}\n\\end{{tikzpicture}}")


async def clashes(env, body: str) -> list[str]:
    return [c.text() for c in layout.check(await figure(env, body), await env.tex.atlas())]


async def test_a_line_through_a_label(env):
    found = await clashes(env, r"""
        \begin{scope}[napkin id=w]\draw (0,0) -- (3,0);\end{scope}
        \begin{scope}[napkin id=R1]\node at (1.5,0) {$R_1$};\end{scope}""")
    assert found == ['label "R1" is crossed by w']


async def test_overlapping_labels_and_their_text(env):
    found = await clashes(env, r"""
        \node at (0,0) {$-1$};
        \begin{scope}[napkin id=tau]\node at (0.15,0.05) {$\tau = 2\,\mathrm{ms}$};\end{scope}""")
    assert found == ['label "−1" and label "τ=2ms" (tau) overlap']


async def test_a_label_beside_a_line_passes(env):
    assert await clashes(env, r"\draw (0,0) -- (3,0); \node[above] at (1.5,0) {$R_1$};") == []


async def test_a_label_on_its_own_background_hides_the_line(env):
    body = r"\draw (0,0) -- (3,0); \node[fill=white] at (1.5,0) {$R_1$};"
    assert await clashes(env, body) == []


async def test_a_line_drawn_over_the_background_still_crosses(env):
    body = r"\node[fill=white] at (1.5,0) {$R_1$}; \draw (0,0) -- (3,0);"
    assert await clashes(env, body) == ['label "R1" is crossed by a line']


async def test_pale_grids_dont_count_but_colours_do(env):
    assert await clashes(env, r"\draw[black!15] (0,0) -- (3,0); \node at (1.5,0) {$x$};") == []
    assert await clashes(env, r"\draw[yellow!80!black] (0,0) -- (3,0); \node at (1.5,0) {$x$};")


async def test_a_clipped_line_is_only_where_it_shows(env):
    body = r"""\begin{scope}\clip (0,-1) rectangle (1,1); \draw (0,0) -- (3,0);\end{scope}
               \node at (2,0) {$x$};"""
    assert await clashes(env, body) == []


async def test_its_own_line(env):
    found = await clashes(env, r"""
        \begin{scope}[napkin id=Q0]\draw (0,0) -- (0,2); \node at (0,1) {$Q_0$};\end{scope}""")
    assert found == ['label "Q0" is crossed by its own line']


def test_report_counts_what_it_leaves_out():
    label = layout.Label("a", 1, text="x")
    line = layout.Line(None, [(0, 0), (1, 1)], 0.4, 2, None)
    assert layout.report([layout.Clash(label, line)] * 6) == \
        "; ".join(['label "x" (a) is crossed by a line'] * 4) + "; and 2 more"


@pytest.mark.parametrize("d, polys", [
    ("M0 0L1 0V1H0Z", [[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]]),
    ("m1 1l1 0 0 1", [[(1, 1), (2, 1), (2, 2)]]),
])
def test_paths(d, polys):
    assert layout._path(d) == polys


async def test_show_warns_the_agent(session):
    result = (await session.show(r"""kind: tikz
id: fig
tikz: |
  \begin{scope}[napkin id=w]\draw (0,0) -- (3,0);\end{scope}
  \begin{scope}[napkin id=R1]\node at (1.5,0) {$R_1$};\end{scope}""")).text
    assert 'warning fig: label "R1" is crossed by w' in result.splitlines()
    assert session.block("fig") is not None  # shown all the same
