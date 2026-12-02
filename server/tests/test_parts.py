from napkin.parts import PartLibrary


def test_every_part_validates_and_cites_sources():
    lib = PartLibrary()
    assert lib.names()
    for name in lib.names():
        part = lib.get(name)  # validates against parts/schema.json and checks citations
        for pin in part["pins"].values():
            assert pin["summary"], name
