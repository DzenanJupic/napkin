# Roadmap

**Current phase: 0, Spikes.** Each spike ends with an entry in
[docs/decisions.md](docs/decisions.md).

## Phase 0: Spikes (kill the risky unknowns first)

- [ ] **Clickable TikZ.** Turn a circuitikz schematic into an SVG where every
      component is a `<g data-napkin-id="…">`, e.g. via `dvisvgm:raw` specials
      emitted from a TikZ style. Measure cold and warm compile times (target:
      warm < 1 s).
- [ ] **Netlist → schematic.** Feed an Lcapy netlist with layout hints
      (`R1 1 2 1k; right`) through circuitikz into *our* TikZ pipeline, so ids
      and styles stay ours. Find out how much of Lcapy's drawing we keep.
- [ ] **Round trip.** Claude Code ↔ MCP (stdio) ↔ server ↔ WebSocket ↔
      browser. `napkin_show` puts a block on screen, and a click comes back
      through `napkin_state`.
- [ ] **One expression syntax** that both Python and the browser can evaluate
      (plot formulas, slider params, units like `1ms` or `4.7k`). Candidates:
      math.js syntax with a SymPy parser, or LaTeX via the CortexJS Compute
      Engine with SymPy `parse_latex`.
- [ ] **Block syntax.** Decide how a document block carries its kind and id
      (info string + `id:` in YAML, or Pandoc attributes `{.circuit #rc}`).
      Check that GitHub and Obsidian still show such files readably.

## Phase 1: The loop, with four components

Server, renderer, viewer PWA and the five MCP tools, working end to end with:

- [ ] `math`: LaTeX via KaTeX. Labelled subterms (`\htmlId`) are clickable.
- [ ] `plot`: functions of one variable. Params become JSXGraph sliders, and
      slider values reach the agent. Static export at the current values.
- [ ] `circuit`: Lcapy netlist → circuitikz → SVG. Click a part to see its
      value and role, or select a region to get the set of parts inside it.
- [ ] `pinout`: part data → board/package view. Click a pin to see its
      functions, limits and strapping notes. First part: ESP32-C3 SuperMini,
      verified against Espressif's datasheet.
- [ ] Errors written for agents. `napkin_catalog`. The viewer works on a phone
      or tablet over the LAN.

**Done when**, in a real Claude Code session: "show me the ESP32-C3 pinout"
appears on the tablet, tapping GPIO9 and asking "what's special about this
one?" gets the strapping-pin answer, and the agent never sees an image. Each
typical example costs the agent ≤ ~150 output tokens.

## Phase 2: Documents and exports

- [ ] Markdown documents: open, save and render a whole document.
- [ ] `napkin_export`: SVG, PNG, self-contained interactive HTML, PDF.
      Content-hash cache.
- [ ] Themes per document (symbol standard IEC/IEEE, palette, fonts), so
      figures can match a course's drawing conventions.
- [ ] Acceptance test: rebuild one real lecture chapter as a napkin document.

## Phase 3: Every host

- [ ] Streamable HTTP with auth. Docker image (Python + slim TeX Live) for
      self-hosting.
- [ ] claude.ai connector: MCP App inline view, mirrored to the side window.
- [ ] Headless Claude Code on a server as a client (e.g. a bridge that
      answers a mobile app).
- [ ] Pair a viewer with a session via QR code or link.
- [ ] Claude Code plugin: MCP config + `UserPromptSubmit` selection hook +
      skill + channel for questions typed in the viewer.

## Phase 4: Coverage — every figure in an EE script

| Figure type | Component | Engine (to confirm per component) |
|---|---|---|
| Schematics, transistor circuits, equivalent circuits | `circuit` | Lcapy → circuitikz |
| Logic gates, registers | `logic` | circuitikz / TikZ IEC |
| Phasor diagrams | `phasor` | JSXGraph (draggable) / TikZ |
| Time signals, characteristics, densities | `plot` | JSXGraph / pgfplots |
| Bode, Nyquist / locus, pole-zero, root locus | `bode` `nyquist` `pz` | python-control or Lcapy → plot |
| Spectra with Diracs, discrete sequences | `plot` (stem series) | JSXGraph / pgfplots |
| Phase portraits, vector fields | `field` | NumPy (RK4, streamlines) → plot |
| Field lines, equipotentials | `field` | NumPy → SVG |
| Block diagrams, signal-flow graphs | `blocks` | TikZ templates or D2 (decide) |
| State machines (Moore/Mealy) | `fsm` | TikZ automata or Mermaid (decide) |
| Network graphs, trees | `graph` | TikZ / Graphviz |
| Truth tables, K-maps | `table` `kmap` | generated |
| Timing diagrams | `timing` | WaveDrom |
| Number lines, intervals | `numberline` | JSXGraph / TikZ |
| 3D geometry, coordinate systems | `geo3d` | three.js / tikz-3dplot |
| Band diagrams, pn junctions | `band` | plot |
| Smith chart | `smith` | plot |
| Pinouts, dev boards | `pinout` | part data |
| PCBs | `pcb` | KiCanvas (KiCad files) |
| Code with highlighted lines | `code` | Shiki |

## Phase 5: Embedding and release

- [ ] Android WebView embedding with a bundled renderer and pre-compiled
      blocks, so it works offline.
- [ ] Contributor guide: how to add a component or a part.
- [ ] Publish to PyPI and npm (package names to pick, since `napkin` is taken
      on both) and make the repo public.

## Open decisions (not covered by a spike yet)

- Auth for the remote server: OAuth (what claude.ai connectors expect) or a
  bearer token for everything else.
- PNG export of interactive blocks: headless Chromium, or a static re-render
  on the server.
