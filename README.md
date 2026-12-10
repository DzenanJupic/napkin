# napkin

Sketch it on a napkin, the way a good tutor would. napkin lets AI chat agents
explain electrical engineering visually: formulas, plots, circuit schematics,
pinouts, timing diagrams, code. It shows them live in a window next to your
chat.

- The agent sends a few lines of YAML, a netlist or LaTeX over
  [MCP](https://modelcontextprotocol.io). It never draws anything itself.
- You see it on your desktop, tablet, phone or in the browser, and you can
  export it as SVG, PNG, HTML or PDF.
- Click a pin, select part of a circuit or drag a parameter, then ask about
  it. The agent knows exactly what you mean.

```pinout
part: esp32-c3-supermini
```

That is the whole spec for an interactive, datasheet-checked board pinout.

**Status:** early. The components `math`, `plot` (with stacked panels, log
axes, sequences, Diracs and histograms), `circuit`, `pinout`, `bode`, `nyquist`, `pz`,
`rlocus`, `phasor`, `blockdiagram`, `table`, `kmap`, `logic`, `timing`,
`fsm`, `code`, `numberline`, `field`, `geo2d`, `geo3d`, `sfg`, `filter`, `graph`, `band`,
`smith`, `venn`, `markov` and `pcb` (KiCad boards) work end to end, with raw `tikz` as the
escape hatch. Whole documents (Markdown with blocks and a theme for a
course's drawing conventions) show live and export to SVG, PNG,
self-contained HTML and PDF.
[examples/trigonometrie.md](examples/trigonometrie.md) rebuilds a lecture
chapter's figures. It runs locally beside Claude Code (as a plugin) or any MCP
client, and as a self-hosted server for claude.ai, where figures render inline
in the chat. Apps can embed the renderer as one offline page
([docs/hosts.md](docs/hosts.md#an-app-offline-the-embed-page)). See
[ROADMAP.md](ROADMAP.md).

## Try it with Claude Code

Needs Python ≥ 3.12 with [uv](https://docs.astral.sh/uv/), Node ≥ 22, and
TeX Live with circuitikz, pgfplots, mylatexformat and dvisvgm. napkin comes
from GitHub only (no PyPI or npm package), so clone it and build the viewer:

```bash
git clone https://github.com/DzenanJupic/napkin
```

```bash
cd napkin/web && npm ci && npm run build
```

Then install the plugin. Set its `checkout` option to this clone when
asked:

```
/plugin marketplace add DzenanJupic/napkin
/plugin install napkin@napkin
```

Alternatively, open Claude Code in this repository, where `.mcp.json`
registers the napkin server. Ask for a figure ("show me the ESP32-C3
SuperMini pinout") and open the link the agent gives you. To use a tablet or
phone on the same network, turn on the plugin's *Phones and tablets* option
(or start the server with `--host 0.0.0.0`), then pair it with the viewer's
*Pair device* button, which shows a QR code. The token in the link is what
lets a device see and drive your board, so share it only with your own
devices.

Any other MCP client works the same way: run `uv run napkin serve` in
`server/` as a stdio server. Without an agent, `uv run napkin render
../examples/trigonometrie.md -o chapter.pdf` renders a document, and
`uv run napkin catalog [kind]` lists the block kinds and their fields.

## Self-host it for claude.ai and the Claude apps

`docker build -t napkin .` builds the remote server (MCP over HTTP with
OAuth, the viewer, TeX). Add it as a custom connector in claude.ai.
[docs/hosts.md](docs/hosts.md) covers the setup, other clients, and a
bridge for headless Claude Code.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) covers setup and how to add a component or
a part.

## License

Licensed under either of [Apache License, Version 2.0](LICENSE-APACHE) or
[MIT license](LICENSE-MIT), at your option.
