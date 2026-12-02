"""tikz: raw TikZ, the escape hatch. Compiled like every static figure; ids
come from `napkin id=` scopes or `\\napkinbegin`."""

from __future__ import annotations

import re
from typing import Any

from ..blocks import SpecError
from ..tex import TexError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

_IDS = re.compile(r"napkin id\s*=\s*\{?([A-Za-z0-9_.:-]+)|\\napkinbegin\{([A-Za-z0-9_.:-]+)\}")


def tikz_ids(source: str) -> list[str]:
    return list(dict.fromkeys(a or b for a, b in _IDS.findall(source)))


class Tikz(Component):
    kind = "tikz"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        ids = tikz_ids(spec["tikz"])
        for name in spec.get("labels", {}):
            if name not in ids:
                raise SpecError(f"no scope with napkin id={name}", f"labels.{name}")
        return spec

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        try:
            svg = await self.static_svg(spec, theme)
        except TexError as e:
            raise SpecError(f"TeX: {e.message}", f"tikz line {e.line - 4}" if e.line and e.line > 4
                            else "tikz") from None
        labels = spec.get("labels", {})
        info = {name: Info(name, labels.get(name, "")) for name in tikz_ids(spec["tikz"])}
        return Rendered(info=info, svg=svg)

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        # Four lines of prelude: TeX error lines map back with an offset of 4.
        prelude = "\n".join([
            tex_color("napkinaccent", theme.accent), tex_color("napkinhelper", theme.helper),
            "".join(tex_color(f"napkinc{i}", c) for i, c in enumerate(theme.palette)),
        ])
        body = spec["tikz"].strip()
        if "\\begin{tikzpicture}" in body:
            return f"{prelude}\n%\n{body}"
        return f"{prelude}\n\\begin{{tikzpicture}}\n{body}\n\\end{{tikzpicture}}"
