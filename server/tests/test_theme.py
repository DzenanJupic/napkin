import pytest

from napkin.blocks import SpecError
from napkin.theme import PRESETS, Theme


def test_presets_and_overrides():
    assert Theme.from_meta({}) == Theme()
    din = Theme.from_meta({"theme": "din"})
    assert din == PRESETS["din"] and din.decimal == "comma" and din.units == "in"
    boxed = Theme.from_meta({"theme": {"preset": "din", "axes": "box", "accent": "#123456"}})
    assert boxed.axes == "box" and boxed.accent == "#123456" and boxed.decimal == "comma"


@pytest.mark.parametrize("meta,message", [
    ({"theme": "fancy"}, "unknown preset `fancy`"),
    ({"theme": {"decimal": "dot"}}, "theme.decimal: must be one of point, comma"),
    ({"theme": {"colour": "red"}}, "unknown field `colour`"),
    ({"theme": {"palette": ["red"]}}, "theme.palette: expected a list of #rrggbb colours"),
    ({"theme": 5}, "expected a preset name"),
])
def test_errors(meta, message):
    with pytest.raises(SpecError, match=message):
        Theme.from_meta(meta)


async def test_din_reaches_the_figures(env):
    from napkin.components import COMPONENTS

    plot = COMPONENTS["plot"](env)
    spec = plot.normalize({"x": ["t", 0, "5ms"], "y": {"unit": "V", "label": "u"},
                           "f": {"u": "t/1ms"}})
    tex = plot.tex(spec, PRESETS["din"])
    assert "use comma" in tex and "axis lines=middle" in tex and r"t \text{ in }" in tex
    circuit = COMPONENTS["circuit"](env)
    spec = circuit.normalize({"netlist": "V1 1 0 1.5; down\nR1 1 2 2.2k; right\nW 2 0_2; down\n"
                                         "W 0 0_2; right"})
    tex = circuit.tex(spec, PRESETS["din"])
    assert r"\ctikzset{voltage=straight}" in tex and r"1{,}5\,\mathrm{V}" in tex
