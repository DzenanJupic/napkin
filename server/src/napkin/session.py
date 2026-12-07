"""A session: the board (a live document), its viewers and the user's events.

The board is the same thing a saved script is: front matter, prose and
blocks. Viewers connect over WebSocket (docs/protocol.md). What the user does
there becomes short text for the agent (`napkin_state`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import layout, schema
from .blocks import (
    BlockSource,
    Document,
    Prose,
    SpecError,
    merge_patch,
    parse_input,
    render_document,
)
from .components import COMPONENTS, KINDS, Component, Env, Rendered
from .tex import TexError
from .theme import Theme

log = logging.getLogger(__name__)

ACK_TIMEOUT = 1.5  # s to wait for viewers to confirm what they rendered
MAX_EVENTS = 40


class Viewer(Protocol):
    async def send(self, message: dict[str, Any]) -> None: ...


@dataclass
class Block:
    kind: str
    id: str
    spec: dict[str, Any]  # canonical, without `id`
    rendered: Rendered
    rev: int

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "kind": self.kind, "rev": self.rev,
                               "info": {k: v.to_json() for k, v in self.rendered.info.items()}}
        if self.rendered.svg is not None:
            out["svg"] = self.rendered.svg
        if self.rendered.data is not None:
            out["data"] = self.rendered.data
        if "title" in self.spec:
            out["title"] = self.spec["title"]
        return out


@dataclass
class ProseItem:
    id: str
    text: str

    def payload(self) -> dict[str, Any]:
        return {"id": self.id, "kind": "prose", "text": self.text}


Item = Block | ProseItem


@dataclass
class Event:
    text: str
    key: tuple[Any, ...] | None = None  # consecutive events with one key coalesce
    first: str | None = None  # for coalesced changes: the value before the first


@dataclass
class Shown:
    """What `Session.show` did: the agent's text, the blocks shown, and
    whether the whole board was replaced (a document)."""

    text: str
    ids: list[str]
    replaced: bool


@dataclass
class Session:
    token: str
    env: Env
    url: str | None = None
    theme: Theme = field(default_factory=Theme)
    meta: dict[str, Any] = field(default_factory=dict)
    items: list[Item] = field(default_factory=list)
    viewers: set[Viewer] = field(default_factory=set)
    selection: list[str] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    on_change: Callable[[Session], None] | None = None  # the board changed (to save it)
    on_ask: Callable[[str], Awaitable[None]] | None = None  # a question typed in a viewer

    def __post_init__(self) -> None:
        self.components: dict[str, Component] = {k: c(self.env) for k, c in COMPONENTS.items()}
        self._lock = asyncio.Lock()
        self._acks: dict[tuple[str, int], asyncio.Future[str | None]] = {}
        self._rev = 0
        self._prose_n = 0
        self._reported: list[str] = []  # the selection as napkin_state last reported it

    # -- board ---------------------------------------------------------------------

    def block(self, block_id: str) -> Block | None:
        return next((b for b in self.items if isinstance(b, Block) and b.id == block_id), None)

    @property
    def blocks(self) -> list[Block]:
        return [b for b in self.items if isinstance(b, Block)]

    def document(self) -> Document:
        doc = Document(meta=dict(self.meta))
        for item in self.items:
            if isinstance(item, ProseItem):
                doc.items.append(Prose(item.text))
            else:
                doc.items.append(BlockSource(item.kind, {"id": item.id, **item.spec}, item.id))
        return doc

    def markdown(self) -> str:
        return render_document(self.document())

    def snapshot(self) -> dict[str, Any]:
        return {"t": "board", "theme": self.theme.to_json(),
                "items": [item.payload() for item in self.items],
                "selection": self.selection}

    def view(self, ids: list[str] | None = None) -> dict[str, Any]:
        """A board snapshot for an inline view: all items, or the blocks `ids`."""
        board = self.snapshot()
        if ids is not None:
            wanted = set(ids)
            board["items"] = [i for i in board["items"] if i["id"] in wanted]
        board["url"] = self.url
        return board

    def _next_rev(self) -> int:
        self._rev += 1
        return self._rev

    def _auto_id(self, kind: str, taken: set[str]) -> str:
        n = 1
        while f"{kind}{n}" in taken:
            n += 1
        return f"{kind}{n}"

    async def build(self, source: BlockSource, block_id: str, theme: Theme) -> Block:
        """Validate, normalize and render one block. Raises SpecError."""
        if source.error:
            raise source.error
        spec = {k: v for k, v in source.spec.items() if k != "id"}
        schema.validate(source.kind, {"id": block_id, **spec})
        component = self.components[source.kind]
        spec = component.normalize(spec)
        try:
            rendered = await component.render(spec, theme)
        except TexError as e:
            raise SpecError(f"TeX: {e}") from None
        return Block(source.kind, block_id, spec, rendered, self._next_rev())

    async def _build_settled(self, source: BlockSource, block_id: str,
                             theme: Theme) -> Block | SpecError:
        try:
            return await self.build(source, block_id, theme)
        except SpecError as e:
            return e
        except Exception as e:  # a bug, not the agent's fault: say so briefly
            log.exception("rendering %s failed", block_id)
            return SpecError(f"internal error ({type(e).__name__}: {e}); please report")

    # -- agent operations ------------------------------------------------------------

    async def show(self, text: str, clear: bool = False, inline: bool = False) -> Shown:
        """Add blocks, or replace the board with a document. `inline`: the
        caller's chat shows the blocks itself (MCP Apps), so no viewer is needed."""
        try:
            doc = parse_input(text, KINDS)
        except SpecError as e:
            return Shown(f"error: {e}", [], False)
        is_document = bool(doc.meta) or any(isinstance(i, Prose) for i in doc.items)
        theme = self.theme
        if is_document:
            try:
                theme = Theme.from_meta(doc.meta)
            except SpecError as e:
                return Shown(f"error: {e}", [], False)
        async with self._lock:
            replace_all = clear or is_document
            taken = set() if replace_all else {b.id for b in self.blocks}
            ids: list[str] = []
            for source in doc.blocks:
                block_id = source.id or self._auto_id(source.kind or "block", taken)
                taken.add(block_id)
                ids.append(block_id)
            results = await asyncio.gather(
                *(self._build_settled(s, i, theme) for s, i in zip(doc.blocks, ids)))
            built = {r.id: r for r in results if isinstance(r, Block)}
            errors = [f"error {i} ({s.where}): {r}" if s.where.startswith("line") else
                      f"error {i}: {r}" for s, i, r in zip(doc.blocks, ids, results)
                      if isinstance(r, SpecError)]
            if not self.viewers:  # nobody to ask: compile what the browser would render
                for block_id, error in await self._verify_static(self._unverified(built)):
                    del built[block_id]
                    errors.append(f"error {block_id}: {error}")
            acks = self._expect_acks(self._unverified(built))
            if replace_all:
                self.items = []
                self.selection = []
                self.meta = doc.meta if is_document else {}
                self.theme = theme
                for item in doc.items:
                    if isinstance(item, Prose):
                        self._prose_n += 1
                        self.items.append(ProseItem(f"p{self._prose_n}", item.text))
                    else:
                        block_id = ids[doc.blocks.index(item)]
                        if block_id in built:
                            self.items.append(built[block_id])
                await self.broadcast(self.snapshot())
            else:
                for block in built.values():
                    self._upsert(block)
                    await self.broadcast({"t": "upsert", "item": block.payload(),
                                          "index": self.items.index(block)})
        errors += await self._await_acks(acks)
        if built or replace_all:
            self._changed()
        lines = []
        if built:
            lines.append("shown: " + ", ".join(built))
        lines += errors
        lines += await self._layout(list(built.values()))
        if not inline:
            lines += self._viewer_hint()
        return Shown("\n".join(lines) or "nothing to show", list(built), replace_all)

    async def update(self, block_id: str, patch: dict[str, Any] | None) -> str:
        """Merge-patch a block's spec (RFC 7386); a null patch removes the block."""
        async with self._lock:
            block = self.block(block_id)
            if block is None:
                known = ", ".join(b.id for b in self.blocks) or "none"
                return f"error: no block `{block_id}` (blocks: {known})"
            if patch is None:
                self.items.remove(block)
                self.selection = [s for s in self.selection if not s.startswith(f"{block_id}/")]
                await self.broadcast({"t": "remove", "id": block_id})
                self._changed()
                return f"removed: {block_id}"
            if not isinstance(patch, dict):
                return "error: patch must be a JSON object (RFC 7386 merge patch)"
            patch = {k: v for k, v in patch.items() if k not in ("id", "kind")}
            spec = merge_patch(block.spec, patch)
            result = await self._build_settled(BlockSource(block.kind, spec, block_id),
                                               block_id, self.theme)
            if isinstance(result, SpecError):
                return f"error {block_id}: {result}"
            if not self.viewers:
                for _, error in await self._verify_static(self._unverified({block_id: result})):
                    return f"error {block_id}: {error}"
            acks = self._expect_acks(self._unverified({block_id: result}))
            self._upsert(result)
            await self.broadcast({"t": "upsert", "item": result.payload(),
                                  "index": self.items.index(result)})
        errors = await self._await_acks(acks)
        self._changed()
        warnings = await self._layout([result])
        return "\n".join([f"updated: {block_id}", *errors, *warnings])

    def _changed(self) -> None:
        if self.on_change:
            try:
                self.on_change(self)
            except Exception:  # saving is best effort; the live board is what counts
                log.exception("could not save board %s", self.token)

    def _upsert(self, block: Block) -> None:
        for i, item in enumerate(self.items):
            if isinstance(item, Block) and item.id == block.id:
                self.items[i] = block
                return
        self.items.append(block)

    def _unverified(self, blocks: dict[str, Block]) -> list[Block]:
        """Blocks the browser renders itself (KaTeX), whose errors only it sees."""
        return [b for b in blocks.values() if self.components[b.kind].viewer_validates]

    def _expect_acks(self, blocks: list[Block]) -> dict[str, asyncio.Future[str | None]]:
        """Register for the viewers' render reports before sending the blocks."""
        if not self.viewers:
            return {}
        loop = asyncio.get_running_loop()
        futures = {}
        for b in blocks:
            futures[b.id] = self._acks[(b.id, b.rev)] = loop.create_future()
        return futures

    async def _await_acks(self, futures: dict[str, asyncio.Future[str | None]]) -> list[str]:
        """Wait briefly for the viewers' reports; return their errors."""
        if not futures:
            return []
        await asyncio.wait(futures.values(), timeout=ACK_TIMEOUT)
        for key in [k for k, f in self._acks.items() if f in futures.values()]:
            del self._acks[key]
        return [f"error {block_id}: {fut.result()}" for block_id, fut in futures.items()
                if fut.done() and fut.result()]

    async def _verify_static(self, blocks: list[Block]) -> list[tuple[str, str]]:
        """Without a viewer, compile statically instead: (block id, error) pairs."""
        if not blocks:
            return []
        results = await self.env.tex.svgs_settled(
            [self.components[b.kind].tex(b.spec, self.theme) for b in blocks])
        return [(b.id, f"TeX: {r}") for b, r in zip(blocks, results) if isinstance(r, TexError)]

    async def _layout(self, blocks: list[Block]) -> list[str]:
        """Warnings for labels that overlap or are crossed by a line, one line per
        block, so the agent can fix them without looking at the figure."""
        checked = [b for b in blocks if self.components[b.kind].layout_checked]
        if not checked or not self.env.tex.available():
            return []
        atlas = await self.env.tex.atlas()

        async def one(block: Block) -> str | None:
            component = self.components[block.kind]
            try:
                svg = await component.layout_svg(block.rendered, block.spec, self.theme)
                found = await asyncio.to_thread(layout.check, svg, atlas)
            except Exception:  # the check is advice; the block is shown either way
                log.exception("layout check of %s failed", block.id)
                return None
            if not found:
                return None
            hint = f" ({component.layout_hint})" if component.layout_hint else ""
            return f"warning {block.id}: {layout.report(found)}{hint}"

        return [w for w in await asyncio.gather(*(one(b) for b in checked)) if w]

    def _viewer_hint(self) -> list[str]:
        if self.viewers or not self.url:
            return []
        return [f"no viewer connected yet; the board waits for one. Give the user this link: "
                f"{self.url} (no need to also describe the figure in text)"]

    def state(self, quiet: bool = False) -> str:
        """`quiet`: return "" unless the selection changed or events arrived
        since the last call (for hooks that attach this to every prompt)."""
        if quiet and not self.events and self.selection == self._reported:
            return ""
        self._reported = list(self.selection)
        lines = []
        if self.selection:
            lines.append("selection:")
            lines += [f"- {self.describe(i)}" for i in self.selection]
        else:
            lines.append("selection: none")
        if self.events:
            lines.append("since last call:")
            lines += [f"- {e.text}" for e in self.events]
        else:
            lines.append("no new events")
        self.events.clear()
        return "\n".join(lines)

    def describe(self, ref: str) -> str:
        block_id, _, element = ref.partition("/")
        block = self.block(block_id)
        info = block.rendered.info.get(element) if block else None
        if info is None:
            return ref
        return f"{ref}: {info.summary}" if info.summary else ref

    # -- viewers ---------------------------------------------------------------------

    async def attach(self, viewer: Viewer) -> None:
        self.viewers.add(viewer)
        await viewer.send(self.snapshot())

    def detach(self, viewer: Viewer) -> None:
        self.viewers.discard(viewer)

    async def broadcast(self, message: dict[str, Any], exclude: Viewer | None = None) -> None:
        targets = [v for v in self.viewers if v is not exclude]
        results = await asyncio.gather(*(v.send(message) for v in targets),
                                       return_exceptions=True)
        for viewer, result in zip(targets, results):
            if isinstance(result, Exception):
                log.info("dropping viewer: %s", result)
                self.viewers.discard(viewer)

    def _last(self, key: tuple[Any, ...]) -> Event | None:
        """The previous event, if the next one with `key` would coalesce with it."""
        return self.events[-1] if self.events and self.events[-1].key == key else None

    def _event(self, text: str, key: tuple[Any, ...] | None = None,
               first: str | None = None) -> None:
        if key is not None and self._last(key):
            self.events[-1] = Event(text, key, first)
        else:
            self.events.append(Event(text, key, first))
        del self.events[:-MAX_EVENTS]

    async def handle(self, viewer: Viewer, message: dict[str, Any]) -> None:
        """A message from a viewer (docs/protocol.md)."""
        kind = message.get("t")
        if kind == "select":
            raw = message.get("ids")
            if not isinstance(raw, list):
                return
            ids = [i for i in raw if isinstance(i, str)][:50]
            self.selection = ids
            text = "selected " + ", ".join(ids) if ids else "cleared the selection"
            self._event(text, ("select",))
            await self.broadcast({"t": "select", "ids": ids}, exclude=viewer)
        elif kind == "probe":
            await self._probe(message)
        elif kind == "param":
            await self._param(viewer, message)
        elif kind == "ask":
            text = str(message.get("text", "")).strip()[:2000]
            if text:
                self._event(f'asked: "{text}"')
                if self.on_ask:
                    await self.on_ask(self.ask_text(text))
        elif kind == "rendered":
            key = (str(message.get("id")), int(message.get("rev", -1)))
            error = message.get("error")
            fut = self._acks.get(key)
            if fut and not fut.done():
                fut.set_result(str(error) if error else None)
            elif error:
                self._event(f"viewer could not render {key[0]}: {error}")
        else:
            log.debug("ignoring viewer message %r", kind)

    def ask_text(self, question: str) -> str:
        """A question from a viewer as the agent should read it: with what the
        user had selected, since "this" in the question means the selection."""
        if not self.selection:
            return question
        selected = "; ".join(self.describe(i) for i in self.selection)
        return f"{question}\n(selected in napkin: {selected})"

    async def _probe(self, message: dict[str, Any]) -> None:
        block = self.block(str(message.get("block")))
        element = str(message.get("element"))
        if block is None:
            return
        try:
            text = self.components[block.kind].probe(block.spec, element, float(message["x"]))
        except (ValueError, KeyError, TypeError):
            return
        self._event(f"probed {block.id}/{element} at {text}", ("probe", block.id, element))

    async def _param(self, viewer: Viewer, message: dict[str, Any]) -> None:
        async with self._lock:
            block = self.block(str(message.get("block")))
            name = str(message.get("name"))
            if block is None:
                return
            component = self.components[block.kind]
            try:
                before = component.param_text(block.spec, name)  # type: ignore[attr-defined]
                spec = component.set_param(block.spec, name, float(message["value"]))
                updated = await self.build(BlockSource(block.kind, spec, block.id), block.id,
                                           self.theme)
            except (ValueError, KeyError, TypeError, AttributeError, SpecError):
                return
            self._upsert(updated)
            after = component.param_text(updated.spec, name)  # type: ignore[attr-defined]
            key = ("param", block.id, name)
            prev = self._last(key)
            first = prev.first if prev else before
            self._event(f"moved {block.id}/{name}: {first} → {after}", key, first)
            await self.broadcast({"t": "upsert", "item": updated.payload(),
                                  "index": self.items.index(updated)}, exclude=viewer)
        self._changed()


class Hub:
    """All sessions (boards) of one server process, by token."""

    def __init__(self, env: Env, on_change: Callable[[Session], None] | None = None):
        self.env = env
        self.sessions: dict[str, Session] = {}
        self.on_change = on_change

    def get(self, token: str) -> Session | None:
        return self.sessions.get(token)

    def create(self, token: str, url: str | None = None) -> Session:
        session = self.sessions.get(token) or Session(token, self.env, url,
                                                      on_change=self.on_change)
        session.url = url or session.url
        self.sessions[token] = session
        return session
