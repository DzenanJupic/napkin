"""The round trip: MCP client --stdio--> napkin --WebSocket--> browser, and back.

Needs the built viewer (`npm run build` in web/) and Node with Playwright."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys

import pytest
from mcp import Client, StdioServerParameters

from napkin import paths

DRIVER = paths.viewer_dir().parents[1] / "e2e" / "drive.mjs"


def _playwright_available() -> bool:
    if not shutil.which("node"):
        return False
    probe = subprocess.run(["node", "-e", "require('playwright')"], capture_output=True)
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(
    not (paths.viewer_dir() / "index.html").is_file() or not _playwright_available(),
    reason="needs the built viewer and Node with Playwright")


def text(result):
    assert not result.is_error, result
    return "".join(c.text for c in result.content)


def drive(url, steps):
    subprocess.run(["node", str(DRIVER), url, json.dumps(steps)], check=True, timeout=120)


@pytest.fixture
def server(tmp_path):
    env = {**os.environ, "NAPKIN_CACHE": os.environ["NAPKIN_CACHE"],
           "XDG_STATE_HOME": str(tmp_path / "state")}
    return StdioServerParameters(command=sys.executable,
                                 args=["-m", "napkin", "serve", "--port", "0", "--token", "e2e"],
                                 env=env)


async def test_click_and_ask_reach_the_agent(server):
    async with Client(server, read_timeout_seconds=60) as client:
        shown = text(await client.call_tool(
            "napkin_show", {"spec": "kind: pinout\nid: esp\npart: esp32-c3-supermini"}))
        url = re.search(r"link: (\S+)", shown).group(1)
        assert url.endswith("/#e2e")
        drive(url, [{"click": '[data-napkin-id="GPIO9"]'},
                    {"wait": ".nk-info:not([hidden])"},
                    {"ask": "what's special about this one?"}])
        state = text(await client.call_tool("napkin_state", {}))
    assert "- esp/GPIO9: strapping pin: low at reset = download boot" in state
    assert "- selected esp/GPIO9" in state
    assert "- asked: \"what's special about this one?\"" in state


async def test_slider_and_viewer_side_math_errors(server):
    plot = (paths.components_dir() / "plot" / "examples" / "rc-charging.yaml").read_text()
    async with Client(server, read_timeout_seconds=60) as client:
        shown = text(await client.call_tool("napkin_show", {"spec": plot}))
        url = re.search(r"link: (\S+)", shown).group(1)
        # The viewer stays open while the agent reads the slider and shows math.
        driver = subprocess.Popen(["node", str(DRIVER), url, json.dumps([
            {"wait": '[data-block="rc"] .nk-param input'},
            {"slider": ["rc", "tau", 1.0]},
            {"pause": 5000},
        ])])
        try:
            for _ in range(100):
                if "moved rc/tau" in (state := text(await client.call_tool("napkin_state", {}))):
                    break
                await asyncio.sleep(0.1)
            assert "- moved rc/tau: 1ms → 2ms" in state
            bad = text(await client.call_tool(
                "napkin_show", {"spec": "kind: math\nid: m\ntex: \\notacommand x"}))
        finally:
            driver.wait(timeout=60)
    assert "error m: KaTeX parse error: Undefined control sequence: \\notacommand" in bad


async def test_inline_view_in_an_mcp_apps_host(runtime, tmp_path):
    """claude.ai and Claude Desktop render napkin_show inline: a fake host
    loads the ui:// page, and the click and question come back as the host
    protocol says (model context, chat message, app-only tool)."""
    from mcp.client.extension import advertise

    from napkin.mcp_tools import build_mcp
    from napkin.mcpapp import AppView

    view = AppView(paths.renderer_dir(), "http://napkin.test")
    mcp = build_mcp(lambda _: runtime.session, runtime.exporter, app=view)
    apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
    async with Client(mcp, extensions=[apps]) as client:
        shown = await client.call_tool(
            "napkin_show", {"spec": "kind: pinout\nid: esp\npart: esp32-c3-supermini"})
        page = (await client.read_resource("ui://napkin/view.html")).contents[0].text
    (tmp_path / "view.html").write_text(page)
    (tmp_path / "result.json").write_text(json.dumps(shown.model_dump(by_alias=True,
                                                                      mode="json")))
    (tmp_path / "fonts").mkdir()
    for name, data in view._built[1].items():
        (tmp_path / "fonts" / name).write_bytes(data)
    steps = [{"click": '[data-napkin-id="GPIO9"]'}, {"ask": "what's special about this one?"},
             {"screenshot": str(tmp_path / "inline.png")}]
    out = subprocess.run(["node", str(DRIVER.with_name("mcpapp.mjs")), str(tmp_path),
                          json.dumps(steps)], check=True, capture_output=True, text=True,
                         timeout=120)
    report = json.loads(out.stdout)
    assert report["errors"] == []
    methods = [m.get("method") for m in report["log"]]
    assert methods[:2] == ["ui/initialize", "ui/notifications/initialized"]
    assert "ui/notifications/size-changed" in methods
    calls = [m["params"] for m in report["log"] if m.get("method") == "tools/call"]
    assert {"name": "napkin_view_event",
            "arguments": {"event": {"t": "select", "ids": ["esp/GPIO9"]}}} in calls
    (context,) = [m["params"] for m in report["log"]
                  if m.get("method") == "ui/update-model-context"]
    assert "esp/GPIO9: strapping pin" in context["content"][0]["text"]
    (message,) = [m["params"] for m in report["log"] if m.get("method") == "ui/message"]
    assert message["content"][0]["text"].startswith(
        "what's special about this one?\n(selected in napkin: esp/GPIO9: strapping pin")


async def embed(runtime, tmp_path, doc, steps, query="?bg=transparent&pad=0"):
    """The embed page in a stand-in for an Android WebView: `doc` compiled ahead of time and
    handed in, `steps` done (see web/e2e/embed.mjs); returns the driver's report."""
    await runtime.session.show(doc)
    board = tmp_path / "board.json"
    await runtime.exporter.export(runtime.session, "board", "json", str(board))
    out = subprocess.run(["node", str(DRIVER.with_name("embed.mjs")),
                          str(paths.renderer_dir() / "napkin-embed.html"), str(board),
                          json.dumps(steps), query],
                         check=True, capture_output=True, text=True, timeout=120)
    return json.loads(out.stdout)


