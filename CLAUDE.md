# CLAUDE.md — napkin

napkin lets a chat agent explain electrical engineering with visuals. The agent
sends a small text spec over MCP. napkin renders it in a window beside the chat
(desktop, tablet, phone, web), inline in chat clients that support MCP Apps, or
as SVG/PNG/HTML/PDF. The user clicks, selects and drags in the visual, and that
goes back to the agent as text. **Goal: every figure in an EE lecture script
can be expressed as napkin blocks, so a whole script can be rebuilt with it.**

Open source, MIT OR Apache-2.0. Current phase and next steps:
[ROADMAP.md](ROADMAP.md). Why things are the way they are:
[docs/decisions.md](docs/decisions.md).

## Principles: check every change against these

1. **Reuse, don't invent.** Every format is an existing one: YAML checked by
   JSON Schema for component specs, LaTeX for math, SPICE netlists with Lcapy
   layout hints for circuits, plus WaveDrom, Mermaid, TikZ/circuitikz/pgfplots
   and KiCad files. No new language. New syntax only when nothing existing
   fits, with a decision entry saying why.
2. **Tokens are the budget.** Agent → napkin: the smallest spec that says it
   (a pinout is `part: esp32-c3-supermini`). napkin → agent: text only (ids,
   values, short errors). Never send SVG, images or echoed specs back to the
   agent.
3. **Semantic ids end to end.** Everything a user can point at has a stable
   name from the spec (`R1`, `GPIO8`, `tau`), addressed as `<block>/<element>`.
   Renderers carry it into the output (`data-napkin-id` on SVG groups,
   `\htmlId` in KaTeX). Events name ids, never pixels.
4. **Correct by construction.** Curves are computed from formulas, schematics
   from netlists, pinouts from verified part data. Nothing is drawn by eye.
   Part data cites its datasheet.
5. **One spec, many renderers.** A block renders interactively in the browser
   and statically as SVG/PNG/HTML/PDF. Interactivity degrades gracefully: a
   slider exports as its current value.
6. **Library first, escape hatch second.** Agents use components. Raw TikZ or
   SVG is the fallback, and a raw pattern used twice becomes a component.
7. **Host-agnostic core.** Plain MCP works with any agent. Claude-specific
   extras (MCP Apps, Claude Code channels, hooks, plugin packaging) are
   optional adapters around it.
8. **Errors are written for agents.** A failed block returns one short message
   naming the field or netlist line and what to change, so the agent can fix
   it in one round.

## Architecture

```
agent ─MCP (stdio | streamable HTTP)─▶ server (Python) ─WebSocket─▶ viewer (PWA)
  ▲                                     validate → compile → cache       │
  └─ napkin_state (text) ◀── events ◀──────── click / select / drag ◀────┘
```

- **Block:** the unit of content, a `kind` plus a YAML spec with an `id`. A
  **document** is Markdown with blocks as fenced code blocks (info string =
  kind). The live board and a saved script use the same format.
- **Component:** one kind, defined language-neutrally in `components/<kind>/`:
  `schema.json` (the single source of truth for the spec), `doc.md` (what the
  agent reads: ≤ 25 lines including one example), `examples/`. The compile
  side is implemented in `server/`, the interactive side in `web/`.
- **Parts:** `parts/<part>.yaml`, data that components reference (pin
  functions, electrical limits, datasheet references).
- **Server** (`server/`: Python, uv, official MCP SDK): sessions, MCP tools,
  compile pipeline, content-hash cache, hosts the viewer. Static figures go
  LaTeX → DVI → dvisvgm. EE computation uses Lcapy, SymPy, NumPy/SciPy and
  python-control.
- **Renderer** (`web/renderer`: TypeScript): a `<napkin-view>` web component.
  Blocks in, DOM/SVG out, events emitted. It must embed anywhere: the viewer,
  an MCP App, a static HTML export, an Android WebView. KaTeX for formulas,
  JSXGraph for interactive plots and geometry.
- **Viewer** (`web/viewer`): a PWA shell around the renderer, paired to a
  server session. Native wrappers (Tauri) only if a real need shows up.

### MCP surface (keep it this small)

| Tool | Does |
|---|---|
| `napkin_show` | add or replace blocks (Markdown or YAML); returns ids + errors |
| `napkin_update` | merge-patch one block (move a slider, highlight a pin) |
| `napkin_state` | what the user clicked, selected, dragged or asked since the last call |
| `napkin_catalog` | no argument: one line per kind; with a kind: its `doc.md` |
| `napkin_export` | block or document → SVG/PNG/HTML/PDF (or JSON for apps); returns a path or URL |

### Feedback to the agent, per host

- **Any MCP client:** pull with `napkin_state`.
- **Claude Code** (local or headless on a server): additionally a
  `UserPromptSubmit` hook that attaches the current selection to the user's
  next message, and a channel (research preview) for questions typed in the
  viewer. Shipped as a Claude Code plugin: MCP server, hook, and a skill on
  when to visualize.
- **claude.ai / Claude apps:** the remote server plus MCP Apps. Blocks render
  inline from a `ui://` resource. The selection flows back via
  `ui/update-model-context`, questions via `ui/message`.

## Repo layout (target; create directories when a phase needs them)

```
components/<kind>/   schema.json · doc.md · examples/
parts/               part data (YAML), datasheet-cited
server/              Python package: MCP, sessions, compilers, exports
web/renderer/        <napkin-view> web component (TypeScript)
web/viewer/          PWA shell
plugin/              Claude Code plugin (marketplace at the repo root) · Dockerfile: remote server
docs/                decisions.md · protocol.md (WebSocket) · hosts.md (clients) · deeper notes
examples/            sample documents, e.g. a rebuilt lecture chapter
```

## Working here

- **Toolchain:** Python ≥ 3.12 with uv, Node ≥ 22, TeX Live with circuitikz,
  pgfplots, mylatexformat and dvisvgm. Commands, one line each:
  - Build the viewer and renderer: `cd web && npm ci && npm run build`
  - Web tests and types: `cd web && npm test && npm run typecheck`
  - Server tests (end to end too, once the viewer is built): `cd server && uv run pytest`
  - Lint: `cd server && uv run ruff check src tests`
  - Regenerate golden SVGs: `cd server && NAPKIN_UPDATE_GOLDEN=1 uv run pytest tests/test_components.py`
  - Run it (MCP on stdio + viewer): `cd server && uv run napkin serve [--host 0.0.0.0]`;
    the remote server (HTTP, access key): add `--http [--public-url https://…]`
  - Render a document: `cd server && uv run napkin render doc.md -o doc.pdf`
    (`--figures`: only the figures, one cropped PDF page each); block kinds: `uv run napkin catalog [kind]`
- **Roadmap:** work the current phase. Delete finished items, and shrink a
  finished phase to one line. The roadmap shows what's next, not what's done.
- **Decisions:** every spike result and every non-obvious choice gets an entry
  in `docs/decisions.md` (date, decision, why, rejected alternatives).
- **A component is done when** it has a schema, `doc.md` and an example; it
  renders both statically and interactively; its ids are clickable; it has a
  golden SVG test; and you rendered it to PNG and looked at it.
- **Tests:** pytest (server), vitest (web), golden files for compiled SVG.
- **Public-bound repo:** no personal data, private hostnames, tokens or local
  paths. Maintainer-specific pointers (consumer repos, deployment host) live in
  `CLAUDE.local.md`, which is gitignored.
- Keep this file ≤ ~130 lines. Detail goes to `docs/`.
