"""Blocks, documents and the input formats `napkin_show` accepts.

A block is a kind plus a YAML spec with an id. A document is Markdown with
YAML front matter, prose, and blocks as fenced code blocks whose info string is
the kind. `napkin_show` also takes bare YAML: one mapping with `kind`, or a
list of them. See docs/decisions.md, "Block syntax".
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import yaml

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
ELEMENT_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")

_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*([^`\s]*)[^`]*$")


class SpecError(Exception):
    """One error, phrased so an agent can fix the spec in one round."""

    def __init__(self, message: str, path: str | None = None):
        self.message = message
        self.path = path
        super().__init__(f"{path}: {message}" if path else message)


@dataclass
class BlockSource:
    """A block as written, before validation. `where` locates it for errors."""

    kind: str
    spec: dict[str, Any]
    where: str
    error: SpecError | None = None

    @property
    def id(self) -> str | None:
        value = self.spec.get("id")
        return value if isinstance(value, str) else None


@dataclass
class Prose:
    text: str


@dataclass
class Document:
    meta: dict[str, Any] = field(default_factory=dict)
    items: list[BlockSource | Prose] = field(default_factory=list)

    @property
    def blocks(self) -> list[BlockSource]:
        return [item for item in self.items if isinstance(item, BlockSource)]


def looks_like_markdown(text: str, kinds: Iterable[str]) -> bool:
    kinds = set(kinds)
    for line in text.splitlines():
        m = _FENCE.match(line)
        if m and m.group(3) in kinds:
            return True
    return text.lstrip().startswith("---") and "\n---" in text.lstrip()[3:]


def parse_input(text: str, kinds: Iterable[str]) -> Document:
    """Parse what an agent sent: Markdown with fenced blocks, or YAML."""
    kinds = set(kinds)
    if looks_like_markdown(text, kinds):
        return parse_document(text, kinds)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise SpecError(_yaml_message(e)) from None
    items = data if isinstance(data, list) else [data]
    doc = Document()
    for n, item in enumerate(items, 1):
        where = f"block {n}" if len(items) > 1 else "spec"
        doc.items.append(_source_from_mapping(item, where, kinds))
    return doc


def _source_from_mapping(item: Any, where: str, kinds: set[str]) -> BlockSource:
    if not isinstance(item, dict):
        return BlockSource("", {}, where, SpecError(
            "expected a mapping like `kind: plot` plus fields, or Markdown with fenced blocks"))
    spec = dict(item)
    kind = spec.pop("kind", None)
    if kind is None:
        return BlockSource("", spec, where, SpecError(f"missing `kind` (one of {_list(kinds)})"))
    return _checked(BlockSource(str(kind), spec, where), kinds)


def _checked(source: BlockSource, kinds: set[str]) -> BlockSource:
    if source.error:
        return source
    if source.kind not in kinds:
        source.error = SpecError(f"unknown kind `{source.kind}` (one of {_list(kinds)})")
    elif "id" in source.spec and not (
        isinstance(source.spec["id"], str) and ID_RE.match(source.spec["id"])
    ):
        source.error = SpecError("must start with a letter, then letters, digits, `_` or `-`",
                                 "id")
    return source


def parse_document(text: str, kinds: Iterable[str]) -> Document:
    """Split Markdown into front matter, prose and napkin blocks.

    Only fences whose info string names a napkin kind become blocks; other
    code fences stay part of the prose.
    """
    kinds = set(kinds)
    lines = text.splitlines()
    doc = Document()
    start = 0
    if lines and lines[0].strip() == "---":
        for end in range(1, len(lines)):
            if lines[end].strip() in ("---", "..."):
                try:
                    meta = yaml.safe_load("\n".join(lines[1:end])) or {}
                except yaml.YAMLError as e:
                    raise SpecError(_yaml_message(e), "front matter") from None
                if not isinstance(meta, dict):
                    raise SpecError("expected a mapping", "front matter")
                doc.meta = meta
                start = end + 1
                break
    prose: list[str] = []

    def flush() -> None:
        text = "\n".join(prose).strip("\n")
        if text.strip():
            doc.items.append(Prose(text))
        prose.clear()

    i = start
    while i < len(lines):
        m = _FENCE.match(lines[i])
        if not m:
            prose.append(lines[i])
            i += 1
            continue
        fence, info = m.group(2), m.group(3)
        close = re.compile(rf"^ {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}\s*$")
        j = i + 1
        while j < len(lines) and not close.match(lines[j]):
            j += 1
        body = lines[i + 1 : j]
        if info in kinds:
            flush()
            doc.items.append(_source_from_body(info, "\n".join(body), f"line {i + 1}", kinds))
        else:
            prose.extend(lines[i : j + 1])
        i = j + 1
    flush()
    return doc


def _source_from_body(kind: str, body: str, where: str, kinds: set[str]) -> BlockSource:
    try:
        spec = yaml.safe_load(body) if body.strip() else {}
    except yaml.YAMLError as e:
        return BlockSource(kind, {}, where, SpecError(_yaml_message(e)))
    if not isinstance(spec, dict):
        return BlockSource(kind, {}, where, SpecError("block body must be a YAML mapping"))
    if "kind" in spec:
        spec = dict(spec)
        if spec.pop("kind") != kind:
            return BlockSource(kind, spec, where, SpecError(
                "`kind` in the body differs from the fence's info string"))
    return _checked(BlockSource(kind, spec, where), kinds)


def render_document(doc: Document) -> str:
    """Serialize a document back to Markdown (front matter, prose, fenced blocks)."""
    parts: list[str] = []
    if doc.meta:
        parts.append("---\n" + dump_yaml(doc.meta) + "---")
    for item in doc.items:
        if isinstance(item, Prose):
            parts.append(item.text)
        else:
            parts.append(f"```{item.kind}\n{dump_yaml(item.spec)}```")
    return "\n\n".join(parts) + "\n"


class _Dumper(yaml.SafeDumper):
    """YAML as people write it: block style at the top, short leaves inline."""

    def represent(self, data: Any) -> None:
        node = self.represent_data(data)
        if isinstance(node, yaml.MappingNode):
            node.flow_style = False
        self.serialize(node)
        self.represented_objects = {}
        self.object_keeper = []
        self.alias_key = None


def _str_presenter(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _str_presenter)


def dump_yaml(data: Any) -> str:
    return yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                     default_flow_style=None, width=100)


def merge_patch(target: Any, patch: Any) -> Any:
    """RFC 7386 JSON Merge Patch."""
    if not isinstance(patch, dict):
        return patch
    result = dict(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = merge_patch(result.get(key), value)
    return result


def _yaml_message(e: yaml.YAMLError) -> str:
    mark = getattr(e, "problem_mark", None)
    problem = getattr(e, "problem", None) or str(e).splitlines()[0]
    where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
    return f"invalid YAML{where}: {problem}"


def _list(kinds: Iterable[str]) -> str:
    return ", ".join(sorted(kinds))
