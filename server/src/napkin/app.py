"""Runtime: one process serves MCP (stdio) and the viewer (HTTP + WebSocket)."""

from __future__ import annotations

import asyncio
import logging
import secrets
import socket
import sys
from dataclasses import dataclass

import anyio
import uvicorn

from . import paths
from .components import Env
from .components.circuit import lcapy_schematic
from .export import Exporter
from .mcp_tools import build_mcp
from .parts import PartLibrary
from .session import Hub, Session
from .tex import TexEngine
from .web import create_app

log = logging.getLogger("napkin")

DEFAULT_PORT = 8765


@dataclass
class Runtime:
    hub: Hub
    exporter: Exporter
    session: Session


def configure_logging(level: int = logging.INFO) -> None:
    # stdout carries MCP messages; everything else goes to stderr.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("napkin: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.WARNING)
    logging.getLogger("napkin").setLevel(level)


def make_env() -> Env:
    return Env(TexEngine(paths.cache_dir() / "tex"), PartLibrary())


def stable_token() -> str:
    """A per-user token that survives restarts, so a paired tablet stays paired."""
    path = paths.state_dir() / "token"
    try:
        token = path.read_text().strip()
        if token:
            return token
    except OSError:
        pass
    token = secrets.token_urlsafe(12)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(token + "\n")
        path.chmod(0o600)
    except OSError:
        log.warning("could not store the session token in %s", path)
    return token


def bind(host: str, port: int, tries: int = 20) -> socket.socket:
    """Bind `port`, or the next free one (several agents may run napkin at once)."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    last: OSError | None = None
    for candidate in range(port, port + tries) if port else [0]:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, candidate))
        except OSError as e:
            sock.close()
            last = e
            continue
        sock.listen(128)
        sock.setblocking(False)
        return sock
    raise OSError(f"no free port from {port}: {last}")


def lan_address() -> str:
    """The address other devices on the LAN reach this machine at."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET: nothing is sent
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def viewer_url(host: str, port: int, token: str) -> str:
    shown = lan_address() if host in ("0.0.0.0", "::") else (
        "localhost" if host in ("127.0.0.1", "::1") else host)
    return f"http://{shown}:{port}/#{token}"


def make_runtime(url: str, token: str, env: Env | None = None) -> Runtime:
    env = env or make_env()
    hub = Hub(env)
    session = hub.create(token, url)
    exporter = Exporter(paths.cache_dir() / "files", paths.renderer_dir())
    return Runtime(hub, exporter, session)


async def _warm_up(env: Env) -> None:
    """Build the TeX format and import Lcapy now, not on the first request."""
    try:
        await asyncio.gather(env.tex.warm_up(), asyncio.to_thread(lcapy_schematic))
    except Exception:  # warm-up is an optimization only
        log.exception("warm-up failed")


async def serve(host: str, port: int, stdio: bool, token: str | None = None) -> None:
    configure_logging()
    if not TexEngine.available():
        log.warning("latex/dvisvgm not found: circuits, pinouts and exports will fail")
    sock = bind(host, port)
    port = sock.getsockname()[1]
    token = token or stable_token()
    url = viewer_url(host, port, token)
    runtime = make_runtime(url, token)
    app = create_app(runtime.hub, paths.viewer_dir(), runtime.exporter.files_dir)
    server = uvicorn.Server(uvicorn.Config(
        app, log_config=None, access_log=False, lifespan="off", ws_max_size=1 << 20))
    log.info("viewer: %s", url)
    async with anyio.create_task_group() as tg:
        tg.start_soon(_warm_up, runtime.session.env)
        if stdio:
            tg.start_soon(server.serve, [sock])
            mcp = build_mcp(lambda: runtime.session, runtime.exporter, local_files=True)
            await mcp.run_stdio_async()
            server.should_exit = True
        else:
            await server.serve([sock])
