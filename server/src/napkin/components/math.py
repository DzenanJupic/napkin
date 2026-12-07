"""math: a LaTeX formula. KaTeX renders it live; LaTeX renders it statically."""

from __future__ import annotations

import re
from typing import Any

from ..blocks import ELEMENT_RE, SpecError
from ..theme import Theme
from .base import Component, Info, Rendered

_HTML_ID = re.compile(r"\\htmlId\s*\{([^{}]*)\}")


def html_ids(tex: str) -> list[str]:
    return list(dict.fromkeys(_HTML_ID.findall(tex)))


class Math(Component):
    kind = "math"
    viewer_validates = True
    layout_checked = False  # one formula: TeX sets it, nothing can cross it

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        tex = spec["tex"].strip()
        if tex.startswith(("$", "\\[")):
            raise SpecError("write the formula without `$` or `\\[` delimiters", "tex")
        depth = 0
        for i, c in enumerate(tex):
            if c == "{" and (i == 0 or tex[i - 1] != "\\"):
                depth += 1
            elif c == "}" and (i == 0 or tex[i - 1] != "\\"):
                depth -= 1
                if depth < 0:
                    raise SpecError(f"unmatched `}}` at character {i + 1}", "tex")
        if depth:
            raise SpecError(f"{depth} unclosed `{{`", "tex")
        ids = html_ids(tex)
        for name in ids:
            if not ELEMENT_RE.match(name):
                raise SpecError(f"\\htmlId name `{name}` may only use letters, digits, _ . : -",
                                "tex")
        for name in spec.get("labels", {}):
            if name not in ids:
                raise SpecError(f"no \\htmlId{{{name}}}{{...}} in tex", f"labels.{name}")
        return {**spec, "tex": tex}

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        labels = spec.get("labels", {})
        info = {name: Info(name, labels.get(name, "")) for name in html_ids(spec["tex"])}
        return Rendered(info=info, data={"tex": spec["tex"]})

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        return f"$\\displaystyle {spec['tex']}$"
