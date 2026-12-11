"""filter: coefficients from H(z), structures and what their parts say."""

import re

import pytest

from napkin.blocks import SpecError
from napkin.components import COMPONENTS
from napkin.components.filter import Structure, Time, coefficients
from napkin.theme import Theme


def _info(spec):
    return {k: v.summary for k, v in Structure(spec, Theme()).info().items()}


def test_coefficients_from_h_are_normalized_to_a0():
    c = coefficients({"H": "(2 + 2*z^-1)/(2 - z^-1)"})
    assert [float(v) for v in c.b] == [1, 1] and [float(v) for v in c.a] == [1, -0.5]
    c = coefficients({"H": "(z^2 + 1)/(z^2 - 0.9*z + 0.81)"})  # positive powers of z work too
    assert [float(v) for v in c.b] == [1, 0, 1] and [float(v) for v in c.a] == [1, -0.9, 0.81]
    assert coefficients({"b": [0.5, 0.5]}).fir


def test_direct2_adders_and_difference_equation():
    info = _info({"b": ["b0", "b1", "b2"], "a": [1, "a1", "a2"]})
    assert info["s2"] == "adder: w[n] = x[n] - a1*w[n-1] - a2*w[n-2]"
    assert info["s4"] == "adder: y[n] = b0*w[n] + b1*w[n-1] + b2*w[n-2]"
    assert info["y"] == ("output y[n] = b0*x[n] + b1*x[n-1] + b2*x[n-2] - a1*y[n-1] - a2*y[n-2]; "
                         "H(z) = (b0 + b1*z^-1 + b2*z^-2)/(1 + a1*z^-1 + a2*z^-2)")
    assert info["a1"] == "a1: feedback gain -a1 on w[n-1]"
    assert info["d2"] == "delay: w[n-1] → w[n-2]"


def test_transposed_states_and_zero_coefficients():
    info = _info({"H": "(1 + z^-2)/(1 - 0.9*z^-1 + 0.81*z^-2)", "form": "transposed"})
    assert "b1" not in info  # a zero coefficient has no gain
    assert info["s2"] == "adder: v1[n] = 0.9*y[n] + v2[n-1]"
    assert info["s3"] == "adder: y[n] = x[n] + v1[n-1]"
    assert info["a2"] == "a2 = 0.81: feedback gain -0.81 on y[n-2]"


def test_fir_forms_and_direct1_ids():
    fir = _info({"b": ["1/3", "1/3", "1/3"]})
    assert fir["s2"] == "adder: y[n] = 1/3*x[n] + 1/3*x[n-1] + 1/3*x[n-2]"
    assert fir["d1"] == "delay: x[n] → x[n-1]"
    transposed = _info({"b": [1, 2, 3], "form": "transposed"})
    assert transposed["s1"] == "adder: v1[n] = 2*x[n] + v2[n-1]"
    assert transposed["s2"] == "adder: y[n] = x[n] + v1[n-1]"
    df1 = _info({"H": "(1 - z^-1)/(1 - 0.8*z^-1)", "form": "direct1", "input": "u",
                 "output": "v"})
    assert {"dx1", "dy1", "b0", "b1", "a1", "u", "v"} <= set(df1)
    assert df1["s2"] == "adder: v[n] = u[n] - u[n-1] + 0.8*v[n-1]"


def test_continuous_time_integrators_and_differential_equation():
    c = coefficients({"H": "(s^2 + 2*s - 3)/(s^2 + 4)"}, Time(continuous=True))
    assert [float(v) for v in c.b] == [1, 2, -3] and [float(v) for v in c.a] == [1, 0, 4]
    spec = {"b": [1, 2, -3], "a": [1, 0, 4], "time": "continuous"}
    info = _info(spec)
    assert info["s1"] == "adder: w(t) = x(t) - 4*∫^2 w(t)"
    assert info["s3"] == "adder: y(t) = w(t) + 2*∫w(t) - 3*∫^2 w(t)"
    assert info["d2"] == "integrator: ∫w(t) → ∫^2 w(t)"
    assert info["y"] == ("output y''(t) = x''(t) + 2*x'(t) - 3*x(t) - 4*y(t); "
                         "H(s) = (1 + 2*s^-1 - 3*s^-2)/(1 + 4*s^-2)")
    tex = Structure(spec, Theme()).tex()
    assert r"$\frac{1}{s}$" in tex and "$x(t)$" in tex and "z^{-1}" not in tex
    transposed = _info({**spec, "form": "transposed"})
    assert transposed["s2"] == "adder: v1(t) = 2*x(t) + ∫v2(t)"


def test_coefficients_follow_the_decimal_comma():
    tex = Structure({"b": [0.25, 0.5]}, Theme(decimal="comma")).tex()
    assert "0{,}25" in tex and "napkin id=b1" in tex


@pytest.mark.parametrize(("spec", "message"), [
    ({"H": "1 + z^-1", "b": [1]}, "H: give `H` or `b` and `a`, not both"),
    ({"H": "2*s + 1"}, "H: H does not depend on z"),
    ({"H": "z"}, "H: H is not causal"),
    ({"H": "3"}, "H: H does not depend on z"),
    ({"b": [2]}, "b: H is a constant gain"),
    ({"b": [1] * 10}, "b: order 9: at most 8 delays fit"),
    ({"b": [1, 1], "a": ["a0", 1]}, "a[0]: a[0] must be 1"),
    ({"b": [1, 1], "form": "direct2"}, "form: an FIR filter takes form direct or transposed"),
    ({"b": [1, 1], "a": [1, 0.5], "form": "direct"},
     "form: an IIR filter takes form direct2, direct1 or transposed"),
    ({"b": [1, 1], "input": "y"}, "output: input and output need different names"),
    ({"H": "1/(1 + z^-1)", "time": "continuous"}, "H: H does not depend on s"),
    ({"H": "s", "time": "continuous"}, "H: H is not proper"),
    ({"b": [1, 1], "time": "analog"}, "time: time is discrete or continuous"),
])
def test_errors_name_the_field(env, spec, message):
    with pytest.raises(SpecError, match=re.escape(message)):
        COMPONENTS["filter"](env).normalize(spec)
