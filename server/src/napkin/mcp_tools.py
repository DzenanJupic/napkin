"""The MCP surface: five tools, text in and text out."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer

from .components import KINDS, doc, summary
from .export import FORMATS, Exporter
from .session import Session

INSTRUCTIONS = """\
napkin shows figures in a viewer beside the chat: formulas, plots with \
sliders, schematics from netlists, board pinouts. Use it when a figure \
explains better than words. Send the smallest spec; napkin_catalog lists the \
kinds and gives each one's fields. The user can click, select and drag in the \
figure: when they say "this", "that pin" or "here", call napkin_state first. \
You only ever get text back.

Kinds: """


def build_mcp(session: Callable[[], Session], exporter: Exporter) -> MCPServer:
    kinds = "; ".join(f"{k}: {summary(k)}" for k in KINDS)
    mcp = MCPServer("napkin", instructions=INSTRUCTIONS + kinds)

    @mcp.tool(structured_output=False)
    async def napkin_show(spec: str, clear: bool = False) -> str:
        """Show blocks in the user's napkin viewer.

        `spec` is YAML: one block (`kind: pinout` + its fields, optional `id`)
        or a list of blocks; or Markdown with blocks as fenced code blocks
        whose info string is the kind. A block with an existing id replaces
        it. Markdown with prose is a document and replaces the whole board;
        so does `clear: true`. Returns the ids shown and any errors.
        """
        return await session().show(spec, clear)

    @mcp.tool(structured_output=False)
    async def napkin_update(id: str, patch: dict[str, Any] | None) -> str:
        """Change one block with a JSON merge patch (RFC 7386) on its spec,
        e.g. {"highlight": ["GPIO9"]} or {"params": {"tau": {"value": "2ms"}}}.
        A null field deletes it; a null patch removes the block."""
        return await session().update(id, patch)

    @mcp.tool(structured_output=False)
    def napkin_state() -> str:
        """What the user selected, clicked, dragged or asked in the viewer
        since the last call, plus the current selection, as short text."""
        return session().state()

    @mcp.tool(structured_output=False)
    def napkin_catalog(kind: str | None = None) -> str:
        """Without `kind`: one line per block kind. With `kind`: its fields
        and an example."""
        if kind is None:
            return "\n".join(f"{k}: {summary(k)}" for k in KINDS)
        if kind not in KINDS:
            return f"error: unknown kind `{kind}` (kinds: {', '.join(KINDS)})"
        text = doc(kind)
        if kind == "pinout":
            text += "\nParts: " + ", ".join(session().env.parts.names()) + "\n"
        return text

    @mcp.tool(structured_output=False)
    async def napkin_export(target: str = "board", format: str = "svg",
                            path: str | None = None) -> str:
        """Export a block (by id) or the whole `board` as svg, png, pdf, html
        (self-contained, interactive) or md (the document source). Writes to
        `path` if given, else returns a URL. Returns the path or URL."""
        if format not in FORMATS:
            return f"error: unknown format `{format}` (formats: {', '.join(FORMATS)})"
        return await exporter.export(session(), target, format, path)

    return mcp
