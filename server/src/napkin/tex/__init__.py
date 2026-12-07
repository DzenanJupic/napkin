"""LaTeX -> DVI -> dvisvgm, with semantic ids, a preloaded format and a cache.

Each figure body becomes one page of a `standalone` document and one SVG.
`napkin.sty` turns `\\napkinbegin{id}...\\napkinend` into
`<g data-napkin-id="id">` groups via `dvisvgm:raw` specials. The preamble is
dumped into a format once (mylatexformat), which brings a warm circuitikz
compile down to ~0.2 s. Results are cached on disk by content hash.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .glyphs import Atlas, atlas_body

log = logging.getLogger(__name__)

STY_DIR = Path(__file__).parent
# Bump when the post-processing changes, so cached SVGs are rebuilt.
PIPELINE_VERSION = "2"


class TexError(Exception):
    """A figure failed to compile. `line` is 1-based within the figure body."""

    def __init__(self, message: str, line: int | None = None):
        self.message = message
        self.line = line
        super().__init__(message if line is None else f"{message} (line {line})")


@dataclass(frozen=True)
class _Mode:
    name: str
    engine: str  # latex (DVI for dvisvgm) | pdflatex

    def preamble(self) -> str:
        return _PREAMBLES[self.name]


_FIGURES = "\\documentclass[multi=napkinfig,border=0pt]{standalone}\n"
_PREAMBLES = {
    # One figure per page; dvisvgm turns each page into an SVG.
    "svg": _FIGURES + "\\usepackage[svg]{napkin}\n",
    "pdf": _FIGURES + "\\usepackage[pdf]{napkin}\n",
    # A whole document: prose (from pandoc) with figures inline.
    "doc": (
        "\\documentclass[11pt]{article}\n"
        "\\usepackage[a4paper,margin=2.5cm]{geometry}\n"
        "\\usepackage[T1]{fontenc}\n"
        "\\usepackage{lmodern,booktabs,longtable,graphicx}\n"
        "\\usepackage[pdf]{napkin}\n"
        "\\usepackage[hidelinks]{hyperref}\n"
        "\\providecommand{\\tightlist}{\\setlength{\\itemsep}{0pt}\\setlength{\\parskip}{0pt}}\n"
        "\\setlength{\\parindent}{0pt}\\setlength{\\parskip}{0.6em}\n"
        "\\setcounter{secnumdepth}{0}\n"
    ),
}

SVG = _Mode("svg", "latex")
PDF = _Mode("pdf", "pdflatex")
DOC = _Mode("doc", "pdflatex")


def _tex_env(*extra: Path) -> dict[str, str]:
    env = dict(os.environ)
    paths = [str(STY_DIR), *map(str, extra)]
    env["TEXINPUTS"] = os.pathsep.join(paths) + os.pathsep  # trailing sep keeps defaults
    # Raw TikZ blocks are TeX from an agent: read and write only inside the job
    # directory (kpathsea "paranoid"); shell escape stays off (TeX Live default).
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    return env


class TexEngine:
    def __init__(self, cache_dir: Path, jobs: int | None = None):
        self.cache_dir = cache_dir
        self.fmt_dir = cache_dir / "fmt"
        self.svg_dir = cache_dir / "svg"
        self._formats: dict[str, str | None] = {}
        self._format_lock = asyncio.Lock()
        self._jobs = asyncio.Semaphore(jobs or os.cpu_count() or 2)
        self._version_key = self._compute_version_key()
        self._atlas: Atlas | None = None
        self._atlas_lock = asyncio.Lock()

    @staticmethod
    def available() -> bool:
        return all(shutil.which(tool) for tool in ("latex", "dvisvgm"))

    def _compute_version_key(self) -> str:
        sty = (STY_DIR / "napkin.sty").read_bytes()
        try:
            tex = subprocess.run(["latex", "--version"], capture_output=True, text=True).stdout
        except OSError:
            tex = ""
        version = tex.splitlines()[0] if tex else ""
        return hashlib.sha256(sty + version.encode() + PIPELINE_VERSION.encode()).hexdigest()[:12]

    # -- formats ---------------------------------------------------------------

    async def _format(self, mode: _Mode) -> str | None:
        """Name of the preloaded format for `mode`, building it on first use.

        Returns None if the format cannot be built; compiles then load the
        full preamble every time (slower, same output).
        """
        async with self._format_lock:
            if mode.name in self._formats:
                return self._formats[mode.name]
            name = f"napkin-{mode.name}-{self._version_key}"
            if not (self.fmt_dir / f"{name}.fmt").exists():
                self.fmt_dir.mkdir(parents=True, exist_ok=True)
                (self.fmt_dir / f"{name}.tex").write_text(
                    mode.preamble() + "\\begin{document}\n\\end{document}\n"
                )
                proc = await asyncio.create_subprocess_exec(
                    mode.engine, "-ini", f"-jobname={name}", "-interaction=nonstopmode",
                    f"&{mode.engine}", "mylatexformat.ltx", f"{name}.tex",
                    cwd=self.fmt_dir, env=_tex_env(), stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                await proc.communicate()
                if not (self.fmt_dir / f"{name}.fmt").exists():
                    log.warning("could not build TeX format %s; compiling without it", name)
                    self._formats[mode.name] = None
                    return None
            self._formats[mode.name] = name
            return name

    async def warm_up(self) -> None:
        await self._format(SVG)

    async def atlas(self) -> Atlas:
        """Which characters the glyphs of a compiled figure are: an atlas of the
        fonts, compiled on first use and cached like any figure."""
        async with self._atlas_lock:
            if self._atlas is None:
                try:
                    self._atlas = Atlas.from_svg(await self.svg(atlas_body()))
                except TexError as e:
                    log.warning("could not compile the glyph atlas: %s", e)
                    self._atlas = Atlas({})
            return self._atlas

    # -- compiling -------------------------------------------------------------

    async def svg(self, body: str) -> str:
        return (await self.svgs([body]))[0]

    async def svgs(self, bodies: list[str]) -> list[str]:
        """Compile figure bodies to SVG strings. Raises TexError for the first failure.

        Use `svgs_settled` to get per-figure results instead.
        """
        results = await self.svgs_settled(bodies)
        for result in results:
            if isinstance(result, TexError):
                raise result
        return results  # type: ignore[return-value]

    async def svgs_settled(self, bodies: list[str]) -> list[str | TexError]:
        """Compile figure bodies; each result is an SVG string or a TexError."""
        results: list[str | TexError | None] = [None] * len(bodies)
        keys = [self._key(body) for body in bodies]
        todo: list[int] = []
        for i, key in enumerate(keys):
            cached = self.svg_dir / f"{key}.svg"
            if cached.exists():
                results[i] = cached.read_text()
            else:
                todo.append(i)
        if todo:
            try:
                svgs = await self._compile_svg([bodies[i] for i in todo])
                compiled: list[str | TexError] = list(svgs)
            except TexError as error:
                if len(todo) == 1:
                    compiled = [error]
                else:  # isolate the failing figure(s)
                    compiled = list(await asyncio.gather(
                        *(self._compile_one_settled(bodies[i]) for i in todo)))
            for i, result in zip(todo, compiled):
                if isinstance(result, str):
                    result = _postprocess(result, "n" + keys[i][:8])
                    self.svg_dir.mkdir(parents=True, exist_ok=True)
                    (self.svg_dir / f"{keys[i]}.svg").write_text(result)
                results[i] = result
        return results  # type: ignore[return-value]

    async def _compile_one_settled(self, body: str) -> str | TexError:
        try:
            return (await self._compile_svg([body]))[0]
        except TexError as e:
            return e

    def _key(self, body: str) -> str:
        return hashlib.sha256(f"{self._version_key}\n{body}".encode()).hexdigest()

    async def _compile_svg(self, bodies: list[str]) -> list[str]:
        async with self._jobs:
            fmt = await self._format(SVG)
            with tempfile.TemporaryDirectory(prefix="napkin-") as tmp:
                work = Path(tmp)
                offsets = self._write_job(work / "job.tex", SVG, fmt, bodies)
                await self._run_tex(work, SVG, fmt, offsets)
                await _run(
                    ["dvisvgm", "--no-fonts", "--exact-bbox", "--bbox=2pt", "--precision=3",
                     "--page=1-", "--output=page-%p", "job.dvi"],
                    work,
                    "dvisvgm",
                )
                pages = sorted(work.glob("page-*.svg"), key=lambda p: int(p.stem.split("-")[1]))
                if len(pages) != len(bodies):
                    raise TexError(f"expected {len(bodies)} figure(s), got {len(pages)} page(s)")
                return [page.read_text() for page in pages]

    async def pdf(self, bodies: list[str], out: Path) -> Path:
        """Compile figures into one PDF, one page per figure."""
        async with self._jobs:
            fmt = await self._format(PDF)
            with tempfile.TemporaryDirectory(prefix="napkin-") as tmp:
                work = Path(tmp)
                offsets = self._write_job(work / "job.tex", PDF, fmt, bodies)
                await self._run_tex(work, PDF, fmt, offsets)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(work / "job.pdf", out)
        return out

    async def pdf_document(self, body: str, out: Path) -> Path:
        """Compile a document body (prose and figures) into a PDF."""
        async with self._jobs:
            fmt = await self._format(DOC)
            with tempfile.TemporaryDirectory(prefix="napkin-") as tmp:
                work = Path(tmp)
                head = ([f"%&{fmt}"] if fmt else []) + DOC.preamble().splitlines()
                head.append("\\begin{document}")
                (work / "job.tex").write_text("\n".join([*head, body, "\\end{document}"]) + "\n")
                await self._run_tex(work, DOC, fmt, [len(head) + 1])
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(work / "job.pdf", out)
        return out

    def _write_job(self, path: Path, mode: _Mode, fmt: str | None, bodies: list[str]) -> list[int]:
        """Write the job file; return the job line number where each body starts."""
        lines = [f"%&{fmt}"] if fmt else []
        lines += mode.preamble().splitlines()
        lines.append("\\begin{document}")
        offsets = []
        for body in bodies:
            lines.append("\\begin{napkinfig}%")
            offsets.append(len(lines) + 1)
            lines.extend(body.splitlines())
            lines.append("\\end{napkinfig}%")
        lines.append("\\end{document}")
        path.write_text("\n".join(lines) + "\n")
        return offsets

    async def _run_tex(self, work: Path, mode: _Mode, fmt: str | None, offsets: list[int]) -> None:
        args = [mode.engine, "-interaction=nonstopmode", "-halt-on-error"]
        if fmt:
            args.append(f"-fmt={fmt}")
        env = _tex_env()
        env["TEXFORMATS"] = str(self.fmt_dir) + os.pathsep
        proc = await asyncio.create_subprocess_exec(
            *args, "job.tex", cwd=work, env=env,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        if proc.returncode != 0:
            log_file = work / "job.log"
            log_text = log_file.read_text(errors="replace") if log_file.exists() else ""
            raise _tex_error(log_text, offsets)


async def _run(args: list[str], cwd: Path, what: str) -> None:
    proc = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await proc.communicate()
    if proc.returncode != 0:
        raise TexError(f"{what} failed: {out.decode(errors='replace').strip()[-300:]}")


_LINE_RE = re.compile(r"^l\.(\d+) ?(.*)$", re.MULTILINE)


def _tex_error(log_text: str, offsets: list[int]) -> TexError:
    """Turn a TeX log into one short message with a line in the figure body."""
    lines = log_text.splitlines()
    message = "TeX failed"
    for i, line in enumerate(lines):
        if line.startswith("! "):
            message = line[2:].strip().rstrip(".")
            # Undefined control sequence: the culprit ends the next context line.
            if "Undefined control sequence" in message:
                for follow in lines[i + 1 : i + 4]:
                    m = re.search(r"(\\[A-Za-z@]+)\s*$", follow)
                    if m:
                        message += f" `{m.group(1)}`"
                        break
            break
    line_no = None
    m = _LINE_RE.search(log_text)
    if m:
        job_line = int(m.group(1))
        starts = [o for o in offsets if o <= job_line]
        if starts:
            line_no = job_line - starts[-1] + 1
    return TexError(message, line_no)


_XML_HEAD = re.compile(r"<\?xml[^>]*\?>\s*|<!--.*?-->\s*", re.DOTALL)
_ID = re.compile(r"""(?<![\w-])id=(['"])([^'"]+)\1""")
_HREF = re.compile(r"""(?<![\w-])(xlink:href|href)=(['"])#([^'"]+)\2""")
_URL = re.compile(r"url\(#([^)]+)\)")
_DEFS = re.compile(r"(<defs>\n)(.*?)(</defs>)", re.DOTALL)
_GLYPH = re.compile(r"""<path id=(['"])g(\d+)-(\d+)\1""")


def _postprocess(svg: str, prefix: str) -> str:
    """Strip the XML prolog, sort the glyphs, and make ids unique so SVGs can share a page."""
    svg = _XML_HEAD.sub("", svg)
    svg = _DEFS.sub(_sort_glyphs, svg, count=1)
    svg = _ID.sub(lambda m: f"id={m.group(1)}{prefix}-{m.group(2)}{m.group(1)}", svg)
    svg = _HREF.sub(lambda m: f"{m.group(1)}={m.group(2)}#{prefix}-{m.group(3)}{m.group(2)}", svg)
    svg = _URL.sub(lambda m: f"url(#{prefix}-{m.group(1)})", svg)
    return svg.strip() + "\n"


def _sort_glyphs(defs: re.Match) -> str:
    """dvisvgm writes the glyph outlines font by font, in an order that differs between its
    builds: sorted by font and character, the same figure is the same SVG everywhere.
    Other definitions keep their places."""
    lines = defs.group(2).splitlines(keepends=True)
    glyphs = {i: (int(m.group(2)), int(m.group(3)), line)
              for i, line in enumerate(lines) if (m := _GLYPH.match(line))}
    for i, (*_, line) in zip(glyphs, sorted(glyphs.values())):
        lines[i] = line
    return defs.group(1) + "".join(lines) + defs.group(3)
