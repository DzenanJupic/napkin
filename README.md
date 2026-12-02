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

**Status:** early. The components `math`, `plot`, `circuit` and `pinout`
work end to end, with raw `tikz` as the escape hatch. Whole documents
(Markdown with blocks and a theme for a course's drawing conventions) show
live and export to SVG, PNG, self-contained HTML and PDF.
[examples/trigonometrie.md](examples/trigonometrie.md) rebuilds a lecture
chapter's figures. See [ROADMAP.md](ROADMAP.md).

## Try it with Claude Code

Needs Python ≥ 3.12 with [uv](https://docs.astral.sh/uv/), Node ≥ 22, and
TeX Live with circuitikz, pgfplots, mylatexformat and dvisvgm.

```bash
cd web && npm ci && npm run build
```

Then open Claude Code in this repository; `.mcp.json` registers the napkin
server. Ask for a figure ("show me the ESP32-C3 SuperMini pinout") and open
the link the agent gives you. To use a tablet or phone on the same network,
start the server with `--host 0.0.0.0` (edit `.mcp.json`); the link then
carries your machine's LAN address. The token in the link is what lets a
device see and drive your board, so share it only with your own devices.

Any other MCP client works the same way: run `uv run napkin serve` in
`server/` as a stdio server. Without an agent, `uv run napkin render
../examples/trigonometrie.md -o chapter.pdf` renders a document.

## License

Licensed under either of [Apache License, Version 2.0](LICENSE-APACHE) or
[MIT license](LICENSE-MIT), at your option.
