"""`napkin`: serve (MCP over stdio + viewer), render a document, check a document."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .app import DEFAULT_PORT, configure_logging, make_runtime, serve
from .export import FORMATS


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

    p_render = sub.add_parser("render", help="render a napkin document to a file")
    p_render.add_argument("input", type=Path)
    p_render.add_argument("-o", "--output", type=Path)
    p_render.add_argument("-f", "--format", choices=FORMATS)

    p_check = sub.add_parser("check", help="validate a napkin document")
    p_check.add_argument("input", type=Path)

    args = parser.parse_args(argv)
    if args.command in (None, "serve"):
        defaults = p_serve.parse_args([]) if args.command is None else args
        asyncio.run(serve(defaults.host, defaults.port, not defaults.no_stdio, defaults.token))
        return 0
    configure_logging()
    if args.command == "render":
        fmt = args.format or (args.output.suffix.lstrip(".") if args.output else "pdf")
        if fmt not in FORMATS:
            parser.error(f"unknown format `{fmt}` (formats: {', '.join(FORMATS)})")
        output = args.output or args.input.with_suffix(f".{fmt}")
        return asyncio.run(_render(args.input, output, fmt))
    return asyncio.run(_check(args.input))


async def _load(path: Path):
    runtime = make_runtime(url="", token="cli")
    result = await runtime.session.show(path.read_text(), clear=True)
    errors = [line for line in result.splitlines() if line.startswith("error")]
    return runtime, errors


async def _render(path: Path, output: Path, fmt: str) -> int:
    runtime, errors = await _load(path)
    for line in errors:
        print(line, file=sys.stderr)
    if errors:
        return 1
    result = await runtime.exporter.export(runtime.session, "board", fmt, str(output))
    print(result)
    return 0 if result.startswith("saved") else 1


async def _check(path: Path) -> int:
    _, errors = await _load(path)
    for line in errors:
        print(line)
    if not errors:
        print("ok")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
