"""Pairing a phone or tablet with a board: the viewer link as a QR code.

The viewer's Pair button asks `/api/pair` for the link and its QR code. A
local server also registers itself in the state directory, so `napkin pair`
in a terminal can find it and print the code there.
"""

from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path
from typing import Any

import segno
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Route

from . import paths
from .session import Hub

LOCAL_ONLY = ("This server only listens on this computer. To pair a phone or tablet on "
              "the same network, start it with --host 0.0.0.0.")


def qr_svg(url: str) -> str:
    out = io.BytesIO()
    segno.make(url, error="m").save(out, kind="svg", scale=1, border=2, xmldecl=False,
                                    dark="#111", omitsize=True)
    return out.getvalue().decode()


def qr_text(url: str) -> str:
    out = io.StringIO()
    segno.make(url, error="m").terminal(out, compact=True)
    return out.getvalue()


def pair_routes(hub: Hub, reachable: bool) -> list[BaseRoute]:
    """`reachable`: other devices can reach the link (not a loopback address)."""

    async def pair(request: Request) -> JSONResponse:
        session = hub.get(request.query_params.get("s", ""))
        if session is None or not session.url:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        return JSONResponse({"url": session.url, "qr": qr_svg(session.url),
                             "note": None if reachable else LOCAL_ONLY})

    return [Route("/api/pair", pair)]


# -- the registry of running local servers ---------------------------------------------


def _run_dir() -> Path:
    return paths.state_dir() / "run"


def register(url: str) -> Path:
    """Note this server in the state directory; remove the file on exit."""
    path = _run_dir() / f"{os.getpid()}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pid": os.getpid(), "url": url, "cwd": os.getcwd(),
                                "started": time.time()}))
    return path


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running() -> list[dict[str, Any]]:
    """Running local servers, newest first; stale entries are removed."""
    found = []
    for path in _run_dir().glob("*.json") if _run_dir().is_dir() else []:
        try:
            entry = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if _alive(int(entry.get("pid", 0))):
            found.append(entry)
        else:
            path.unlink(missing_ok=True)
    return sorted(found, key=lambda e: e["started"], reverse=True)


def pick(entries: list[dict[str, Any]], cwd: str) -> dict[str, Any] | None:
    """The server started for this directory (or one above it), else the newest."""
    def depth(entry: dict[str, Any]) -> int:
        here, there = Path(cwd), Path(entry["cwd"])
        return len(there.parts) if here == there or there in here.parents else -1

    best = max(entries, key=depth, default=None)
    if best is not None and depth(best) >= 0:
        return best
    return entries[0] if entries else None
