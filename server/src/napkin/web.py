"""HTTP side: the viewer (static PWA), its WebSocket, and exported files."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import BaseRoute, Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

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
