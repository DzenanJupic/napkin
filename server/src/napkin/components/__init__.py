"""The component registry. Each kind has `components/<kind>/` (schema, doc,
examples) and a compile side here."""

from __future__ import annotations

from functools import cache

from ..paths import components_dir, docs_dir
from .band import Band
from .base import Component, Env, Info, Rendered
from .blockdiagram import BlockDiagram
from .circuit import Circuit
from .code import Code
from .digital import Kmap, Table
from .field import Field
from .filter import Filter
from .fsm import Fsm
from .geo2d import Geo2d
from .geo3d import Geo3d
from .graph import Graph
from .logic import Logic
from .markov import Markov
from .math import Math
from .numberline import NumberLine
from .pcb import Pcb
from .phasor import Phasor
from .pinout import Pinout
from .plot import Plot
from .sfg import SignalFlowGraph
from .smith import Smith
from .tikz import Tikz
from .timing import Timing
from .transfer import Bode, Nyquist, Pz, Rlocus
from .venn import Venn

COMPONENTS: dict[str, type[Component]] = {
    c.kind: c for c in (Math, Plot, Circuit, Pinout, Tikz, Bode, Nyquist, Pz, Rlocus, Phasor,
                        Table, Kmap, Timing, Logic, Fsm, BlockDiagram, Code, NumberLine,
                        Field, Geo3d, SignalFlowGraph, Filter, Graph, Band, Smith, Pcb,
                        Venn, Markov, Geo2d)}
KINDS = tuple(COMPONENTS)


def doc(kind: str) -> str:
    return (components_dir() / kind / "doc.md").read_text()


@cache
def summary(kind: str) -> str:
    """The doc's heading: `# plot: functions of ...` -> `functions of ...`."""
    return _heading(doc(kind))


def document_doc() -> str:
    return (docs_dir() / "documents.md").read_text()


def document_summary() -> str:
    return _heading(document_doc())


def catalog(kind: str | None, parts: list[str]) -> str:
    """No kind: one line per kind. A kind: its fields and an example (pinout: plus
    the known `parts`). `document`: the document format and themes."""
    if kind is None:
        return "\n".join([*(f"{k}: {summary(k)}" for k in KINDS),
                          f"document: {document_summary()}"])
    if kind == "document":
        return document_doc()
    if kind not in KINDS:
        return f"error: unknown kind `{kind}` (kinds: {', '.join(KINDS)}, or document)"
    text = doc(kind)
    if kind == "pinout":
        text += "\nParts: " + ", ".join(parts) + "\n"
    return text


def _heading(text: str) -> str:
    return text.splitlines()[0].lstrip("# ").split(":", 1)[-1].strip()


__all__ = ["COMPONENTS", "KINDS", "Component", "Env", "Info", "Rendered", "doc", "document_doc",
           "document_summary", "summary"]
