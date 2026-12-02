# Decisions

One entry per decision: what, why, what was rejected. Newest last. Reverse a
decision with a new entry that points back at the old one; never rewrite
history.

## 2026-12-02: Founding decisions

- **Specs are data, not a language.** Components take YAML checked against a
  JSON Schema. Where a domain already has a textual standard, that standard is
  the spec: LaTeX (math), SPICE netlists with Lcapy layout hints (circuits),
  WaveDrom (timing), KiCad files (PCB). Raw TikZ/SVG is the escape hatch.
  *Why:* LLMs already write these fluently, it costs fewer tokens than drawing
  code, and nobody has to learn anything new. *Rejected:* a custom DSL.
- **Three layers:** library components → standard formats → raw backend
  source. *Why:* a simple circuit should never need drawing code, but no
  library covers everything on day one.
- **Static figures use the TikZ family** (circuitikz, pgfplots, TikZ via
  LaTeX → dvisvgm). *Why:* it covers every EE figure type, LLMs know it best,
  and it matches how lecture scripts are drawn. *Rejected:* Typst
  (cetz/zap). It's fast and Rust-native, but LLMs know it less well and its
  circuit package is young. Worth revisiting if latency becomes the blocker.
  Also rejected: web-only libraries, since there's no usable circuit format
  and the look would be inconsistent.
- **Interactive figures render in the browser** (JSXGraph, KaTeX). *Why:*
  dragging needs 60 fps, and a ~1 s TeX compile per frame can't do that.
- **Documents are Markdown with fenced blocks.** *Why:* the convention GitHub,
  Obsidian, mdBook and Quarto already use, and one format serves both the
  live board and saved scripts.
- **Server in Python** (uv, official MCP SDK). *Why:* the EE tooling we reuse
  is Python (Lcapy, SymPy, NumPy/SciPy, python-control). *Rejected:* Rust,
  which would have meant two runtimes, since those libraries would still have
  to run as Python subprocesses.
- **Renderer and viewer in TypeScript; the viewer is a PWA.** *Why:* one
  codebase for desktop, tablet, phone, web, MCP Apps and WebView embedding.
  *Deferred:* Tauri, only if a native need appears.
- **Plain MCP core with Claude-specific adapters.** *Why:* it should work with
  any agent. MCP Apps (claude.ai), channels and hooks (Claude Code) layer on
  top.
- **License MIT OR Apache-2.0. Private repo until there's something to show,
  then public.**