RC_PLOT = (paths.components_dir() / "plot" / "examples" / "rc-charging.yaml").read_text()


async def test_embed_page_offline_in_an_app(runtime, tmp_path):
    """An Android app shows a board compiled ahead of time in its own copy of
    the renderer: no network, and what the user does reaches the app's
    NapkinHost as viewer messages, the selection already in words. The page
    takes the app's background and reports its height, to be shown inline."""
    steps = [{"click": '[data-napkin-id="GPIO9"]'}, {"slider": ["rc", "tau", 1.0]},
             {"screenshot": str(tmp_path / "embed.png")}]
    report = await embed(runtime, tmp_path, f"```pinout\nid: esp\npart: esp32-c3-supermini\n```\n\n"
                                            f"```plot\n{RC_PLOT}```\n", steps)
    assert report["errors"] == [] and report["requests"] == []  # works offline
    assert report["background"] == "rgba(0, 0, 0, 0)"
    log = report["log"]
    assert log[0] == {"t": "ready"}
    heights = [m["h"] for m in log if m["t"] == "size"]
    assert heights[0] == 0  # empty until the board arrives
    assert heights[-1] > 400 and heights[-1] > heights[1]  # grew with the board and the pin's info
    assert {m["id"]: m["error"] for m in log if m["t"] == "rendered"} == {"esp": None, "rc": None}
    (select,) = [m for m in log if m["t"] == "select"]
    assert select["ids"] == ["esp/GPIO9"] and select["text"].startswith("esp/GPIO9: strapping pin")
    assert {"t": "param", "block": "rc", "name": "tau", "value": 0.002} in log
    assert [i["id"] for i in report["snapshot"]["items"]] == ["esp", "rc"]
    assert report["snapshot"]["selection"] == ["esp/GPIO9"]


async def test_embed_plot_fits_a_webview_that_was_narrow_at_first(runtime, tmp_path):
    """A WebView still laying out can be a few pixels wide when the board
    arrives. The plot fits its view again once it has its width, instead of
    keeping one made for those few pixels (the curves squeezed into a corner)."""
    steps = [{"viewport": [60, 400]}, {"receive": True}, {"viewport": [412, 900]},
             {"measure": '[data-napkin-id="uC"]'}, {"screenshot": str(tmp_path / "narrow-first.png")}]
    report = await embed(runtime, tmp_path, f"```plot\n{RC_PLOT}```\n", steps)
    assert report["errors"] == []
    (fit,) = report["measures"]
    curve, board = fit["el"], fit["board"]
    assert board["w"] > 300
    # u_C runs over the whole range, 0 to 5 ms and 0 to 5 V: all but the room for the tick labels
    assert curve["w"] > 0.8 * board["w"] and curve["h"] > 0.7 * board["h"]


async def test_viewer_questions_arrive_as_channel_messages(tmp_path):
    """Claude Code channel: a question typed in the viewer is pushed to the
    client as notifications/claude/channel, with the selection attached."""
    import websockets

    env = {**os.environ, "NAPKIN_STATE": str(tmp_path / "state")}
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "napkin", "serve", "--port", "0", "--token", "chan",
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)

    async def send(message):
        proc.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
        await proc.stdin.drain()

    async def receive():
        return json.loads(await asyncio.wait_for(proc.stdout.readline(), 30))

    try:
        while not (m := re.search(rb"viewer: (\S+)", await proc.stderr.readline())):
            pass
        port = re.search(r":(\d+)/", m.group(1).decode()).group(1)
        await send({"id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"}}})
        init = await receive()
        assert init["result"]["capabilities"]["experimental"] == {"claude/channel": {}}
        assert "<channel> messages from napkin" in init["result"]["instructions"]
        await send({"method": "notifications/initialized"})
        await send({"id": 2, "method": "tools/call", "params": {
            "name": "napkin_show", "arguments": {"spec": "kind: pinout\nid: esp\n"
                                                         "part: esp32-c3-supermini"}}})
        assert (await receive())["id"] == 2
        async with websockets.connect(f"ws://127.0.0.1:{port}/ws?s=chan") as ws:
            await ws.recv()  # the board
            await ws.send(json.dumps({"t": "select", "ids": ["esp/GPIO9"]}))
            await ws.send(json.dumps({"t": "ask", "text": "why can't I use this pin?"}))
            note = await receive()
    finally:
        proc.terminate()
        await proc.wait()
    assert note["method"] == "notifications/claude/channel"
    assert note["params"]["content"].startswith(
        "why can't I use this pin?\n(selected in napkin: esp/GPIO9: strapping pin")
