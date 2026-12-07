"""Named boards on a shared server, saved so that a restart keeps them.

A remote napkin serves many conversations. Each MCP connection picks a board
with `?board=<name>` on its URL (default `main`); every connection to the same
board draws on it, and its viewers watch it. A board's viewer token is derived
from the server secret, so a paired tablet stays paired across restarts.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
from pathlib import Path
from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Route

from .session import Hub, Session

if TYPE_CHECKING:
    from .auth import KeyAuth

log = logging.getLogger(__name__)

DEFAULT_BOARD = "main"
BOARD_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")


def load_secret(path: Path) -> bytes:
    """The server's own secret (not the access key): created once, kept private."""
    try:
        return bytes.fromhex(path.read_text().strip())
    except (OSError, ValueError):
        pass
    secret = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secret.hex() + "\n")
    return secret


class BoardStore:
    """One napkin document per board token: the live board and a saved script
    are the same format."""

    def __init__(self, directory: Path):
        self.directory = directory

    def save(self, session: Session) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{session.token}.md"
        if not session.items:
            path.unlink(missing_ok=True)
            return
        tmp = path.with_suffix(".tmp")
        tmp.write_text(session.markdown())
        tmp.replace(path)

    def saved(self) -> list[tuple[str, str]]:
        """(token, document) for every saved board."""
        if not self.directory.is_dir():
            return []
        return [(p.stem, p.read_text()) for p in sorted(self.directory.glob("*.md"))]


class Boards:
    def __init__(self, hub: Hub, secret: bytes, base_url: str, store: BoardStore | None = None):
        self.hub = hub
        self.secret = secret
        self.base_url = base_url.rstrip("/")
        self.store = store
        if store:
            hub.on_change = store.save

    def token(self, name: str) -> str:
        digest = hmac.new(self.secret, b"board:" + name.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode()[:16]

    def url(self, token: str) -> str:
        return f"{self.base_url}/#{token}"

    def get(self, name: str | None) -> Session:
        name = name or DEFAULT_BOARD
        if not BOARD_NAME.fullmatch(name):
            raise ValueError(f"bad board name `{name}`: use 1-40 letters, digits, - or _")
        token = self.token(name)
        return self.hub.create(token, self.url(token))

    async def restore(self) -> int:
        """Bring back the saved boards; returns how many."""
        if not self.store:
            return 0
        n = 0
        for token, text in self.store.saved():
            session = self.hub.create(token, self.url(token))
            result = (await session.show(text, clear=True, inline=True)).text
            if "error" in result:
                log.warning("board %s restored with errors: %s", token, result)
            n += 1
        return n


def board_routes(boards: Boards, auth: KeyAuth | None) -> list[BaseRoute]:
    """`GET /api/board?name=<board>`: the board's viewer link, for an app that
    shows the viewer beside its own agent (a bridge to a headless Claude Code).
    With `view=1`, the compiled board instead (the viewer protocol's `board`
    message, plus `url`), or only the blocks `ids=a,b`: for an app that
    shows blocks in its own chat with napkin's embed page. Takes the same
    bearer credentials as MCP."""

    async def board(request: Request) -> JSONResponse:
        if auth is not None:
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or await auth.load_access_token(token) is None:
                return JSONResponse({"error": "send Authorization: Bearer <access key>"},
                                    status_code=401)
        name = request.query_params.get("name") or DEFAULT_BOARD
        try:
            session = boards.get(name)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        if request.query_params.get("view") == "1":
            ids = request.query_params.get("ids")
            return JSONResponse(session.view(ids.split(",") if ids else None))
        return JSONResponse({"board": name, "url": session.url})

    return [Route("/api/board", board)]
