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
