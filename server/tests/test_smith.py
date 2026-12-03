"""smith: impedances to reflection coefficients and matching steps, checked against
the transmission-line formulas."""

import cmath
import math

import numpy as np
import pytest

from napkin.blocks import SpecError
from napkin.components.smith import Chart, _impedance, admittance_arc, constant_circle, gamma
from napkin.theme import Theme


def chart(spec: dict) -> Chart:
    return Chart(spec)


@pytest.mark.parametrize(("raw", "z"), [
    ("100 + 50j", 100 + 50j), ("25 - j40", 25 - 40j), ("-j30", -30j), ("j", 1j),
    ("50", 50), (75, 75), ("12.5−j3e1 Ω", 12.5 - 30j), ("2+1i", 2 + 1j), ("1e3+j2e2", 1e3 + 2e2j),
])
def test_impedances_read_as_engineers_write_them(raw, z):
    assert _impedance(raw, "p") == z


def test_open_and_short_sit_on_the_rim():
    c = chart({"points": {"O": "inf", "S": 0, "M": 50}})
    assert c.points == {"O": 1, "S": -1, "M": 0}
    assert "VSWR ∞" in c.info()["O"].summary
    assert c.info()["M"].summary.endswith("VSWR 1: matched, return loss ∞ dB")


def test_a_line_of_z0_turns_on_the_vswr_circle_toward_the_generator():
    c = chart({"points": {"ZL": "100 + 50j"}, "steps": {"d": {"line": 0.125}}})
    path = c.steps[0].path
    assert np.allclose(abs(path), abs(c.points["ZL"]))
    assert cmath.phase(path[-1] / path[0]) == pytest.approx(-math.pi / 2)  # 4π·l, clockwise


def test_a_line_of_another_impedance_follows_the_line_formula():
    zl, length, z_load = 70.7, 0.18, 30 - 20j
    c = chart({"points": {"ZL": z_load}, "steps": {"T": {"line": length, "z0": zl}}})
    t = math.tan(2 * math.pi * length)
    z_in = zl * (z_load + 1j * zl * t) / (zl + 1j * z_load * t)
    assert c.at["T"] == pytest.approx(gamma(z_in / 50))


def test_quarter_wave_transformer_matches():
    c = chart({"points": {"ZL": 100}, "steps": {"T": {"line": 0.25, "z0": 70.7107}}})
    assert abs(c.at["T"]) < 1e-5
    assert "of 70.7 Ω line" in c.info()["T"].summary


def test_single_stub_match():
    c = chart({"points": {"ZL": "100 + 50j"},
               "steps": {"d": {"line": 0.1988}, "B": {"stub": "short", "length": 0.125}}})
    y_d = (1 - c.at["d"]) / (1 + c.at["d"])
    assert y_d.real == pytest.approx(1, abs=1e-3)  # on the g = 1 circle
    assert abs(c.at["B"]) < 1e-3
    assert c.info()["B"].summary.startswith("short stub 0.125λ: Δy = −j1 from d")
    open_stub = chart({"points": {"ZL": 50}, "steps": {"B": {"stub": "open", "length": 0.125}}})
    assert open_stub.at["B"] == pytest.approx(gamma(1 / (1 + 1j)))  # y = 1 + j1


def test_series_moves_on_constant_r_and_shunt_on_constant_g():
    c = chart({"points": {"ZL": "25 - j40"}, "f": "1GHz",
               "steps": {"L1": {"series": {"L": "10nH"}}, "C1": {"shunt": {"C": "2pF"}}}})
    z = (1 + c.steps[0].path) / (1 - c.steps[0].path)
    assert np.allclose(z.real, 0.5)
    assert z[-1].imag == pytest.approx((-40 + 2 * math.pi * 1e9 * 10e-9) / 50)
    y = (1 - c.steps[1].path) / (1 + c.steps[1].path)
    assert np.allclose(y.real, y[0].real)
    assert y[-1].imag - y[0].imag == pytest.approx(2 * math.pi * 1e9 * 2e-12 * 50)
    assert c.info()["L1"].summary.startswith("series L = 10nH: Δz = j1.26 from ZL")


def test_a_second_chain_starts_from_a_named_point_in_its_own_colour():
    c = chart({"points": {"ZL": "100 + 50j"},
               "steps": {"d1": {"line": 0.1988}, "d2": {"line": 0.3, "from": "ZL"},
                         "B2": {"shunt": "-j50"}}})
    assert [s.chain for s in c.steps] == [0, 1, 1]
    assert c.steps[2].start == "d2"
    assert "napkinc2" in c.tex(Theme())


def test_grid_and_circles_are_where_the_chart_says():
    for v in (0.2, 1, 5):
        r, g = constant_circle("r", v)[1:-1], constant_circle("g", v)[1:-1]  # ends: Γ = ±1
        assert np.allclose(((1 + r) / (1 - r)).real, v)
        assert np.allclose(((1 - g) / (1 + g)).real, v)
    for b in (0.5, -2):
        arc = admittance_arc(b)
        assert arc[0] == pytest.approx(-1) and abs(arc[-1]) == pytest.approx(1)
        assert np.all(abs(arc) <= 1 + 1e-9)
        y = (1 - arc[1:-1]) / (1 + arc[1:-1])
        assert np.allclose(y.imag, b)


@pytest.mark.parametrize(("spec", "field", "words"), [
    ({"points": {"ZL": "100 + fifty j"}}, "points.ZL", "not an impedance"),
    ({"points": {"ZL": "-10 + j5"}}, "points.ZL", "negative resistance"),
    ({"points": {"ZL": 50}, "z0": 0}, "z0", "must be positive"),
    ({"points": {"ZL": 50}, "steps": {"a": {"line": 0.1, "series": "j5"}}}, "steps.a",
     "give one move"),
    ({"points": {"ZL": 50}, "steps": {"a": {"label": "x"}}}, "steps.a", "give one move"),
    ({"points": {"ZL": 50}, "steps": {"a": {"line": 0.1, "length": 0.1}}}, "steps.a.length",
     "`length` is a stub's"),
    ({"points": {"ZL": 50}, "steps": {"a": {"series": "j5", "z0": 75}}}, "steps.a.z0",
     "line's or stub's"),
    ({"points": {"ZL": 50}, "steps": {"a": {"stub": "short"}}}, "steps.a", "needs its `length`"),
    ({"points": {"ZL": 50}, "steps": {"a": {"series": {"C": "1pF"}}}}, "steps.a.series",
     "needs the frequency"),
    ({"points": {"ZL": 50}, "steps": {"a": {"shunt": 0}}}, "steps.a.shunt", "shorts everything"),
    ({"points": {"ZL": 50}, "steps": {"a": {"line": 0.1, "from": "Zx"}}}, "steps.a.from",
     "`Zx` is neither a point nor an earlier step (those are ZL)"),
    ({"points": {"ZL": 50}, "steps": {"ZL": {"line": 0.1}}}, "steps.ZL", "names a point"),
    ({"points": {"r1": 50}, "circles": ["r1"]}, "circles", "names a point or step"),
])
def test_errors_name_the_field(spec, field, words):
    with pytest.raises(SpecError) as e:
        chart(spec)
    assert words in str(e.value)
    assert e.value.path == field
