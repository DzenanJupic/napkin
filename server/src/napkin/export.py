"""Exports: a block or the whole board as SVG, PNG, PDF, HTML, JSON or Markdown.

Static formats re-render on the server through the TeX pipeline, so every
interactive block exports at its current values (a slider becomes its value).
PNG rasterizes that SVG with resvg. HTML embeds the renderer and the board,
so it stays interactive offline. JSON is the compiled board as the viewer
protocol's `board` message, for apps that show it in their own copy of the
renderer (the embed page).
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .tex import TexError

if TYPE_CHECKING:
    from .session import Block, Session

FORMATS = ("svg", "png", "pdf", "html", "json", "md")
PNG_DPI = 288.0  # 1 pt -> 4 px: crisp on high-density screens and in print


class ExportError(Exception):
    pass


class Exporter:
    def __init__(self, files_dir: Path, renderer_dir: Path | None = None):
        self.files_dir = files_dir
        self.renderer_dir = renderer_dir

    async def export(self, session: Session, target: str, fmt: str, path: str | None,
                     local: bool = True, figures: bool = False) -> str:
        """Write `target` (a block id or `board`) as `fmt` to `path`, or to the
        files directory, served by URL. `local`: the caller may know server paths.
        `figures`: the board's figures without its prose (a PDF: one cropped page
        per figure, for including in LaTeX)."""
        try:
            if target == "board":
                blocks = session.blocks
                name = "board"
            else:
                block = session.block(target)
                if block is None:
                    known = ", ".join(b.id for b in session.blocks) or "none"
                    return f"error: no block `{target}` (blocks: {known}, or `board`)"
                blocks, name = [block], target
            data = await self.render(session, blocks, fmt,
                                     whole_board=target == "board" and not figures)
        except ExportError as e:
            return f"error: {e}"
        if path:
            out = Path(path).expanduser()
            if out.is_dir():
                out = out / f"{name}.{fmt}"
        else:
            out = self.files_dir / session.token / f"{name}.{fmt}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        if path or not session.url:
            return f"saved: {out}"
        base = session.url.split("#")[0].rstrip("/")
        url = f"url: {base}/files/{session.token}/{out.name}"
        return f"saved: {out}\n{url}" if local else url

    async def render(self, session: Session, blocks: list[Block], fmt: str,
                     whole_board: bool = False) -> bytes:
        if fmt == "md":
            return session.markdown().encode()
        if fmt in ("html", "json"):
            board = self.board(session, blocks if not whole_board else None)
            return (self.html(session, board) if fmt == "html" else json.dumps(board)).encode()
        if not blocks:
            raise ExportError("the board has no blocks")
        if fmt == "pdf":
            return await self.pdf(session, blocks, whole_board)
        svg = await self.svg(session, blocks)
        if fmt == "svg":
            return svg.encode()
        if fmt == "png":
            import resvg_py

            # dvisvgm sizes are in pt; resvg needs an explicit DPI to convert them.
            return bytes(resvg_py.svg_to_bytes(svg_string=svg, dpi=PNG_DPI,
                                               background="#ffffff"))
        raise ExportError(f"unknown format `{fmt}`")

    async def svg(self, session: Session, blocks: list[Block]) -> str:
        bodies = [session.components[b.kind].tex(b.spec, session.theme) for b in blocks]
        results = await session.env.tex.svgs_settled(bodies)
        errors = [f"{b.id}: TeX: {r}" for b, r in zip(blocks, results) if isinstance(r, TexError)]
        if errors:
            raise ExportError("; ".join(errors))
        return results[0] if len(results) == 1 else stack_svgs(results)  # type: ignore[arg-type]

    async def pdf(self, session: Session, blocks: list[Block], whole_board: bool) -> bytes:
        engine = session.env.tex
        out = self.files_dir / session.token / ".pdf-tmp.pdf"
        if whole_board:
            await self.svg(session, blocks)  # names the failing block; cached, so cheap
        try:
            if whole_board:
                await engine.pdf_document(document_latex(session), out)
            else:
                await engine.pdf([session.components[b.kind].tex(b.spec, session.theme)
                                  for b in blocks], out)
        except TexError as e:
            raise ExportError(f"TeX: {e}") from None
        data = out.read_bytes()
        out.unlink()
        return data

    @staticmethod
    def board(session: Session, blocks: list[Block] | None) -> dict[str, Any]:
        """The compiled board, or only `blocks` of it, as a `board` message."""
        board = session.snapshot()
        if blocks is not None:
            ids = {b.id for b in blocks}
            board["items"] = [i for i in board["items"] if i["id"] in ids]
        return board

    def html(self, session: Session, board: dict[str, Any]) -> str:
        """A self-contained page: the renderer, its CSS (fonts inlined) and the
        board. In an app's WebView or a frame it reports to the host like the
        embed page."""
        if self.renderer_dir is None or not (self.renderer_dir / "napkin-standalone.js").is_file():
            raise ExportError("HTML export needs the built renderer (npm run build in web/)")
        script = (self.renderer_dir / "napkin-standalone.js").read_text()
        css = (self.renderer_dir / "napkin.css").read_text()
        title = html.escape(str(session.meta.get("title") or "napkin"))
        # `</` must not appear inside the inline script or JSON.
        payload = json.dumps(board).replace("</", "<\\/")
        script = script.replace("</script", "<\\/script")
        return (
            "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{title}</title><style>{css}\n"
            "body{margin:0 auto;max-width:900px;padding:16px;background:#fff;color:#111}</style>"
            "</head><body><napkin-view id=\"board\"></napkin-view>"
            f"<script>{script}</script>"
            f"<script>Napkin.startEmbed(document.getElementById('board'), {payload});</script>"
            "</body></html>\n"
        )


_DIM = re.compile(r"""<svg\b[^>]*?\bwidth=['"]([\d.]+)pt['"][^>]*?\bheight=['"]([\d.]+)pt['"]""")


def stack_svgs(svgs: list[str], gap: float = 18.0) -> str:
    """Stack SVGs vertically and centred into one; each keeps its coordinates."""
    sizes = []
    for svg in svgs:
        m = _DIM.search(svg)
        if not m:
            raise ExportError("unexpected SVG from dvisvgm")
        sizes.append((float(m.group(1)), float(m.group(2))))
    width = max(w for w, _ in sizes)
    parts, y = [], 0.0
    for svg, (w, h) in zip(svgs, sizes):
        # Nested sizes in user units (= pt of the outer viewBox), not in pt.
        head, rest = svg.strip().split(">", 1)
        head = re.sub(r"""\b(width|height)=(['"])([\d.]+)pt\2""", r"\1='\3'", head)
        x = (width - w) / 2
        parts.append(head.replace("<svg", f"<svg x='{x:.3f}' y='{y:.3f}'", 1) + ">" + rest)
        y += h + gap
    height = max(y - gap, 0)
    return (f"<svg version='1.1' xmlns='http://www.w3.org/2000/svg' "
            f"xmlns:xlink='http://www.w3.org/1999/xlink' width='{width:.3f}pt' "
            f"height='{height:.3f}pt' viewBox='0 0 {width:.3f} {height:.3f}'>\n"
            + "\n".join(parts) + "\n</svg>\n")


def document_latex(session: Session) -> str:
    """The board as a LaTeX document body: prose via pandoc, figures inline."""
    from .session import ProseItem

    parts = []
    title = session.meta.get("title")
    first = next((i for i in session.items if isinstance(i, ProseItem)), None)
    starts_with_title = first is not None and first.text.lstrip().startswith(f"# {title}")
    if title and not starts_with_title:
        parts.append(f"\\section*{{{markdown_to_latex(str(title)).strip()}}}")
    for item in session.items:
        if isinstance(item, ProseItem):
            parts.append(markdown_to_latex(item.text))
        else:
            body = session.components[item.kind].tex(item.spec, session.theme)
            parts.append(f"\\begin{{center}}\n{body}\n\\end{{center}}")
    return "\n\n".join(parts)


def markdown_to_latex(text: str) -> str:
    if shutil.which("pandoc"):
        result = subprocess.run(
            ["pandoc", "--from=markdown+tex_math_dollars", "--to=latex"],
            input=text, capture_output=True, text=True, timeout=30)
        if result.returncode == 0:
            return result.stdout
    # Without pandoc: paragraphs and headings; math passes through unchanged.
    out = []
    for para in re.split(r"\n\s*\n", text.strip()):
        m = re.match(r"^(#{1,3})\s+(.*)$", para)
        if m:
            cmd = ["section", "subsection", "subsubsection"][len(m.group(1)) - 1]
            out.append(f"\\{cmd}*{{{m.group(2)}}}")
        else:
            out.append(para)
    return "\n\n".join(out)
