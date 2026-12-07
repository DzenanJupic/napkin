"""band: dopings, temperature and bias to band edges, checked against the textbook formulas."""

import math

import numpy as np
import pytest

from napkin import layout
from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.band import BULK_WIDTH, EPS0, Diagram, Q, materials
from napkin.components.plot import build_model
from napkin.theme import Theme

PN = {"p": "1e16", "n": "1e17", "bias": [0.3, -1, 0.6], "panels": ["charge", "field"]}


def diagram(spec: dict, theme: Theme | None = None) -> Diagram:
    return Diagram(spec, theme or Theme())


def sample(d: Diagram, curve: str, x: float) -> float:
    model = build_model(d.plot())
    c = next(c for c in model.curves if c.id == curve)
    return float(model.sample(np.array([x]), c)[0])


def test_material_data_at_300_k_is_the_tabulated_one():
    for name, m in materials().items():
        env = diagram({"material": name, "n": 1e14}).env
        assert env["Eg"] == pytest.approx(m["eg"]), name
        assert env["ni"] == pytest.approx(m["ni"]), name
        assert m["source"].startswith("http"), name


def test_neutral_crystal_fermi_level_and_mass_action():
    d = diagram({"n": 1e15})
    env = d.env
    fi = env["UT"] * math.asinh(1e15 / (2 * env["ni"]))
    assert env["Fi"] == pytest.approx(fi)
    # W_F = 0; n = n_i·exp((W_F − W_i)/kT) = N_D (full ionization), p = n_i²/n
    n = env["ni"] * math.exp(-sample(d, "Ei", 0.5) / env["UT"])
    assert n - env["ni"] ** 2 / n == pytest.approx(1e15)
    assert sample(d, "Ec", 0.5) - sample(d, "Ev", 0.5) == pytest.approx(env["Eg"])
    assert "n = 1e15 cm⁻³" in d.info()["Ec"].summary
    assert "p = 1e5 cm⁻³" in d.info()["Ev"].summary
    # hotter, the crystal turns intrinsic: W_F moves towards W_i
    hot = diagram({"n": 1e15, "T": 600}).env
    assert 0 < hot["Fi"] < env["Fi"] / 3
    assert diagram({"p": 1e15}).env["Fi"] == pytest.approx(-fi)


def test_pn_junction_built_in_voltage_and_depletion_widths():
    d = diagram(PN)
    env = d.env
    assert env["U"] == pytest.approx(0.3)
    vbi = env["UT"] * math.log(1e16 * 1e17 / env["ni"] ** 2)  # the textbook form
    assert env["Vbi"] == pytest.approx(vbi, rel=1e-6)
    eps = materials()["Si"]["eps_r"] * EPS0
    w = math.sqrt(2 * eps * (vbi - 0.3) / Q * (1 / 1e16 + 1 / 1e17)) * 1e4
    assert env["w"] == pytest.approx(w, rel=1e-4)
    assert env["wp"] * 1e16 == pytest.approx(env["wn"] * 1e17)  # charge neutrality
    assert env["wp"] + env["wn"] == pytest.approx(env["w"])
    # the bands drop by q(V_bi − U) from p to n; the quasi-Fermi levels split by qU
    lo, hi = d._x_range()
    assert sample(d, "Ec", lo) - sample(d, "Ec", hi) == pytest.approx(vbi - 0.3, abs=1e-6)
    assert sample(d, "EFn", 0) - sample(d, "EFp", 0) == pytest.approx(0.3)
    # and merge at both ends of the drawn range
    for x in (lo, hi):
        assert sample(d, "EFn", x) == pytest.approx(sample(d, "EFp", x), abs=0.06)
    # the field peaks at the junction with 2(V_bi − U)/w
    peak = -sample(d, "field", 0)
    assert peak == pytest.approx(20 * (vbi - 0.3) / w, rel=1e-4)


