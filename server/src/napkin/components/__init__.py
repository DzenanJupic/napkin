"""The component registry. Each kind has `components/<kind>/` (schema, doc,
examples) and a compile side here."""

from __future__ import annotations

from functools import cache

from ..paths import components_dir
from .base import Component, Env, Info, Rendered
from .circuit import Circuit
from .math import Math
from .pinout import Pinout
from .plot import Plot

COMPONENTS: dict[str, type[Component]] = {c.kind: c for c in (Math, Plot, Circuit, Pinout)}
KINDS = tuple(COMPONENTS)


def doc(kind: str) -> str:
    return (components_dir() / kind / "doc.md").read_text()


@cache
def summary(kind: str) -> str:
    """The doc's heading: `# plot: functions of ...` -> `functions of ...`."""
    first = doc(kind).splitlines()[0]
    return first.lstrip("# ").split(":", 1)[-1].strip()


__all__ = ["COMPONENTS", "KINDS", "Component", "Env", "Info", "Rendered", "doc", "summary"]
