import pytest

from napkin.parts import PartLibrary, check_part, pin_number


def test_every_part_validates_and_cites_sources():
    lib = PartLibrary()
    assert lib.names()
    for name in lib.names():
        part = lib.get(name)  # validates against parts/schema.json and checks citations
        for pin in part["pins"].values():
            assert pin["summary"], name


def test_pins_are_numbered_counter_clockwise_from_pin_1():
    # a DIP-8: left row 1..4 downwards, right row 8..5 downwards
    assert [pin_number("left", i, 4) for i in range(4)] == [1, 2, 3, 4]
    assert [pin_number("right", i, 4) for i in range(4)] == [8, 7, 6, 5]


def chip(left, right, pins="ABCD"):
    return {"board": {"style": "dip", "rows": {"left": left, "right": right}},
            "pins": {p: {"type": "io", "summary": p} for p in pins}, "sources": {}}


@pytest.mark.parametrize(("left", "right", "words"), [
    (["A", "B"], ["C"], "pins not in any row: D"),
    (["A", "B"], ["C", "D", "A"], "in more than one place: A"),
    (["A"], ["B", "C", "D"], "numbered rows"),
    (["A", "B"], ["C", "E"], "unknown pin `E`"),
])
def test_rows_place_every_pin_once(left, right, words):
    with pytest.raises(ValueError, match=words):
        check_part(chip(left, right), "x.yaml")