def test_strong_reverse_bias_keeps_the_quasi_fermi_levels_finite():
    d = diagram({"material": "GaAs", "p": 1e17, "n": 1e16, "bias": -2})
    model = build_model(d.plot())
    xs = np.linspace(*d._x_range(), 2001)
    for c in model.curves:
        if c.id in ("EFn", "EFp"):
            y = model.sample(xs, c)
            assert np.isfinite(y).all() and y.min() == pytest.approx(-2, abs=1e-3), c.id


def test_equilibrium_has_one_flat_fermi_level():
    d = diagram({"p": 1e16, "n": 1e17})
    f = d.plot()["panels"][-1]["f"]
    assert "EF" in f and "EFn" not in f
    assert {"Ec", "Ev", "Ei", "EF", "xp", "xn"} <= d.info().keys()


def test_click_texts():
    info = diagram(PN).info()
    assert info["Ec"].summary.startswith("conduction band edge: drops by q(V_bi − U) = 0.474 eV")
    assert "n·p = n_i² e^(U/U_T) = 1.1e25 cm⁻⁶" in info["EFn"].summary
    assert info["xp"].summary.endswith("N_A·x_p = N_D·x_n")
    ieee = diagram(PN, Theme(symbols="ieee")).info()
    assert "E_C − E_F" in ieee["Ec"].summary


@pytest.mark.parametrize("spec", [PN, {"n": 1e15}], ids=["junction", "bulk"])
async def test_labels_sit_at_the_ends_clear_of_everything(env, spec):
    d = diagram(spec)
    lo, hi = d._x_range() if d.junction else (0, BULK_WIDTH)
    for curve in d.plot()["panels"][-1]["f"].values():
        assert min(abs(curve["at"] - lo), abs(curve["at"] - hi)) < 0.05 * (hi - lo)
    band = COMPONENTS["band"](env)
    svg = await band.static_svg(band.normalize(spec), Theme())
    assert layout.check(svg, await env.tex.atlas()) == []


def test_the_bias_slider_maps_to_bias(env):
    band = COMPONENTS["band"](env)
    spec = band.normalize({"p": 1e16, "n": 1e17, "bias": [0.3, -1, 0.5], "T": [300, 250, 350]})
    assert spec["bias"] == {"value": 0.3, "min": -1, "max": 0.5}
    moved = band.set_param(spec, "U", -0.5)
    assert moved["bias"]["value"] == "-500mV"
    assert diagram(moved).env["U"] == pytest.approx(-0.5)
    assert band.set_param(spec, "T", 340)["T"]["value"] == "340K"


async def test_render_keeps_the_sliders_and_the_physics_texts(env):
    band = COMPONENTS["band"](env)
    rendered = await band.render(band.normalize(PN), Theme())
    assert {p["name"] for p in rendered.data["params"]} >= {"U", "T"}
    assert "U" in rendered.info
    assert rendered.info["field"].summary.startswith("field, peak |E|")
    panels = rendered.data["panels"]
    assert [p["y"].get("size", 1) for p in panels] == [1, 1, 1.8]


@pytest.mark.parametrize(("spec", "field", "words"), [
    ({}, None, "give a doping"),
    ({"n": "1e20"}, "n", "degenerate"),
    ({"p": -1}, "p", "between 0 and N_V"),
    ({"n": 1e15, "bias": 0.3}, "bias", "needs a pn junction"),
    ({"p": 1e16, "n": 1e17, "bias": 0.8}, "bias", "reaches the built-in voltage"),
    ({"p": 1e16, "n": 1e17, "bias": [0, -1, 0.7]}, "bias", "keep it below"),
    ({"p": 1e16, "n": 1e17, "panels": ["charges"]}, "panels[0]", "unknown panel `charges`"),
    ({"n": 1e15, "material": "InP"}, "material", "unknown material `InP` (known: Si, Ge, GaAs)"),
    ({"p": 1e16, "n": 1e17, "bias": [0, 1]}, "bias", "[value, min, max]"),
])
def test_errors_name_the_field(spec, field, words):
    with pytest.raises(SpecError) as e:
        diagram(spec)
    assert words in str(e.value)
    assert e.value.path == field
