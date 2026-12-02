"""The MCP App: napkin blocks inline in chat hosts that support MCP Apps
(claude.ai, Claude Desktop). One HTML page, the standalone renderer plus its
host adapter (web/renderer/src/mcpapp.ts), served as `ui://napkin/view.html`.

Hosts run the page under a strict CSP that does not allow `data:` fonts, so
the KaTeX fonts the bundle inlines are served from this server instead and
its origin is declared as a resource domain.
"""

from __future__ import annotations

import base64
import hashlib
import re
from functools import cached_property
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from mcp.server.apps import client_supports_apps
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import BaseRoute, Route

VIEW_URI = "ui://napkin/view.html"
META_KEY = "napkin/view"  # in a tool result's `_meta`: what the inline view shows

_FONT = re.compile(r"url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)")

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>napkin</title>
<style>{css}
html,body{{margin:0;background:transparent}}body{{padding:2px}}</style></head>
<body><napkin-view id="board" empty-text="Drawing…"></napkin-view>
<script>{script}</script>
<script>Napkin.startMcpApp(document.getElementById('board'));</script></body></html>
"""


class AppView:
    def __init__(self, renderer_dir: Path, base_url: str):
        self.renderer_dir = renderer_dir
        self.base_url = base_url.rstrip("/")

    def available(self) -> bool:
        return (self.renderer_dir / "napkin-standalone.js").is_file()

    @property
    def origin(self) -> str:
        parts = urlsplit(self.base_url)
        return f"{parts.scheme}://{parts.netloc}"

    @cached_property
    def _built(self) -> tuple[str, dict[str, bytes]]:
        fonts: dict[str, bytes] = {}

        def serve(match: re.Match[str]) -> str:
            data = base64.b64decode(match.group(1))
            name = hashlib.sha256(data).hexdigest()[:16] + ".woff2"
            fonts[name] = data
            return f"url({self.base_url}/fonts/{name})"

        css = _FONT.sub(serve, (self.renderer_dir / "napkin.css").read_text())
        script = (self.renderer_dir / "napkin-standalone.js").read_text()
        page = PAGE.format(css=css, script=script.replace("</script", "<\\/script"))
        return page, fonts

    def html(self) -> str:
        return self._built[0]

    def routes(self) -> list[BaseRoute]:
        async def font(request: Request) -> Response:
            data = self._built[1].get(request.path_params["name"]) if self.available() else None
            if data is None:
                return PlainTextResponse("not found", status_code=404)
            return Response(data, media_type="font/woff2", headers={
                "Cache-Control": "public, max-age=31536000, immutable",
                "Access-Control-Allow-Origin": "*"})

        return [Route("/fonts/{name}", font)]


def view_meta(board: dict[str, Any]) -> dict[str, Any]:
    return {META_KEY: {"board": board}}


async def hide_app_tools(ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
    """Server middleware: clients without MCP Apps would list app-only tools
    as ordinary tools, so they don't see them (napkin keeps five tools)."""
    result = await call_next(ctx)
    if ctx.method != "tools/list" or client_supports_apps(ctx):
        return result
    tools = result.tools if hasattr(result, "tools") else result["tools"]  # type: ignore[union-attr,index]
    kept = [t for t in tools if "model" in _visibility(t)]
    if hasattr(result, "tools"):
        result.tools = kept  # type: ignore[union-attr]
    else:
        result["tools"] = kept  # type: ignore[index]
    return result


def _visibility(tool: Any) -> list[str]:
    meta = (tool.meta if hasattr(tool, "meta") else tool.get("_meta")) or {}
    return (meta.get("ui") or {}).get("visibility") or ["model", "app"]
