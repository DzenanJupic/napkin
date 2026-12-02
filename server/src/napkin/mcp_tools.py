"""The MCP surface: five tools, text in and text out."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from .components import KINDS, doc, document_doc, document_summary, summary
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


def build_mcp(session: Callable[[], Session], exporter: Exporter,
              local_files: bool = False) -> MCPServer:
    """`local_files`: the server runs on the user's machine (stdio), so
    `napkin_show` may open documents by path."""
    kinds = "; ".join(f"{k}: {summary(k)}" for k in KINDS)
    mcp = MCPServer("napkin", instructions=INSTRUCTIONS + kinds)

    @mcp.tool(structured_output=False)
    async def napkin_show(spec: str | None = None, path: str | None = None,
                          clear: bool = False) -> str:
        """Show blocks in the user's napkin viewer.

        `spec` is YAML: one block (`kind: pinout` + its fields, optional `id`)
        or a list of blocks; or Markdown with blocks as fenced code blocks
        whose info string is the kind. A block with an existing id replaces
        it. Markdown with prose is a document and replaces the whole board;
        so does `clear: true`. Instead of `spec`, `path` opens a Markdown
        document from disk (absolute path). Returns the ids shown and errors.
        """
        if (spec is None) == (path is None):
            return "error: give either `spec` or `path`"
        if path is not None:
            if not local_files:
                return "error: this napkin server cannot read files; send the document as `spec`"
            try:
                spec = Path(path).expanduser().read_text()
            except OSError as e:
                return f"error: cannot read {path}: {e.strerror}"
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
        and an example. `document`: the document format and themes."""
        if kind is None:
            return "\n".join([*(f"{k}: {summary(k)}" for k in KINDS),
                              f"document: {document_summary()}"])
        if kind == "document":
            return document_doc()
        if kind not in KINDS:
            return f"error: unknown kind `{kind}` (kinds: {', '.join(KINDS)}, or document)"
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
