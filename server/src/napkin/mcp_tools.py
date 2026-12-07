"""The MCP surface: five tools, text in and text out."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import mcp_types as types
from mcp.server.apps import Apps, ResourceCsp, client_supports_apps
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import Context, MCPServer

from .auth import KeyAuth
from .claude_code import CHANNEL_INSTRUCTIONS, prompt_context
from .components import KINDS, catalog, summary
from .export import FORMATS, Exporter
from .mcpapp import VIEW_URI, AppView, hide_app_tools, view_meta
from .session import Session

INSTRUCTIONS = """\
napkin shows figures in a viewer beside the chat: formulas, plots with \
sliders, schematics from netlists, board pinouts. Use it when a figure \
explains better than words. Send the smallest spec; napkin_catalog lists the \
kinds and gives each one's fields. The user can click, select and drag in the \
figure: when they say "this", "that pin" or "here", call napkin_state first, \
unless the napkin selection is already attached to their message. You only \
ever get text back, and napkin checks the layout for you: a result warns about \
labels that overlap or are crossed by a line. Fix those with napkin_update; \
never export an image to check a figure.

Kinds: """

Resolve = Callable[[Context], Session]


def _result(text: str, meta: dict[str, Any] | None = None) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], meta=meta)


def query_param(ctx: Context, name: str) -> str | None:
    """A query parameter of the MCP URL the client connected to (HTTP only)."""
    request = ctx.request_context.request
    return request.query_params.get(name) if request is not None else None


def build_mcp(session: Resolve, exporter: Exporter, local_files: bool = False,
              auth: KeyAuth | None = None, app: AppView | None = None,
              channel: bool = False) -> MCPServer:
    """`session` finds the board a request draws on. `local_files`: the server
    runs on the user's machine (stdio), so tools may read and write paths.
    `auth`: a remote server's access control. `app`: the inline view for
    hosts with MCP Apps; napkin_show and napkin_update then render inline.
    `channel`: viewer questions are pushed as Claude Code channel messages."""
    kinds = "; ".join(f"{k}: {summary(k)}" for k in KINDS)
    instructions = INSTRUCTIONS + kinds + (CHANNEL_INSTRUCTIONS if channel else "")
    settings: dict[str, Any] = {}
    if auth is not None:
        settings = {"auth_server_provider": auth, "auth": AuthSettings(
            issuer_url=auth.issuer, resource_server_url=f"{auth.issuer}/mcp",
            client_registration_options=ClientRegistrationOptions(enabled=True),
            revocation_options=RevocationOptions(enabled=True), validate_token_resource=False)}
    apps = Apps() if app is not None and app.available() else None

    def app_view(ctx: Context) -> bool:
        return apps is not None and client_supports_apps(ctx)

    def inline(ctx: Context) -> bool:
        """The host shows the blocks in its chat: an MCP App, or an app that
        embeds boards itself and says so with `?inline=1` on the MCP URL."""
        return app_view(ctx) or query_param(ctx, "inline") == "1"

    def with_view(text: str, ctx: Context, board: Session,
                  ids: list[str] | None) -> types.CallToolResult:
        """The agent's text, plus for an MCP App the blocks `ids` (None: all)."""
        show = app_view(ctx) and (ids is None or bool(ids))
        return _result(text, view_meta(board.view(ids)) if show else None)

    async def napkin_show(ctx: Context, spec: str | None = None, path: str | None = None,
                          clear: bool = False) -> types.CallToolResult:
        """Show blocks in the user's napkin viewer.

        `spec` is YAML: one block (`kind: pinout` + its fields, optional `id`)
        or a list of blocks; or Markdown with blocks as fenced code blocks
        whose info string is the kind. A block with an existing id replaces
        it. Markdown with prose is a document and replaces the whole board;
        so does `clear: true`. Instead of `spec`, `path` opens a Markdown
        document from disk (absolute path). Returns the ids shown, errors,
        and warnings for labels that overlap or are crossed by a line.
        """
        if (spec is None) == (path is None):
            return _result("error: give either `spec` or `path`")
        if path is not None:
            if not local_files:
                return _result("error: this napkin server cannot read files; "
                               "send the document as `spec`")
            try:
                spec = Path(path).expanduser().read_text()
            except OSError as e:
                return _result(f"error: cannot read {path}: {e.strerror}")
        board = session(ctx)
        shown = await board.show(spec, clear, inline=inline(ctx))
        return with_view(shown.text, ctx, board, None if shown.replaced else shown.ids)

    async def napkin_update(ctx: Context, id: str,
                            patch: dict[str, Any] | None) -> types.CallToolResult:
        """Change one block with a JSON merge patch (RFC 7386) on its spec,
        e.g. {"highlight": ["GPIO9"]} or {"params": {"tau": {"value": "2ms"}}}.
        A null field deletes it; a null patch removes the block."""
        board = session(ctx)
        text = await board.update(id, patch)
        return with_view(text, ctx, board, [id] if text.startswith("updated") else [])

    if apps is not None:
        for fn in (napkin_show, napkin_update):
            apps.tool(resource_uri=VIEW_URI, structured_output=False)(fn)

        @apps.tool(resource_uri=VIEW_URI, visibility=["app"], structured_output=False)
        def napkin_view(ctx: Context, ids: list[str] | None = None) -> types.CallToolResult:
            """The inline view fetches blocks to show (all if no ids)."""
            return types.CallToolResult(content=[types.TextContent(type="text", text="ok")],
                                        structured_content={"board": session(ctx).view(ids)})

        @apps.tool(resource_uri=VIEW_URI, visibility=["app"], structured_output=False)
        async def napkin_view_event(ctx: Context, event: dict[str, Any]) -> str:
            """The inline view reports a selection, slider move or probe."""
            if event.get("t") not in ("select", "param", "probe"):
                return "error: unknown event"
            await session(ctx).handle(None, event)
            return "ok"

        apps.add_html_resource(VIEW_URI, app.html(), name="napkin view",
                               csp=ResourceCsp(resource_domains=[app.origin]),
                               prefers_border=False)

    mcp = MCPServer("napkin", instructions=instructions,
                    extensions=[apps] if apps else None,
                    middleware=[hide_app_tools] if apps else None, **settings)
    if apps is None:
        mcp.tool(structured_output=False)(napkin_show)
        mcp.tool(structured_output=False)(napkin_update)

    @mcp.tool(structured_output=False)
    def napkin_state(ctx: Context, hook: bool = False) -> str:
        """What the user selected, clicked, dragged or asked in the viewer
        since the last call, plus the current selection, as short text.
        `hook`: for the Claude Code prompt hook (nothing unless it changed)."""
        if hook:
            return prompt_context(session(ctx).state(quiet=True))
        return session(ctx).state()

    @mcp.tool(structured_output=False)
    def napkin_catalog(ctx: Context, kind: str | None = None) -> str:
        """Without `kind`: one line per block kind. With `kind`: its fields
        and an example. `document`: the document format and themes."""
        return catalog(kind, session(ctx).env.parts.names() if kind == "pinout" else [])

    @mcp.tool(structured_output=False)
    async def napkin_export(ctx: Context, target: str = "board", format: str = "svg",
                            path: str | None = None) -> str:
        """Export a block (by id) or the whole `board` as svg, png, pdf, html
        (self-contained, interactive), json (compiled, for apps that show it
        offline) or md (the document source). Writes to `path` if given, else
        returns a URL. Returns the path or URL."""
        if format not in FORMATS:
            return f"error: unknown format `{format}` (formats: {', '.join(FORMATS)})"
        if path is not None and not local_files:
            return "error: this napkin server cannot write files; leave out `path` to get a URL"
        return await exporter.export(session(ctx), target, format, path, local=local_files)

    return mcp
