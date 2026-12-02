"""Transfer functions (napkin.tf) and the components drawn from them:
bode, nyquist, pz."""

import re

import numpy as np
import pytest

from napkin import expr, tf
from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.theme import Theme

CASES = [
    ("1/(1 + s*T)", {"T": 1e-3}),
    ("w0^2/(s^2 + 2*D*w0*s + w0^2)", {"w0": 1e3, "D": 0.1}),
    ("K/((1 + s)*(1 + s/2)*(1 + s/5))", {"K": 4}),
    ("(s + 1)^2/(s*(s + 10)^3)", {}),
    ("-2*exp(-s*T)/(1 + s)", {"T": 0.5}),
    ("(1 - s)/(1 + s)", {}),
    ("1/(s^3 + 2*s^2 + 3*s + 1)", {}),
]


@pytest.mark.parametrize(("src", "env"), CASES)
def test_response_matches_the_numeric_frequency_response(src, env):
    t = tf.parse(src, list(env))
    mag, phase = (expr.parse(e) for e in t.response())
    w = np.geomspace(1e-2, 1e4, 400)
    h = t.numeric(env)(1j * w)
    got_mag = np.array([mag.value({**env, "w": x}) for x in w])
    got_phase = np.array([phase.value({**env, "w": x}) for x in w])
    np.testing.assert_allclose(got_mag, 20 * np.log10(np.abs(h)), atol=1e-6)
    wrapped = (got_phase - np.degrees(np.angle(h)) + 180) % 360 - 180
    np.testing.assert_allclose(wrapped, 0, atol=1e-6)
    if "exp" not in src:  # continuous: no 360° jumps (a delay turns ever faster)
        assert np.abs(np.diff(got_phase)).max() < 30


def test_response_in_hertz():
    t = tf.parse("1/(1 + s*T)", ["T"])
    mag, _ = (expr.parse(e) for e in t.response("f", hertz=True))
    fc = 1 / (2 * np.pi * 1e-3)
    assert mag.value({"T": 1e-3, "f": fc}) == pytest.approx(-3.0103, abs=1e-4)


def test_variable_roots_and_range():
    t = tf.parse("(z + 1)/(z - 0.5)", [])
    assert t.var == tf.DISCRETE
    zeros, poles = t.roots({})
    assert zeros.tolist() == [-1] and poles.tolist() == [0.5]
    assert tf.corner_range(tf.parse("1/((1 + s/10)*(1 + s/1000))", []), {}) == (1.0, 1e4)
    assert tf.corner_range(tf.parse("exp(-s*T)", ["T"]), {"T": 0.01}) == (10.0, 1e3)


