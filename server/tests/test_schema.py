"""Every schema is valid, and typical agent mistakes get messages that name
the field and what to change (principle 8)."""


import pytest

from napkin import schema
from napkin.blocks import SpecError
from napkin.components import KINDS
from napkin.paths import components_dir


@pytest.mark.parametrize("kind", KINDS)
def test_schema_is_valid_and_has_docs(kind):
    from jsonschema import Draft202012Validator

    Draft202012Validator.check_schema(schema.load_schema(kind))
    doc = (components_dir() / kind / "doc.md").read_text()
    assert doc.startswith(f"# {kind}: ")
    assert len(doc.splitlines()) <= 25, "doc.md is what the agent reads: keep it ≤ 25 lines"
    assert f"```{kind}" in doc, "doc.md needs one example"
    assert list((components_dir() / kind / "examples").glob("*.yaml"))


@pytest.mark.parametrize("kind,spec,message", [
    ("plot", {"x": [0, 1], "f": {"y": "t"}}, "x: expected [var, min, max]"),
    ("plot", {"x": ["t", 0, 1], "f": {"y": "t"}, "colour": "red"}, "unknown field `colour`"),
    ("plot", {"x": ["t", 0, 1]}, "missing field `f`"),
    ("plot", {"x": ["t", 0, 1], "f": {"y": "t"}, "params": {"a": [1, 2]}},
     "params.a: expected a constant"),
    ("pinout", {}, "missing field `part`"),
    ("circuit", {"netlist": "R1 1 2", "labels": "all"}, "labels: must be one of"),
    ("math", {"tex": 5}, "tex: expected string"),
])
def test_messages(kind, spec, message):
    with pytest.raises(SpecError) as info:
        schema.validate(kind, spec)
    assert message in str(info.value)


def test_examples_validate():
    import yaml

    for kind in KINDS:
        for path in (components_dir() / kind / "examples").glob("*.yaml"):
            spec = yaml.safe_load(path.read_text())
            assert spec.pop("kind") == kind
            schema.validate(kind, spec)
