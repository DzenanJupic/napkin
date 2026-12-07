# Contributing to napkin

napkin is licensed MIT OR Apache-2.0; contributions are accepted under the
same terms. Read the principles in [CLAUDE.md](CLAUDE.md) first: every change
is checked against them. The reasons behind existing choices are in
[docs/decisions.md](docs/decisions.md).

## Setup

Python ≥ 3.12 with [uv](https://docs.astral.sh/uv/), Node ≥ 22, and TeX Live
with circuitikz, pgfplots, mylatexformat and dvisvgm. From the repository
root:

```bash
(cd web && npm ci && npm run build)      # renderer and viewer
(cd server && uv run pytest)             # server tests, end to end once web is built
(cd server && uv run ruff check src tests)
(cd web && npm test && npm run typecheck)
```

`cd server && uv run napkin render some.yaml -o out.png` renders a block or a
document without an agent; look at the PNG. `napkin check` validates it and
reports labels that overlap or are crossed by a line (`napkin/layout.py`).

## Adding a component

A component is one `kind`. It is done when it has a schema, a `doc.md` and an
example; renders statically and interactively; has clickable ids and a golden
SVG test; and you have rendered it to PNG and looked at it.

1. **Pick the format.** Reuse an existing notation (SPICE, WaveJSON, LaTeX,
   KiCad files, …). New syntax needs a decision entry saying why nothing
   existing fits.
2. **`components/<kind>/schema.json`** (JSON Schema 2020-12) is the single
   source of truth for the spec: `kind`, `id` (`^[A-Za-z][A-Za-z0-9_-]*$`),
   `title`, your fields, `additionalProperties: false`. Where a raw schema
   error would confuse an agent, add an `errorMessage` to that node.
3. **`components/<kind>/doc.md`** is what the agent reads: at most 25 lines,
   including one example as a fenced block. Its first line,
   `# <kind>: <what it draws>`, is the catalog's one-line summary.
4. **`components/<kind>/examples/<name>.yaml`**: `kind`, `id` and fields.
   Every example is rendered by `tests/test_components.py`; add the ids it
   should expose to `EXPECTED_IDS`. Its golden SVG is written on the first
   run (`NAPKIN_UPDATE_GOLDEN=1` rewrites it after an intended change).
5. **`server/src/napkin/components/<kind>.py`**: a `Component` subclass,
   registered in `components/__init__.py`.
   - `normalize(spec)` checks what the schema cannot and returns the canonical
     spec. Errors are `SpecError(message, field)`: one short sentence naming
     the field (or netlist line) and what to change, so the agent fixes it in
     one round.
   - `tex(spec, theme)` returns the static figure: TikZ or pgfplots, compiled
     LaTeX → DVI → dvisvgm. Mark every element a user can point at with a
     `napkin id=<id>` scope (or `\napkinbegin{<id>}` … `\napkinend`); ids come
     from the spec (`R1`, `tau`), never from positions.
   - `render(spec, theme)` returns `Rendered(info, svg=…)` for a server-drawn
     figure (`await self.viewer_svg(spec, theme)`), or `Rendered(info,
     data=…)` for one the browser draws. `info` maps each id to an
     `Info(title, summary, lines, refs)`: the user sees all of it on click;
     the agent gets the summary, so keep it terse and don't repeat the id.
   - Sliders and probes: implement `set_param` and `probe`.
   - Compute, don't draw by eye: curves from formulas, layouts from
     netlists, part data from datasheets.
6. **Interactive side.** A server SVG needs nothing more: the renderer makes
   every `data-napkin-id` group clickable. Plot-like components can return
   plot data (`panels`, see `bode` or `band`) and get JSXGraph sliders for
   free. Anything else gets a renderer in `web/renderer/src/blocks/`, chosen
   in `rendererFor` (`web/renderer/src/view.ts`), with vitest tests.
7. **Tests.** Besides the golden: computed results against the textbook
   formula, and one parametrized test that each error names its field (see
   `tests/test_smith.py`).
8. **Docs.** A decision entry for every non-obvious choice, the component in
   the README's list and the ROADMAP's done line, and a line in
   `plugin/skills/napkin/SKILL.md` on when an agent should use it.

## Adding a part

Parts are data for `pinout`: `parts/<part>.yaml`, checked against
`parts/schema.json` and by `check_part` when loaded.

- `sources` names each document (`title`, `url`); use the manufacturer's
  current datasheet. Every note carries `src`: a source key and where in it
  (`ds Table 3-3`, `ds §6.3`).
- Take every value from the datasheet, not from memory or a third-party
  pinout. If the pin map is only a figure, read the figure and say so in the
  file's header comment.
- `board.rows.left` and `right` list pin ids from the top and must place
  every pin exactly once. An IC is `style: dip`, numbered counter-clockwise
  from pin 1. A board gives its `size` in mm and may set `numbers: true`.
- Pin ids are plain (`IN1N`, `GND13`); give `name` where the datasheet's
  differs (`IN1−`) and `silk` for a board's printed label. Each pin has a
  `type` (io, power, gnd, nc, other) and a one-line `summary`; `fn` maps each
  function to its group (`UART0 TX: uart`), which `labels` selects.
- `uv run pytest tests/test_parts.py` validates every part; add an example
  under `components/pinout/examples/` for a part worth showing.

## Before you send a change

- All four checks from Setup pass.
- No personal data, private hostnames, tokens or local paths: the repo is
  public. Maintainer-specific notes go in a gitignored `CLAUDE.local.md`.
- One logical change per commit.
