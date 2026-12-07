"""`napkin`: serve (MCP over stdio or HTTP, plus the viewer), render or check a document,
look up the block kinds."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from .app import DEFAULT_PORT, configure_logging, make_env, make_runtime, serve, serve_remote
from .components import catalog
from .export import FORMATS
from .pairing import LOCAL_ONLY, pick, qr_text, running
from .parts import PartLibrary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="napkin", description=__doc__)
    sub = parser.add_subparsers(dest="command")

    p_serve = sub.add_parser("serve", help="MCP server on stdio plus the viewer (default)")
    p_serve.add_argument("--host", default="127.0.0.1",
                         help="viewer address; 0.0.0.0 lets phones and tablets on the LAN in")
    p_serve.add_argument("--port", type=int, default=DEFAULT_PORT,
                         help="viewer port (the next free one is used if taken)")
    p_serve.add_argument("--no-stdio", action="store_true",
                         help="serve the viewer only, without MCP on stdio")
    p_serve.add_argument("--token", help="session token (default: stored per user)")
    p_serve.add_argument("--http", action="store_true",
                         help="remote server: MCP over streamable HTTP at /mcp, guarded by an "
                              "access key (NAPKIN_KEY, else created in the state directory)")
    p_serve.add_argument("--public-url", default=os.environ.get("NAPKIN_PUBLIC_URL"),
                         help="with --http: the URL users reach this server at "
                              "(e.g. https://napkin.example.com behind a reverse proxy; "
                              "default: NAPKIN_PUBLIC_URL)")
    p_serve.add_argument("--open", action="store_true",
                         help="with --http on a loopback address: no access key")

    p_render = sub.add_parser("render", help="render a napkin document to a file")
    p_render.add_argument("input", type=Path)
    p_render.add_argument("-o", "--output", type=Path)
    p_render.add_argument("-f", "--format", choices=FORMATS)
    p_render.add_argument("--figures", action="store_true",
                          help="only the figures, without the prose; a PDF gets one page per "
                               "figure, cropped to it (for \\includegraphics[page=n] in LaTeX)")

    p_check = sub.add_parser("check", help="validate a napkin document and its layout "
                                          "(labels that overlap or are crossed by a line)")
    p_check.add_argument("input", type=Path)

    p_catalog = sub.add_parser("catalog", help="the block kinds, or one kind's fields and example")
    p_catalog.add_argument("kind", nargs="?", help="a kind, or `document` for the document format")

    sub.add_parser("pair", help="show the viewer link of the running local server as a QR code")

    args = parser.parse_args(argv)
    if args.command in (None, "serve"):
        opts = p_serve.parse_args([]) if args.command is None else args
        if opts.http:
            asyncio.run(serve_remote(opts.host, opts.port, opts.public_url, opts.open))
        else:
            asyncio.run(serve(opts.host, opts.port, not opts.no_stdio, opts.token))
        return 0
    if args.command == "pair":
        return _pair()
    if args.command == "catalog":
        text = catalog(args.kind, PartLibrary().names())
        print(text.rstrip("\n"))
        return 1 if text.startswith("error") else 0
    configure_logging()
    if args.command == "render":
        fmt = args.format or (args.output.suffix.lstrip(".") if args.output else "pdf")
        if fmt not in FORMATS:
            parser.error(f"unknown format `{fmt}` (formats: {', '.join(FORMATS)})")
        output = args.output or args.input.with_suffix(f".{fmt}")
        return asyncio.run(_render(args.input, output, fmt, args.figures))
    return asyncio.run(_check(args.input))


async def _load(path: Path):
    """The document on a board: the runtime, its errors and its layout warnings."""
    runtime = make_runtime(url="", token="cli", env=make_env(files=path.resolve().parent))
    lines = (await runtime.session.show(path.read_text(), clear=True)).text.splitlines()
    errors = [line for line in lines if line.startswith("error")]
    warnings = [line for line in lines if line.startswith("warning")]
    return runtime, errors, warnings


async def _render(path: Path, output: Path, fmt: str, figures: bool) -> int:
    runtime, errors, warnings = await _load(path)
    for line in errors + warnings:
        print(line, file=sys.stderr)
    if errors:
        return 1
    result = await runtime.exporter.export(runtime.session, "board", fmt, str(output),
                                           figures=figures)
    print(result)
    return 0 if result.startswith("saved") else 1


async def _check(path: Path) -> int:
    _, errors, warnings = await _load(path)
    for line in errors + warnings:
        print(line)
    if not errors:
        print("ok")
    return 1 if errors else 0


def _pair() -> int:
    entry = pick(running(), os.getcwd())
    if entry is None:
        print("no napkin server is running here; it starts with your agent "
              "(or: napkin serve --no-stdio)", file=sys.stderr)
        return 1
    print(qr_text(entry["url"]))
    print(entry["url"])
    if "://localhost:" in entry["url"]:
        print(f"note: {LOCAL_ONLY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
