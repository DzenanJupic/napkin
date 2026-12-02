"""The five tools, called through a real MCP client (in process)."""

import pytest
from mcp import Client

from napkin.mcp_tools import build_mcp


@pytest.fixture
def mcp(runtime):
    return build_mcp(lambda: runtime.session, runtime.exporter)


def text(result):
    assert not result.is_error, result
    return "".join(c.text for c in result.content)


async def test_lists_exactly_five_tools(mcp):
    async with Client(mcp) as client:
        tools = await client.list_tools()
    assert sorted(t.name for t in tools.tools) == [
        "napkin_catalog", "napkin_export", "napkin_show", "napkin_state", "napkin_update"]


async def test_instructions_name_every_kind(mcp):
    async with Client(mcp) as client:
        assert all(kind in client.instructions for kind in ("math", "plot", "circuit", "pinout"))


async def test_show_state_update_export(mcp, runtime, tmp_path):
    async with Client(mcp) as client:
        shown = text(await client.call_tool(
            "napkin_show", {"spec": "kind: pinout\nid: esp\npart: esp32-c3-supermini"}))
        assert shown.startswith("shown: esp")
        await runtime.session.handle(None, {"t": "select", "ids": ["esp/GPIO9"]})
        state = text(await client.call_tool("napkin_state", {}))
        assert "esp/GPIO9: strapping pin" in state
        updated = text(await client.call_tool(
            "napkin_update", {"id": "esp", "patch": {"highlight": ["GPIO9"]}}))
        assert updated == "updated: esp"
        out = tmp_path / "esp.svg"
        exported = text(await client.call_tool(
            "napkin_export", {"target": "esp", "format": "svg", "path": str(out)}))
        assert exported == f"saved: {out}" and "data-napkin-id='GPIO9'" in out.read_text()


async def test_catalog(mcp):
    async with Client(mcp) as client:
        listing = text(await client.call_tool("napkin_catalog", {}))
        assert listing.splitlines()[0].startswith("math: ")
        pinout = text(await client.call_tool("napkin_catalog", {"kind": "pinout"}))
        assert "Parts: esp32-c3-supermini" in pinout
        bad = text(await client.call_tool("napkin_catalog", {"kind": "nope"}))
        assert bad.startswith("error: unknown kind")


async def test_typical_specs_are_small():
    """Roadmap: a typical example costs the agent ≤ ~150 output tokens."""
    from napkin.paths import components_dir

    for path in components_dir().glob("*/examples/*.yaml"):
        assert len(path.read_text()) / 4 < 150 * 1.2, path  # ~4 characters per token
