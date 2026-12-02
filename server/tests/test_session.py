"""The board, the viewer protocol and what the agent reads back."""

import yaml

from napkin.paths import components_dir

PINOUT = "kind: pinout\nid: esp\npart: esp32-c3-supermini"


def example(kind, name):
    return (components_dir() / kind / "examples" / f"{name}.yaml").read_text()


async def test_show_reports_ids_and_viewer_url(session):
    result = (await session.show(PINOUT)).text
    assert result.splitlines() == [
        "shown: esp", "no viewer connected yet; the board waits for one. Give the user this link: "
        "http://localhost:8765/#tok (no need to also describe the figure in text)"]


async def test_same_id_replaces_in_place(session):
    await session.show(PINOUT)
    await session.show(example("plot", "rc-charging"))
    await session.show(PINOUT + "\nhighlight: [GPIO9]")
    assert [b.id for b in session.blocks] == ["esp", "rc"]
    assert session.block("esp").spec["highlight"] == ["GPIO9"]


async def test_auto_ids_and_partial_failure(session):
    shown = await session.show("- {kind: math, tex: a}\n- {kind: math, tex: b}\n"
                               "- {kind: plot, x: [t, 0, 1], f: {y: sinn(t)}}")
    result = shown.text
    assert shown.ids == ["math1", "math2"] and not shown.replaced
    assert "shown: math1, math2" in result
    assert "error plot1: f.y: column 1: unknown function `sinn`; did you mean `sin`?" in result


async def test_document_replaces_board_and_sets_theme(session):
    await session.show(PINOUT)
    doc = "---\ntheme: {symbols: ieee}\n---\n# RC\n\nText.\n\n```circuit\n" + \
          yaml.safe_dump({k: v for k, v in yaml.safe_load(example("circuit", "rc-lowpass")).items()
                          if k != "kind"}) + "```\n"
    result = (await session.show(doc)).text
    assert result.startswith("shown: lowpass")
    assert [type(i).__name__ for i in session.items] == ["ProseItem", "Block"]
    assert session.theme.symbols == "ieee"
    assert "# RC" in session.markdown() and "```circuit" in session.markdown()


async def test_math_errors_without_viewer_compile_statically(session):
    result = (await session.show("kind: math\nid: m\ntex: \\fracc{1}{2}")).text
    assert "error m: TeX: Undefined control sequence `\\fracc`" in result
    assert session.block("m") is None


async def test_math_errors_come_from_the_viewer(session, viewer_cls):
    viewer = viewer_cls(session, errors={"m": "KaTeX parse error: Undefined control sequence: \\foo"})
    await session.attach(viewer)
    result = (await session.show("kind: math\nid: m\ntex: \\foo")).text
    assert result.splitlines() == ["shown: m",
                                   "error m: KaTeX parse error: Undefined control sequence: \\foo"]


async def test_update_merge_patch_and_remove(session):
    await session.show(PINOUT)
    assert await session.update("esp", {"highlight": ["GPIO8"]}) == "updated: esp"
    assert "no pin `GPIO99`" in await session.update("esp", {"highlight": ["GPIO99"]})
    assert session.block("esp").spec["highlight"] == ["GPIO8"]  # failed update leaves it
    assert await session.update("esp", None) == "removed: esp"
    assert "no block `esp`" in await session.update("esp", {})


async def test_viewer_events_become_text(session, viewer_cls):
    await session.show(PINOUT)
    await session.show(example("plot", "rc-charging"))
    viewer = viewer_cls()
    await session.attach(viewer)
    assert viewer.messages[0]["t"] == "board"
    await session.handle(viewer, {"t": "select", "ids": ["esp/GPIO8"]})
    await session.handle(viewer, {"t": "select", "ids": ["esp/GPIO9"]})
    await session.handle(viewer, {"t": "param", "block": "rc", "name": "tau", "value": 0.0015})
    await session.handle(viewer, {"t": "param", "block": "rc", "name": "tau", "value": 0.0012})
    await session.handle(viewer, {"t": "probe", "block": "rc", "element": "uC", "x": 0.001})
    await session.handle(viewer, {"t": "ask", "text": "what's special about this one?"})
    assert session.state().splitlines() == [
        "selection:",
        "- esp/GPIO9: strapping pin: low at reset = download boot; BOOT button to GND",
        "since last call:",
        "- selected esp/GPIO9",
        "- moved rc/tau: 1ms → 1.2ms",
        "- probed rc/uC at t=1ms: uC=2.83V",
        '- asked: "what\'s special about this one?"',
    ]
    assert session.state().splitlines()[-1] == "no new events"
    assert session.block("rc").spec["params"]["tau"]["value"] == "1.2ms"


async def test_param_change_reaches_other_viewers_only(session, viewer_cls):
    await session.show(example("plot", "rc-charging"))
    a, b = viewer_cls(), viewer_cls()
    await session.attach(a)
    await session.attach(b)
    await session.handle(a, {"t": "param", "block": "rc", "name": "tau", "value": 0.0015})
    assert [m["t"] for m in a.messages] == ["board"]
    assert [m["t"] for m in b.messages] == ["board", "upsert"]


async def test_garbage_from_viewers_is_ignored(session, viewer_cls):
    await session.show(PINOUT)
    viewer = viewer_cls()
    for message in [{"t": "param", "block": "esp", "name": "x", "value": "nan?"},
                    {"t": "probe", "block": "nope"}, {"t": "unknown"}, {"t": "select", "ids": 5}]:
        await session.handle(viewer, message)
    assert session.state() == "selection: none\nno new events"


async def test_quiet_state_reports_only_changes(session):
    await session.show("kind: pinout\nid: esp\npart: esp32-c3-supermini")
    assert session.state(quiet=True) == ""
    await session.handle(None, {"t": "select", "ids": ["esp/GPIO9"]})
    first = session.state(quiet=True)
    assert "esp/GPIO9: strapping pin" in first and "selected esp/GPIO9" in first
    assert session.state(quiet=True) == ""  # same selection, nothing new
    assert "esp/GPIO9" in session.state()  # the plain call always answers


async def test_questions_carry_the_selection(session):
    asked = []

    async def on_ask(text):
        asked.append(text)

    session.on_ask = on_ask
    await session.show("kind: pinout\nid: esp\npart: esp32-c3-supermini")
    await session.handle(None, {"t": "ask", "text": "why?"})
    await session.handle(None, {"t": "select", "ids": ["esp/GPIO8"]})
    await session.handle(None, {"t": "ask", "text": "and this one?"})
    assert asked[0] == "why?"
    assert asked[1].startswith("and this one?\n(selected in napkin: esp/GPIO8: strapping pin")


async def test_changes_are_reported_for_saving(session):
    saved = []
    session.on_change = lambda s: saved.append(len(s.items))
    await session.show("kind: math\nid: m\ntex: x")
    await session.update("m", {"tex": "y"})
    await session.update("m", None)
    assert saved == [1, 1, 0]
