import json
import math
from pathlib import Path

import numpy as np
import pytest

from napkin import expr
from napkin.units import format_si, parse_quantity

CASES = json.loads((Path(__file__).parents[2] / "conformance" / "expr.json").read_text())


@pytest.mark.parametrize("case", CASES["values"], ids=lambda c: c["expr"])
def test_value(case):
    parsed = expr.parse(case["expr"])
    vars_ = case.get("vars", {})
    parsed.check(vars_)
    assert math.isclose(parsed.value(vars_), case["value"], rel_tol=1e-12, abs_tol=1e-15)
    if "unit" in case:
        assert parsed.unit == case["unit"]


@pytest.mark.parametrize("case", CASES["errors"], ids=lambda c: c["expr"] or "<empty>")
def test_error(case):
    with pytest.raises(expr.ExprError) as info:
        parsed = expr.parse(case["expr"])
        parsed.check(case.get("vars", {}))
    assert case["error"] in str(info.value)


def test_vectorized():
    t = np.linspace(0, 1, 5)
    y = expr.evaluate("t < 0.5 ? 0 : 2*t", {"t": t})
    assert y.tolist() == [0, 0, 1.0, 1.5, 2.0]


def test_division_by_zero_is_inf_not_exception():
    assert math.isinf(expr.evaluate("1/0"))


def test_error_column():
    with pytest.raises(expr.ExprError, match="column 5: "):
        expr.parse("1 + )")


@pytest.mark.parametrize(
    "text,value,unit",
    [("4.7k", 4700, None), ("5ms", 5e-3, "s"), ("-3.3V", -3.3, "V"), (2, 2.0, None)],
)
def test_parse_quantity(text, value, unit):
    q = parse_quantity(text)
    assert math.isclose(q.value, value) and q.unit == unit


@pytest.mark.parametrize(
    "value,unit,text",
    [(0.0015, "s", "1.5ms"), (4700, "Ω", "4.7kΩ"), (1e-7, "F", "100nF"), (0, "V", "0V"),
     (999.99, None, "1k"), (2.2e-6, "F", "2.2µF")],
)
def test_format_si(value, unit, text):
    assert format_si(value, unit) == text


@pytest.mark.parametrize("src,tex", [
    ("pi/2", r"\frac{\pi}{2}"), ("3*pi/2", r"\frac{3 \pi}{2}"), ("-pi/2", r"-\frac{\pi}{2}"),
    ("-sqrt(2)", r"-\sqrt{2}"), ("2*pi*f*t", r"2 \pi f t"), ("omega0", r"\omega_{0}"),
    ("2*3", r"2 \cdot 3"), ("exp(-t/tau)", r"\mathrm{e}^{-\frac{t}{\tau}}"),
    ("(a + b)*c", r"\left(a + b\right) c"), ("x^2", r"{x}^{2}"),
    ("-2*pi", r"-2 \pi"), ("-3*pi/2", r"-\frac{3 \pi}{2}"), ("2*-pi", r"2 \left(-\pi\right)"),
])
def test_to_tex(src, tex):
    assert expr.to_tex(expr.parse(src)) == tex


def test_to_tex_decimal_comma():
    assert expr.to_tex(expr.parse("1.5*pi"), "comma") == r"1{,}5 \pi"


def test_literals():
    assert expr.parse("-3ms").is_literal and not expr.parse("sqrt(2)").is_literal
