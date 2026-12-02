import pytest

from napkin.blocks import SpecError, merge_patch, parse_document, parse_input, render_document

KINDS = {"math", "plot", "circuit", "pinout"}


def test_yaml_single_block():
    doc = parse_input("kind: pinout\npart: esp32-c3-supermini", KINDS)
    (block,) = doc.blocks
    assert block.kind == "pinout" and block.spec == {"part": "esp32-c3-supermini"}
    assert block.error is None


def test_yaml_list():
    doc = parse_input("- {kind: math, id: a, tex: x}\n- {kind: math, tex: y}", KINDS)
    assert [b.id for b in doc.blocks] == ["a", None]


def test_markdown_document():
    text = """---
title: RC
theme: {symbols: ieee}
---
# Charging

Some prose with $\\tau$.

```math
id: tau
tex: \\tau = RC
```

```python
print("not a napkin block")
```
"""
    doc = parse_input(text, KINDS)
    assert doc.meta["title"] == "RC"
    assert [b.id for b in doc.blocks] == ["tau"]
    prose = [i.text for i in doc.items if not hasattr(i, "kind")]
    assert prose[0].startswith("# Charging")
    assert 'print("not a napkin block")' in prose[1]


def test_markdown_round_trip():
    text = "Intro\n\n```math\nid: a\ntex: x^2\n```\n\nOutro\n"
    doc = parse_document(text, KINDS)
    again = parse_document(render_document(doc), KINDS)
    assert [type(i).__name__ for i in again.items] == ["Prose", "BlockSource", "Prose"]
    assert again.blocks[0].spec == {"id": "a", "tex": "x^2"}


def test_multiline_strings_dump_as_block_scalars():
    doc = parse_document("```circuit\nid: c\nnetlist: |\n  R1 1 2; right\n  W 2 3; right\n```",
                         KINDS)
    assert "netlist: |" in render_document(doc)


@pytest.mark.parametrize("text,message", [
    ("part: x", "missing `kind`"),
    ("kind: plott", "unknown kind `plott`"),
    ("kind: math\nid: 1a\ntex: x", "must start with a letter"),
    ("kind: math\ntex: [x", "invalid YAML"),
    ("- 1\n- 2", "expected a mapping"),
])
def test_input_errors(text, message):
    try:
        doc = parse_input(text, KINDS)
        errors = [str(b.error) for b in doc.blocks if b.error]
        assert any(message in e for e in errors), errors
    except SpecError as e:
        assert message in str(e)


def test_merge_patch_rfc7386():
    target = {"a": "b", "c": {"d": "e", "f": "g"}}
    patch = {"a": "z", "c": {"f": None}}
    assert merge_patch(target, patch) == {"a": "z", "c": {"d": "e"}}
    assert merge_patch({"a": [1, 2]}, {"a": [3]}) == {"a": [3]}
    assert merge_patch(target, {}) == target
