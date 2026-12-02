"""HTTP side: the viewer (static PWA), its WebSocket, exported files, and on a
remote server the login page and the MCP endpoint."""

from __future__ import annotations

import asyncio
import html
import json
import logging
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import BaseRoute, Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket, WebSocketDisconnect

from .auth import KeyAuth
from .session import Hub

log = logging.getLogger(__name__)

MAX_MESSAGE = 64 * 1024


class WsViewer:
    def __init__(self, ws: WebSocket):
        self.ws = ws
        self._lock = asyncio.Lock()

    async def send(self, message: dict[str, Any]) -> None:
        async with self._lock:
            await self.ws.send_text(json.dumps(message, separators=(",", ":")))


def create_app(hub: Hub, viewer_dir: Path, files_dir: Path | None = None,
               routes: list[BaseRoute] | None = None) -> Starlette:
    async def ws_endpoint(ws: WebSocket) -> None:
        session = hub.get(ws.query_params.get("s", ""))
        if session is None:
            await ws.close(code=4404, reason="unknown session")
            return
        await ws.accept()
        viewer = WsViewer(ws)
        await session.attach(viewer)
        try:
            while True:
                text = await ws.receive_text()
                if len(text) > MAX_MESSAGE:
                    continue
                try:
                    message = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(message, dict):
                    await session.handle(viewer, message)
        except WebSocketDisconnect:
            pass
        finally:
            session.detach(viewer)

    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "sessions": len(hub.sessions)})

    async def exported(request: Request) -> FileResponse | PlainTextResponse:
        token, name = request.path_params["token"], request.path_params["name"]
        if files_dir is None or hub.get(token) is None or "/" in name or name.startswith("."):
            return PlainTextResponse("not found", status_code=404)
        path = files_dir / token / name
        if not path.is_file():
            return PlainTextResponse("not found", status_code=404)
        return FileResponse(path)

    async def not_built(_: Request) -> HTMLResponse:
        return HTMLResponse(
            "<h1>napkin</h1><p>The viewer is not built. Run <code>npm ci && npm run build</code>"
            " in <code>web/</code>, then reload.</p>", status_code=503)

    all_routes: list[BaseRoute] = [
        WebSocketRoute("/ws", ws_endpoint),
        Route("/healthz", health),
        Route("/files/{token}/{name}", exported),
        *(routes or []),
    ]
    if (viewer_dir / "index.html").is_file():
        all_routes.append(Mount("/", StaticFiles(directory=viewer_dir, html=True)))
    else:
        all_routes.append(Route("/", not_built))
    return Starlette(routes=all_routes)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>napkin</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:26rem;margin:12vh auto;padding:0 16px;
color:#1f2a30}}input,button{{font:inherit;padding:.5rem .7rem;border-radius:6px}}
input{{width:100%;box-sizing:border-box;border:1px solid #9aa5ab;margin:.5rem 0}}
button{{border:0;background:#1f2a30;color:#fff;cursor:pointer}}.error{{color:#9b1c1c}}</style>
</head><body><h1>napkin</h1>{body}</body></html>"""


def login_routes(auth: KeyAuth) -> list[BaseRoute]:
    """The page an OAuth client (a claude.ai connector) sends the user to."""

    def page(body: str, status: int = 200) -> HTMLResponse:
        return HTMLResponse(PAGE.format(body=body), status_code=status)

    def form(request: str, client: str, error: str = "") -> HTMLResponse:
        note = f'<p class="error">{error}</p>' if error else ""
        return page(
            f"<p>Allow <b>{html.escape(client)}</b> to draw on this napkin server?</p>{note}"
            f'<form method="post"><input type="hidden" name="request" '
            f'value="{html.escape(request)}"><label>Access key<input name="key" '
            f'type="password" autocomplete="current-password" autofocus required></label>'
            f"<button>Allow</button></form>", 401 if error else 200)

    async def show(request: Request) -> HTMLResponse:
        login = auth.login(request.query_params.get("request", ""))
        if login is None:
            return page("<p>This login link has expired. Start again from your app.</p>", 400)
        return form(request.query_params["request"], login.client_name)

    async def submit(request: Request) -> Response:
        data = await request.form()
        login_id, key = str(data.get("request", "")), str(data.get("key", ""))
        login = auth.login(login_id)
        if login is None:
            return page("<p>This login link has expired. Start again from your app.</p>", 400)
        target = await auth.approve(login_id, key)
        if target is None:
            return form(login_id, login.client_name, "That is not the access key.")
        return RedirectResponse(target, status_code=302)

    return [Route("/login", show, methods=["GET"]), Route("/login", submit, methods=["POST"])]


def combine(mcp_app: Starlette, viewer_app: ASGIApp) -> ASGIApp:
    """One server: the MCP app's routes (endpoint, OAuth) and lifespan, and the
    viewer app for everything else."""
    paths = {route.path for route in mcp_app.routes if isinstance(route, Route)}

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or (scope["type"] == "http" and scope["path"] in paths):
            await mcp_app(scope, receive, send)
        else:
            await viewer_app(scope, receive, send)

    return app
