"""Runtime. Local: one process serves MCP on stdio and the viewer (HTTP +
WebSocket) for one board. Remote: MCP over streamable HTTP with an access key,
many named boards, and the viewer, all on one port."""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import socket
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import anyio
import uvicorn
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings

from . import paths
from .auth import KeyAuth, load_key
from .boards import Boards, BoardStore, board_routes, load_secret
from .claude_code import run_stdio
from .components import Env
from .components.circuit import lcapy_schematic
from .export import Exporter
from .mcp_tools import build_mcp
from .mcpapp import AppView
from .pairing import pair_routes, register
from .parts import PartLibrary
from .session import Hub, Session
from .tex import TexEngine
from .web import combine, create_app, login_routes

log = logging.getLogger("napkin")

DEFAULT_PORT = 8765
LOOPBACK = ("127.0.0.1", "localhost", "::1")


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


def make_env(files: Path | None = None) -> Env:
    """`files`: where relative paths in specs start; None (remote) reads no files."""
    return Env(TexEngine(paths.cache_dir() / "tex"), PartLibrary(), files)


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
    runtime = make_runtime(url, token, make_env(files=Path.cwd()))
    view = AppView(paths.renderer_dir(), url.split("#")[0])
    app = create_app(runtime.hub, paths.viewer_dir(), runtime.exporter.files_dir,
                     routes=[*view.routes(), *pair_routes(runtime.hub, host not in LOOPBACK)])
    server = uvicorn.Server(uvicorn.Config(
        app, log_config=None, access_log=False, lifespan="off", ws_max_size=1 << 20))
    log.info("viewer: %s", url)
    registration = register(url)
    try:
        await _serve_local(server, sock, runtime, view, stdio)
    finally:
        registration.unlink(missing_ok=True)


async def _serve_local(server: uvicorn.Server, sock: socket.socket, runtime: Runtime,
                       view: AppView, stdio: bool) -> None:
    async with anyio.create_task_group() as tg:
        tg.start_soon(_warm_up, runtime.session.env)
        if stdio:
            tg.start_soon(server.serve, [sock])
            mcp = build_mcp(lambda _: runtime.session, runtime.exporter, local_files=True,
                            app=view, channel=True)
            await run_stdio(mcp, runtime.session)
            server.should_exit = True
        else:
            await server.serve([sock])


def board_name(ctx: Context) -> str | None:
    """`?board=<name>` on the MCP URL the client connected to."""
    request = ctx.request_context.request
    return request.query_params.get("board") if request is not None else None


def transport_security(host: str, public_url: str) -> TransportSecuritySettings:
    """Accept the Host headers this server is reached by (a reverse proxy sends
    the public one); refuse others, against DNS rebinding."""
    public = urlsplit(public_url)
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*", public.netloc, f"{public.hostname}:*"]
    if host not in LOOPBACK:
        hosts.append("*")  # reachable on every interface: the access key guards it
    origins = ["http://127.0.0.1:*", "http://localhost:*", f"{public.scheme}://{public.netloc}"]
    return TransportSecuritySettings(enable_dns_rebinding_protection="*" not in hosts,
                                     allowed_hosts=hosts, allowed_origins=origins)


async def serve_remote(host: str, port: int, public_url: str | None, open_access: bool) -> None:
    configure_logging()
    if open_access and host not in LOOPBACK:
        raise SystemExit("napkin: --open is only allowed on a loopback address")
    sock = bind(host, port)
    port = sock.getsockname()[1]
    public = (public_url or f"http://localhost:{port}").rstrip("/")
    state = paths.state_dir()
    env = make_env()
    hub = Hub(env)
    boards = Boards(hub, load_secret(state / "secret"), public, BoardStore(state / "boards"))
    exporter = Exporter(paths.cache_dir() / "files", paths.renderer_dir())
    auth = None
    if not open_access:
        key, created = load_key(state / "key")
        auth = KeyAuth(key, public, state / "oauth.json")
        if created:
            log.info("access key (shown once; stored in %s): %s", state / "key", key)
        else:
            log.info("access key: from %s", "NAPKIN_KEY" if os.environ.get("NAPKIN_KEY")
                     else state / "key")
    view = AppView(paths.renderer_dir(), public)
    mcp = build_mcp(lambda ctx: boards.get(board_name(ctx)), exporter, auth=auth, app=view)
    mcp_app = mcp.streamable_http_app(host=host,
                                      transport_security=transport_security(host, public))
    viewer_app = create_app(hub, paths.viewer_dir(), exporter.files_dir,
                            routes=[*view.routes(), *pair_routes(hub, reachable=True),
                                    *board_routes(boards, auth),
                                    *(login_routes(auth) if auth else [])])
    server = uvicorn.Server(uvicorn.Config(
        combine(mcp_app, viewer_app), log_config=None, access_log=False, lifespan="on",
        ws_max_size=1 << 20, proxy_headers=True, forwarded_allow_ips="127.0.0.1"))
    log.info("MCP: %s/mcp (add ?board=<name> for another board)", public)
    log.info("viewer of board main: %s", boards.url(boards.token("main")))

    async def restore() -> None:
        n = await boards.restore()
        if n:
            log.info("restored %d saved board(s)", n)

    async with anyio.create_task_group() as tg:
        tg.start_soon(_warm_up, env)
        tg.start_soon(restore)
        await server.serve([sock])
        tg.cancel_scope.cancel()
