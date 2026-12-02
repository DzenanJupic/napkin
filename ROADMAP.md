# Roadmap

**Current phase: 2, Documents and exports.**

## Phase 0: Spikes. Done: see the 2026-12-02 entries in [docs/decisions.md](docs/decisions.md).

## Phase 1: The loop, with four components. Done: `math`, `plot`, `circuit`, `pinout`, verified with a real Claude Code session.

## Phase 2: Documents and exports

- [ ] Markdown documents: open a document from a path without the agent
      re-sending it. (Showing, saving and rendering whole documents works.)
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
