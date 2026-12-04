"""The five tools, called through a real MCP client (in process)."""

import json

import pytest
from mcp import Client

from napkin.mcp_tools import build_mcp


@pytest.fixture
def mcp(runtime):
    return build_mcp(lambda _: runtime.session, runtime.exporter, local_files=True)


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
        compiled = tmp_path / "esp.json"
        await client.call_tool("napkin_export", {"target": "esp", "format": "json",
                                                 "path": str(compiled)})
        board = json.loads(compiled.read_text())  # what an app replays offline
        assert board["t"] == "board" and [i["id"] for i in board["items"]] == ["esp"]
        assert "data-napkin-id='GPIO9'" in board["items"][0]["svg"]
        assert board["items"][0]["info"]["GPIO9"]["summary"].startswith("strapping pin")



async def test_prompt_hook_attaches_only_changes(mcp, runtime):
    async with Client(mcp) as client:
        await client.call_tool("napkin_show", {"spec": "kind: pinout\nid: esp\npart: esp32-c3-supermini"})
        assert text(await client.call_tool("napkin_state", {"hook": True})) == ""
        await runtime.session.handle(None, {"t": "select", "ids": ["esp/GPIO9"]})
        out = json.loads(text(await client.call_tool("napkin_state", {"hook": True})))["hookSpecificOutput"]
        assert out["hookEventName"] == "UserPromptSubmit"
        assert "esp/GPIO9: strapping pin" in out["additionalContext"]
        assert text(await client.call_tool("napkin_state", {"hook": True})) == ""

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
        if path.parts[-3] == "tikz":  # the escape hatch is documented as costing more
            continue
        assert len(path.read_text()) / 4 < 150 * 1.2, path  # ~4 characters per token


async def test_show_opens_a_document_by_path(mcp, runtime, tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text("# Title\n\nText.\n\n```math\nid: m\ntex: x^2\n```\n")
    async with Client(mcp) as client:
        assert text(await client.call_tool("napkin_show", {"path": str(doc)})).startswith("shown: m")
        missing = text(await client.call_tool("napkin_show", {"path": str(tmp_path / "nope.md")}))
        assert missing.startswith("error: cannot read")
        both = text(await client.call_tool("napkin_show", {"spec": "x", "path": str(doc)}))
        assert both == "error: give either `spec` or `path`"
    assert [type(i).__name__ for i in runtime.session.items] == ["ProseItem", "Block"]


async def test_remote_servers_do_not_read_files(runtime, tmp_path):
    remote = build_mcp(lambda _: runtime.session, runtime.exporter)
    async with Client(remote) as client:
        result = text(await client.call_tool("napkin_show", {"path": str(tmp_path)}))
    assert "cannot read files" in result


# -- MCP Apps: the inline view in claude.ai and Claude Desktop ----------------------

APPS = "io.modelcontextprotocol/ui"


@pytest.fixture
def app_mcp(runtime):
    from napkin import paths
    from napkin.mcpapp import AppView

    view = AppView(paths.renderer_dir(), "http://localhost:8765")
    if not view.available():
        pytest.skip("needs the built renderer")
    return build_mcp(lambda _: runtime.session, runtime.exporter, app=view)


def apps_client(mcp):
    from mcp.client.extension import advertise

    return Client(mcp, extensions=[advertise(APPS, {"mimeTypes": ["text/html;profile=mcp-app"]})])


async def test_clients_without_apps_see_five_plain_tools(app_mcp):
    async with Client(app_mcp) as client:
        tools = await client.list_tools()
        shown = await client.call_tool("napkin_show", {"spec": "kind: math\nid: m\ntex: x"})
    assert len(tools.tools) == 5
    assert "napkin/view" not in (shown.meta or {}) and "link:" in text(shown)


async def test_apps_clients_get_the_view(app_mcp, runtime):
    async with apps_client(app_mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert tools["napkin_show"].meta["ui"]["resourceUri"] == "ui://napkin/view.html"
        assert tools["napkin_view_event"].meta["ui"]["visibility"] == ["app"]
        shown = await client.call_tool(
            "napkin_show", {"spec": "kind: pinout\nid: esp\npart: esp32-c3-supermini"})
        board = shown.meta["napkin/view"]["board"]
        assert text(shown) == "shown: esp"  # no viewer link: the chat shows it
        assert [i["id"] for i in board["items"]] == ["esp"] and board["url"].endswith("#tok")
        assert "data-napkin-id='GPIO9'" in board["items"][0]["svg"]
        await client.call_tool("napkin_view_event",
                               {"event": {"t": "select", "ids": ["esp/GPIO9"]}})
        assert runtime.session.selection == ["esp/GPIO9"]
        updated = await client.call_tool("napkin_update",
                                         {"id": "esp", "patch": {"highlight": ["GPIO9"]}})
        assert [i["id"] for i in updated.meta["napkin/view"]["board"]["items"]] == ["esp"]
        page = await client.read_resource("ui://napkin/view.html")
    (content,) = page.contents
    assert content.mime_type == "text/html;profile=mcp-app"
    assert content.meta["ui"]["csp"]["resourceDomains"] == ["http://localhost:8765"]
    assert "Napkin.startMcpApp" in content.text and "data:font/woff2" not in content.text


def test_app_fonts_are_served(runtime, tmp_path):
    import re

    from starlette.testclient import TestClient

    from napkin import paths
    from napkin.mcpapp import AppView
    from napkin.web import create_app

    view = AppView(paths.renderer_dir(), "http://localhost:8765")
    if not view.available():
        pytest.skip("needs the built renderer")
    font = re.search(r"/fonts/([0-9a-f]+\.woff2)", view.html()).group(1)
    with TestClient(create_app(runtime.hub, tmp_path, routes=view.routes())) as c:
        response = c.get(f"/fonts/{font}")
        assert response.status_code == 200 and response.content[:4] == b"wOF2"
        assert c.get("/fonts/nope.woff2").status_code == 404
