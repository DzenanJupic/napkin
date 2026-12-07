"""What every component implements. Components live in `components/<kind>/`
(schema, doc, examples); this is their compile side."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from ..theme import Theme

if TYPE_CHECKING:
    from ..parts import PartLibrary
    from ..tex import TexEngine


@dataclass
class Env:
    tex: TexEngine
    parts: PartLibrary
    # Where a relative path in a spec (pcb `file`) starts; None: this server
    # reads no files (a remote one), so such specs fail with a short error.
    files: Path | None = None


@dataclass
class Info:
    """What the user sees when they click an element, and the agent's one-liner."""

    title: str
    summary: str = ""
    lines: list[str] = field(default_factory=list)
    refs: list[dict[str, str]] = field(default_factory=list)  # {label, url}

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title}
        if self.summary:
            out["summary"] = self.summary
        if self.lines:
            out["lines"] = self.lines
        if self.refs:
            out["refs"] = self.refs
        return out


@dataclass
class Rendered:
    """A block compiled for the viewer: a server-made SVG and/or data the
    browser renders itself, plus click info per element id."""

    info: dict[str, Info] = field(default_factory=dict)
    svg: str | None = None
    data: dict[str, Any] | None = None


class Component:
    kind: ClassVar[str]
    # Set when the browser renders the block itself and may report errors
    # the server cannot see (e.g. KaTeX); napkin_show then waits for the
    # viewer's verdict, or compiles statically if no viewer is connected.
    viewer_validates: ClassVar[bool] = False
    # napkin_show checks the compiled figure for labels that overlap or are crossed
    # by a line (napkin.layout). Off for kinds whose layout isn't the agent's to change.
    layout_checked: ClassVar[bool] = True
    # What moves a label in this kind, appended to a clash warning.
    layout_hint: ClassVar[str] = ""

    def __init__(self, env: Env):
        self.env = env

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Check what the schema cannot and return the canonical spec."""
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        raise NotImplementedError

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        """The static figure: a LaTeX body compiled by `napkin.tex`."""
        raise NotImplementedError

    async def static_svg(self, spec: dict[str, Any], theme: Theme) -> str:
        return await self.env.tex.svg(self.tex(spec, theme))

    async def layout_svg(self, rendered: Rendered, spec: dict[str, Any], theme: Theme) -> str:
        """The compiled figure the layout check reads: the viewer's SVG, or for a
        kind the browser draws, its static figure (the same layout, ticks and labels)."""
        return rendered.svg if rendered.svg is not None else await self.static_svg(spec, theme)

    async def viewer_svg(self, spec: dict[str, Any], theme: Theme) -> str:
        """The figure for the viewer, whose block header shows the title (exports keep it)."""
        return await self.static_svg({k: v for k, v in spec.items() if k != "title"}, theme)

    # Interactive hooks, for components with params or probes.

    def set_param(self, spec: dict[str, Any], name: str, value: float) -> dict[str, Any]:
        raise ValueError(f"{self.kind} has no params")

    def probe(self, spec: dict[str, Any], element: str, x: float) -> str:
        raise ValueError(f"{self.kind} cannot be probed")


def tex_escape(text: str) -> str:
    """Escape plain text for LaTeX."""
    table = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
             "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
             "^": r"\textasciicircum{}", "−": r"\textminus{}"}
    return "".join(table.get(c, c) for c in text)


def tex_text(text: str) -> str:
    """Plain text for LaTeX, with `$…$` spans kept as math (`t$_{su}$`)."""
    parts = text.split("$")
    if len(parts) % 2 == 0:  # an unpaired $ is a dollar sign
        return tex_escape(text)
    return "".join(f"${p}$" if i % 2 else tex_escape(p) for i, p in enumerate(parts))