@pytest.mark.parametrize(("src", "params", "message"), [
    ("1/(1 + s*tau)", [], "unknown name `tau` in H"),
    ("sin(s)/s", [], "H may only use + - * / ^"),
    ("1/(1 + s)^0.5", [], "a power of a term in s must be a whole number"),
    ("1/(1 + sqrt(s))", [], "is not a polynomial in s"),
    ("exp(-s^2)", [], "a delay is written exp(-s*T)"),
    ("1/(s^3 + a*s + 1)", ["a"], "write it as a product of first- and second-order factors"),
    ("5", [], "H does not depend on s"),
    ("1/(1 + s)", ["s"], "`s` is the transfer function's variable"),
    ("1/(1 + s", [], "H"),
])
def test_parse_errors(src, params, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        tf.parse(src, params)


async def test_bode_ids_probe_and_sliders(env):
    bode = COMPONENTS["bode"](env)
    spec = bode.normalize({"H": "1/(1 + 2*D*s/w0 + (s/w0)^2)",
                           "params": {"w0": "1k", "D": [0.2, 0.05, 1.5]},
                           "lines": {"w0": {"x": "w0"}}})
    rendered = await bode.render(spec, Theme())
    data = rendered.data
    assert data["x"]["log"] and data["x"]["min"] == 100 and data["x"]["max"] == 1e4
    assert [[c["id"] for c in p["f"]] for p in data["panels"]] == [["mag"], ["phase"]]
    assert all(t % 10 == 0 for t, _ in data["panels"][0]["y"]["ticks"])
    assert all(t % 45 == 0 for t, _ in data["panels"][1]["y"]["ticks"])
    assert rendered.info["mag"].summary.startswith("magnitude in dB of H(s)")
    assert bode.probe(spec, "phase", 1000.0) == "ω=1k/s: |H|=7.96dB, arg H=-90°"
    moved = bode.set_param(spec, "D", 0.5)
    assert moved["H"] == spec["H"] and moved["params"]["D"]["value"] == "500m"
    assert bode.param_text(moved, "D") == "500m"


async def test_bode_several_functions_in_hertz(env):
    bode = COMPONENTS["bode"](env)
    spec = bode.normalize({"H": {"a": "1/(1 + s/100)", "b": "1/(1 + s/1000)^2"},
                           "f": [1, "10k"], "phase": False})
    data = (await bode.render(spec, Theme())).data
    assert data["x"]["unit"] == "Hz" and data["legend"]
    assert [[c["id"] for c in p["f"]] for p in data["panels"]] == [["a_mag", "b_mag"]]
    assert bode.probe(spec, "b_mag", 1000 / (2 * np.pi)).startswith("f=159Hz: |b|=-6.02dB")


@pytest.mark.parametrize(("kind", "spec", "message"), [
    ("bode", {"H": "1/(1 + s)", "w": [1, 10], "f": [1, 10]}, "f: give the range as `w`"),
    ("bode", {"H": "1/(z - 0.5)"}, "H: needs H(s)"),
    ("bode", {"H": {"a": "1/(1 + s)", "b": "1/(1 + x)"}}, "H.b: unknown name `x`"),
    ("bode", {"H": "1/(1 + s)", "w": [10, 1]}, "w: expected 0 < min < max"),
    ("bode", {"H": "1/(1 + s)", "lines": {"fc": {"x": "wc"}}}, "lines.fc: column 1: unknown name `wc`"),
    ("nyquist", {"H": "1/(1 + s)", "w": [0, 10]}, "w: expected 0 < min < max"),
    ("pz", {"H": "exp(-s*T)", "params": {"T": 1}}, "H: H has neither poles nor zeros"),
])
async def test_errors_name_the_field(env, kind, spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS[kind](env).normalize(spec)


async def test_nyquist_info_and_figure(env):
    nyquist = COMPONENTS["nyquist"](env)
    spec = nyquist.normalize({"H": {"L1": "2/(1 + s)^3", "L2": "8/(1 + s)^3"}, "title": "T"})
    rendered = await nyquist.render(spec, Theme())
    assert set(rendered.info) == {"crit", "L1", "L2"}
    assert "title" not in rendered.svg and "T" not in re.findall(r"data-napkin-id='([^']+)'",
                                                                 rendered.svg)
    tex = nyquist.tex(spec, Theme())
    assert "title={T}" in tex and tex.count("napkin id=L1") == 2  # locus and its mirror


async def test_pz_multiplicity_and_info(env):
    pz = COMPONENTS["pz"](env)
    spec = pz.normalize({"H": "(s + 3)/((s + 1)^2*(s^2 + 2*s + 5))"})
    info = (await pz.render(spec, Theme())).info
    assert info["p1"].summary == "pole at -1 + 2j (ω0 = 2.236/s, D = 0.447)"
    assert info["p2"].summary == "pole (2-fold) at -1"
    assert info["z1"].summary == "zero at -3"
    discrete = pz.normalize({"H": "z/(z^2 - z + 0.5)"})
    info = (await pz.render(discrete, Theme())).info
    assert info["p1"].summary == "pole at 0.5 + 0.5j (|z| = 0.7071)"
    assert "circle[radius=1]" in pz.tex(discrete, Theme())
