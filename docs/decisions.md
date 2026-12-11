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

## 2026-12-02: Spike: clickable TikZ

- **Ids are `dvisvgm:raw` specials.** `napkin.sty` defines
  `\napkinbegin{id}…\napkinend`, which wraps whatever is drawn in between in
  `<g data-napkin-id="id">`. It works for circuitikz paths and their labels,
  for pgfplots curves (hooked into `execute at begin/end plot visualization`,
  since pgfplots draws at `\end{axis}`), and inside math, where KaTeX's
  `\htmlId{id}{…}` is defined the same way. So one math string carries its
  ids in both engines. *Rejected:* finding elements in the SVG by geometry
  afterwards (fragile), and a resident TeX process (DVI is only complete
  when TeX ends).
- **Speed:** a format with the preamble preloaded (mylatexformat) is built
  once per TeX version and `napkin.sty` hash (~1 s). Then a circuit compiles
  in ~0.2 s (latex) + 0.07 s (dvisvgm). Three figures in one run take
  0.34 s. Results are cached by content hash, so repeats cost nothing.
  Target warm < 1 s: met.
- **SVGs from dvisvgm use `--no-fonts` and get unique ids.** Inline SVGs share
  one id namespace per page. Embedded fonts are subsetted per figure, so two
  figures declaring the same font family would clash. Glyphs become paths,
  and every `id`/`href` is prefixed with the figure's content hash.

## 2026-12-02: Spike: netlist → schematic

- **Keep Lcapy's netlist parser, layout solver and per-component circuitikz;
  own the picture.** We call `Schematic._positions_calculate` and each
  element's `draw()`, and write the `tikzpicture` ourselves: id groups,
  highlight scopes, theme options, value labels, label placement. Lcapy's
  `draw()` would run its own LaTeX and lose our ids.
- **Value labels are ours:** `R₁ = 1 kΩ`, `C₁ = 100 nF` (Lcapy writes
  `0.1 µF`). One combined label per part keeps the other side free for
  voltage arrows. On the circuit's outline the label goes outside and the
  voltage arrow inside, the textbook layout.
- **Errors name the netlist line.** Lcapy ignores unknown layout hints (they
  reach circuitikz as options), so we catch typos by close match
  (`rihgt` → `right`). TeX errors map back to the netlist line that produced
  the failing TikZ line.
- **Cost:** this uses Lcapy's private API (`_positions_calculate`,
  `_write_coordinates`, `_draw_nodes`, element `labels`), so golden SVG tests
  guard it. Importing Lcapy takes ~0.7 s; it happens lazily and is warmed up
  at server start.

## 2026-12-02: Spike: round trip

- **One process serves MCP on stdio and the viewer (HTTP + WebSocket,
  Starlette/uvicorn) on port 8765, or the next free one.** The MCP SDK (2.x)
  diverts fd 1 to stderr while it serves stdio, so stray prints cannot
  corrupt the protocol. Logs go to stderr.
- **The viewer URL carries a per-user token in its fragment**
  (`http://host:8765/#token`). It is the capability to see and drive the
  board, it survives restarts (stored in the user's state directory), and as
  a fragment it never shows up in HTTP logs. `--host 0.0.0.0` opens it to
  the LAN for tablets and phones.
- Verified end to end with a real MCP client over stdio, a browser clicking
  a pin, and `napkin_state` reporting it (`server/tests/test_e2e.py`). Also
  with a real Claude Code session (headless, stream-json): "show me the
  ESP32-C3 SuperMini pinout" became a 4-line spec (~30 tokens); after a tap
  on GPIO9, "what's special about this one?" made the agent call
  `napkin_state` and explain the strapping pin. It never saw an image.
- **Without a viewer, `napkin_show` says the board waits and that the figure
  needs no text description.** In that first session the agent otherwise
  typed the whole pinout as text "from memory", the opposite of saving
  tokens.

## 2026-12-02: One expression syntax

- **math.js syntax without implicit multiplication, plus SI-suffixed literals
  and a fixed function library.** Implemented twice as a small Pratt parser
  (`server/src/napkin/expr.py`, `web/renderer/src/expr.ts`), pinned by
  shared cases in `conformance/expr.json`. Reference: `docs/expressions.md`.
- **Literals:** case-sensitive SI prefixes (`m` milli, `M` mega, `u`/`µ`
  micro) plus SPICE's `meg`, optionally followed by a unit (`5ms`, `100nF`,
  `1.5kΩ`). The unit only labels axes; there is no dimensional analysis.
- **No implicit multiplication:** `2pi` is an error that says to write
  `2*pi`. Otherwise `5ms` and `5 m*s` would be ambiguous, and agents write
  `*` anyway.
- *Rejected:* full math.js in the browser (~170 kB gzipped, and Python would
  still need its own parser); LaTeX through the CortexJS Compute Engine and
  SymPy's `parse_latex` (heavy, needs ANTLR, and LaTeX is ambiguous to
  evaluate: is `e^{x}` Euler's number?).

## 2026-12-02: Block syntax

- **The info string is the kind, the body is YAML with an `id:` field.**
  Every block body is YAML; domain formats are fields (`netlist: |`,
  `tex:`). One schema per kind validates the whole body.
- *Rejected:* Pandoc attributes (```` ```{.circuit #rc} ````). Obsidian
  plugins register code block processors by the info string's first word,
  and GitHub would show `{.circuit` as the language. The plain form reads
  well on GitHub, Obsidian and in a terminal.
- **`id` is optional;** a missing id becomes `<kind><n>` and is returned, so
  an agent can address the block later at no extra cost.
- **Markdown with prose (or front matter) is a document and replaces the
  board.** Bare blocks are added, or replace the block with the same id.

## 2026-12-02: Phase 1 choices

- **The server computes a plot's layout** (ranges, SI axis scaling, labels);
  the browser only evaluates the expressions as sliders move. The static
  figure is pgfplots with coordinates sampled in Python, so pgfplots' own
  math never draws a curve.
- **Sliders are HTML range inputs next to the plot, not JSXGraph sliders.**
  They are larger touch targets on a tablet, keyboard accessible, and show
  their SI value. JSXGraph still draws the plot.
- **Math errors come from the viewer.** KaTeX renders math in the browser,
  so `napkin_show` waits up to 1.5 s for the viewers' render reports. With no
  viewer connected it compiles the formula with LaTeX instead.
- **Pinouts are drawn in TikZ from part data**, not as hand-written SVG. One
  pipeline produces SVG and PDF, with consistent fonts. Part data has its
  own schema (`parts/schema.json`), and every note cites a source key.
- **Specs are stored canonical** (slider `[v, min, max]` → `{value, min,
  max}`), so a merge patch like `{params: {tau: {value: 2ms}}}` always
  applies. A `null` patch removes the block (RFC 7386: `null` deletes).
- **PNG export re-renders on the server:** TeX → SVG → resvg. This answers
  the open question "PNG of interactive blocks": an interactive block
  exports at its current values, with no headless browser on the server.

## 2026-12-02: Phase 2: documents, themes, acceptance

- **Themes are drawing conventions, set per document in the front matter**
  (`theme: din`, or a mapping that overrides a preset): symbol standard,
  straight or curved voltage arrows, decimal comma, axis labels `t / ms`
  (ISO 80000) or `t in ms` (DIN 461), plot axes framed or through the
  origin, palette, accent and helper colours (`docs/documents.md`). Presets
  are generic: `default`, and `din` for German textbook conventions. A
  course's own palette lives in its documents, not in napkin. *Rejected:*
  per-course presets in napkin (the repo is public and courses are many);
  themes per block, except a plot's `axes`, because the reference workbook
  frames signal plots inside chapters that otherwise draw axes through the
  origin. *Deferred:* fonts. The reference workbook uses the default
  figure fonts.
- **The acceptance test grew `plot` instead of falling back to TikZ.** A
  lecture chapter's figures (trigonometry, from a real workbook) needed ticks
  at meaningful values with typeset labels (`pi/2` → π/2, typeset from the
  expression, so nothing is written twice), labels at the curve, dashed or
  thin curves, a curve's colour and domain, helper lines and dimension
  arrows that follow the sliders, and gaps at poles. These say what the
  figure means, so they belong in the spec. The workbook's drawing rules
  ask for exactly these ("ticks only at meaningful values", "labels at the
  curve, legends only when labels would clutter").
- **`tikz` is the escape hatch** (principle 6): raw TikZ, ids from
  `\begin{scope}[napkin id=P]`. The unit circle needs it until a geometry or
  phasor component exists (Phase 4). Because this is TeX from an agent, all
  TeX runs use kpathsea's paranoid mode (`openin_any=p`, `openout_any=p`):
  it reads and writes only inside its work directory, and shell escape
  stays off.
- **`napkin_show(path=…)` opens a document from disk**, so a 300-line chapter
  costs no output tokens. Only the local stdio server reads files; a remote
  server answers that it cannot.
- **Acceptance:** `examples/trigonometrie.md` rebuilds all eight figure types
  of the chapter (unit circle, value table, sin/cos, tan with asymptotes,
  identities, the oscillation with amplitude, period and delay, AM with its
  envelope). It renders live, as self-contained HTML, and as a PDF that
  matches the workbook's figures. The prose is a condensed rewrite, not a
  copy, because napkin is going public.
- **In the browser, explicit tick labels are HTML texts that follow the
  sticky axis.** JSXGraph draws tick labels as SVG text, which cannot hold
  KaTeX.

## 2026-12-02: Phase 3: every host

- **One access key, presented two ways.** The remote server speaks OAuth
  2.1 (dynamic client registration, PKCE), because that is what claude.ai
  connectors expect. Its login page only asks for the access key, so there
  are no user accounts. Clients that can send headers (Claude Code, a
  bridge) use the key directly as a bearer token. Tokens are stored hashed,
  and refresh tokens rotate. *Rejected:* a bearer token only, since
  claude.ai can't send one; accounts or an external identity provider,
  which a self-hosted tool for one person doesn't need. The provider
  interface leaves room for that later.
- **Boards are named on the MCP URL** (`?board=lab`). A viewer token is
  HMAC(server secret, name), so a paired tablet stays paired with no stored
  mapping. Boards are saved as napkin documents (the format of everything
  else) and restored at start. *Rejected:* one board per MCP session;
  claude.ai opens new sessions often, and the tablet would lose its board.
- **A remote server never touches paths.** Exports return a URL, and
  `path` is refused with a message saying what to do instead.
- **MCP App:** one `ui://napkin/view.html` resource, which is the
  standalone renderer plus a small host bridge (`web/renderer/src/mcpapp.ts`).
  Tool results carry the board snapshot in `_meta["napkin/view"]`, which
  the app sees and the model doesn't (principle 2). KaTeX fonts are
  served by URL and allowed through the resource's CSP, instead of being
  inlined as data URLs (about 350 kB less per resource read, and cacheable).
  The app-only tools `napkin_view` and `napkin_view_event` are hidden
  from clients without Apps, so the agent's surface stays at five tools.
  A selection becomes `ui/update-model-context`; a question becomes
  `ui/message`.
- **The selection hook is an `mcp_tool` hook** that calls
  `napkin_state(hook=true)`. It needs no script and no second process,
  because it reaches the stdio server that is already running. Claude Code
  2.1.334 records an MCP tool hook's plain text but doesn't pass it to the
  model, so hook mode returns `additionalContext` JSON. Verified with
  headless Claude Code: it answered about the tapped pin without calling
  `napkin_state`.
- **Channel:** advertised as `experimental: {"claude/channel": {}}`. The
  Python SDK has no public way to add an experimental capability, so
  `run_stdio` calls `MCPServer._lowlevel_server`, a single line to revisit
  when the SDK grows one. This is tested at the protocol level only:
  development channels don't load with `claude -p`.
- **The plugin runs napkin from a checkout** (the `checkout` option) until
  napkin is on PyPI. *Rejected:* bundling the server into the plugin; TeX
  and the viewer build don't belong in a plugin cache.
- **Pairing:** QR codes come from segno, which is pure Python and writes
  both SVG and terminal output. The viewer offers *Pair device* only on
  devices with a pointer: the desktop pairs the tablet, not the reverse.
  Local servers register in `<state>/run/<pid>.json`, so `napkin pair`
  finds the server started for the current directory. *Rejected:* mDNS
  discovery, which has more moving parts and is unreliable on campus Wi-Fi.
- **A bridge needs no napkin code:** headless Claude Code is an ordinary
  HTTP MCP client. The one addition is `GET /api/board`, so the app can
  embed a board's viewer without asking the agent. *Rejected:* pushing
  viewer questions to the bridge, since the app has its own chat input.
- **Docker:** Python slim, Debian's TeX Live packages (not the full
  scheme) and pandoc. uv.lock pins the Python dependencies. The image is
  590 MB compressed; the biggest part is the venv (Lcapy pulls in SymPy,
  SciPy and matplotlib). *Rejected:* TeX Live from the CTAN installer,
  which means slower builds and versions that drift from the tested ones.

## 2026-12-02: Phase 4: plot extensions, transfer functions

- **Stacked panels, log axes, sequences and Diracs extend `plot`**
  instead of becoming new kinds. A sampled signal, a spectrum and a
  magnitude response are all functions of one variable; `panels` share the
  x axis and the sliders. A log axis is drawn in decades above its minimum
  (`log10(v/min)`), so the other axis, which sticks to 0, sits at the edge.
  A sequence's spacing may not depend on a slider: its stems would change
  count while dragging. *Rejected:* separate `stem` and `spectrum` kinds,
  which repeat the plot schema.
- **Box axes sit at the data's edges in the browser too**, as in the static
  figure (`axis lines=box`); middle axes stay at 0. JSXGraph's `anchorDist`
  converts pixels with the wrong axis' unit on anisotropic boards, so it
  is given in user units. Function graphs turn RDP smoothing off: it
  measures in user units and dropped visible detail on 2 decades × 200°.
- **`bode` compiles to a plot.** SymPy splits H(s) into factors of degree
  ≤ 2, and each factor's magnitude and phase become real expressions in ω:
  `10·log10(Re² + Im²)` and `atan2(Im, Re)`. A factor of degree ≤ 2 has a
  continuous phase for ω > 0, so the sum needs no unwrapping and the
  browser re-evaluates it as sliders move, with no server round trip.
  Numeric polynomials of higher degree are split with `np.roots`. One with
  params is refused, naming the product form to write instead. Delays are
  `exp(-s*T)`. *Rejected:* python-control or Lcapy for the response (both
  numeric at fixed params, so every slider move would be a round trip); a
  phase unwrapped from samples (wrong for delays between samples).
- **`nyquist` and `pz` are static figures** with clickable loci, poles and
  zeros. Their params use the slider value: a pole-zero map that moves with
  a slider wants a root-locus component, not a pole map. Roots come factor
  by factor, so a power's multiplicity is exact. The viewer's copy omits
  the title, which the block header shows; exports keep it.
- **Schemas can reuse each other's definitions** through `napkin:<kind>`
  references (`{"$ref": "napkin:plot#/$defs/params"}`), resolved by a
  `referencing` registry. *Rejected:* copying the params schema into every
  component that has sliders.

## 2026-12-03: Phase 4: digital figures

- **Boolean functions use the expression language**: `not A and B or C`,
  `A xor B`. It gained `xor` (between `or` and `and`, as in math.js) and
  nothing else, so `table`, `kmap` and `logic` parse the same grammar as
  plot formulas, and the browser could evaluate them. Chains flatten into
  one n-ary node (`A and B and C` is one 3-input gate). Output is textbook
  notation: juxtaposition for AND, `+`, `\oplus`, overbars. *Rejected:*
  `&`, `|` and `!` (a second spelling of the same operators) and
  `A'`/`/A` (ambiguous with the plot grammar).
- **`table` and `kmap` are computed, not typed.** An output is an
  expression or a column of 0/1/x; rows are minterms with the first input
  as the most significant bit, the textbook convention. A K-map's groups
  are SymPy's minimal SOP or POS (Quine-McCluskey, with don't cares). Each
  group is one id that marks both its cells and its term in the result, so
  a click on either names the other. Groups that wrap around the map's edge
  are drawn as open-ended pieces, as in lecture scripts. *Rejected:*
  agent-written groups (the agent would have to get the minimisation
  right, which is the thing being taught).
- **`timing` takes WaveJSON unchanged** and compiles it to TikZ, so figures
  are themed and exported like every other block and a WaveDrom figure from
  a datasheet pastes in. Signals, data segments (`<id>.<k>`) and edges
  (`a-b`) are ids. A row with only `node` is an annotation row, which puts
  a dimension arrow between two signals (setup time) without a dummy wave.
  *Rejected:* WaveDrom's JS renderer (another SVG pipeline without ids or
  themes, and no TeX for labels) and wavedrom-py (same output, unmaintained).
- **`logic` draws the expression as written**, one gate per operator, in
  circuitikz's IEC or IEEE ports per `theme.symbols`. `not (…)` of an
  operator is its NAND/NOR/XNOR; any other negated operand is an input
  bubble (DIN EN 60617 and IEEE both draw it that way), so `not` never adds a
  gate the textbook figure would not have. An output named in another
  output is an internal signal with a labelled, fanned-out net; that is how
  a spec shares a gate. Napkin does not merge equal subexpressions itself,
  so the figure matches the formula the agent explains. *Rejected:* one NOT
  gate per negated input (twice the gates of the usual figure); automatic
  sharing (surprising, and a figure the agent cannot predict).
- **The gate layout is computed, not delegated.** Inputs are rails on the
  left, outputs line up on the right, and gates sit just before their first
  consumer. Each gate's operands are stacked in disjoint bands, so a wire
  only ever crosses rails and other wires' vertical runs, never a gate. A
  band that cannot line up with its pin jogs on a track in front of the
  gate. Tracks are ordered so that one gate's wires never cross each other,
  and no jog is shorter than 1.5 mm, because a shorter one looks like a
  mistake. Port geometry is measured from circuitikz (`no leads`, so every
  wire is one stroke of one weight). *Rejected:* Graphviz/ELK (another
  dependency, orthogonal routing that ignores gate pins), Lcapy (no logic
  gates), and circuitikz's own relative placement (overlaps as soon as
  subtrees are taller than a pin pitch).
- **`rlocus` computes branches and landmarks numerically** from the rational
  H at its params' values: the roots of D + K·N over a geometric K grid,
  refined until no visible root moves more than 1/150 of the view per step,
  and matched step to step by minimum-cost assignment (SciPy), so branches
  stay continuous through breakaway points. The landmarks are exact.
  Breakaway points are the roots of D′N − DN′ with real K > 0. Crossings of
  the jω axis are the real roots of Im(D(jω)·N̄(jω)), and for H(z), crossings
  of the unit circle are refined sign changes. These are the numbers an exam
  asks for, so they are clickable with their K. H is written without K, so
  the sweep variable is never ambiguous. Lines are cut at the view in
  Python: pgfplots clips them but TikZ still counts the clipped part
  towards the bounding box (this also fixed nyquist's margins).
  *Rejected:* python-control's `root_locus` (matplotlib output, no
  landmarks), and sketching from the rules (approximate by construction).

## 2026-12-03: Phase 4: phasor diagrams

- **`phasor` compiles to a plot**, like `bode`: every phasor's value and its
  drawn start and end become derived params (`_UR_re`, `_UR_x1`, …,
  expressions over the user's params), the arrows and angle arcs refer to
  them, and the browser re-evaluates them as sliders move. No new renderer,
  and the static figure is the same pgfplots code. The plot gained what this
  needed, all generally useful: an `arrow` line style with `color`, label
  `side` and `pos`; `arcs` (angle marks, sampled in Python for TeX because
  pgfplots draws arcs in screen units); and `aspect: equal` (`axis equal
  image`; in the browser the board takes the data's shape and the box grows
  on one axis). *Rejected:* a separate JSXGraph renderer for phasors (a
  second slider/selection implementation for the same expressions).
- **Sums are computed and drawn head to tail.** `U: {sum: [UR, UL]}` is the
  sum of its parts' values, and the parts are chained from the sum's start,
  so KVL/KCL close as polygons by construction. A phasor is in at most one
  sum (it is drawn once); `from: A` starts any other phasor at A's tip.
  Angles are degrees, the unit EE courses write phasors in.
- **Quantities get their own scale only when they would be unreadable.**
  Phasors sharing a first letter (U…, I…) or a sum form a quantity with one
  colour. A quantity whose longest phasor would be drawn under a fifth of
  the longest overall is scaled to about 60 % of it by a round factor (1, 2,
  5 × 10ⁿ), skipping factors that would lay it exactly over another phasor
  (I×50 on U_R = 50 V in a series circuit); the info reports "drawn ×20".
  Otherwise lengths are true, which complex-number figures need.
  *Rejected:* always normalising each quantity (distorts plain complex
  numbers), and requiring the agent to pick scales (one more round trip).
- **Labels are placed by a small local search**: each phasor's label side
  and position along it, and each angle's radius, start at the textbook
  default (outside the diagram, middle, small arc) and change one at a time
  while that lowers the overlap of labels with each other, with arrows and
  with arcs. Greedy rules traded one collision for another in the series
  RLC example. Short arrows are drawn last so they stay visible on top of
  long collinear ones.
- **The live view fits the current values and grows**, never shrinks, when a
  slider moves a phasor out (as auto y ranges do). *Rejected:* a view
  holding every slider position from the start: the diagram was a small
  island in it at the initial values, and labels and arcs sized for it.
- **Figures no longer start with stray spaces.** Each `\definecolor` line
  ended in a line break, which TeX sets as a space in the figure's hbox;
  dvisvgm crops exports to the ink, but in PDF documents figures moved right
  by one space per colour. `tex_color` ends with `%`.

## 2026-12-03: Phase 4: state machines

- **`fsm` takes the state table, not a diagram language.** Courses define a
  Moore or Mealy machine by its table first (state, input → next state,
  output), and the agent has it already when it draws: per state, per input,
  a cell `S1` or `S1/0`. Moore outputs go in `outputs` and are drawn in the
  lower half of the state; plain cells with `accepting` states draw an
  automaton. The table gives the info lines (`S2 → S1 on 1/1`) and errors
  name the cell. *Rejected:* Mermaid `stateDiagram` (no Moore/Mealy outputs,
  no positions; its edge list is the same information in more tokens), and
  raw TikZ automata (positions and bends by eye, which the escape hatch
  already offers).
- **The layout is computed in Python, TikZ's automata library draws it.**
  States go on a ring in the order they are reached from the initial state;
  up to eight states the ring order is searched exhaustively for the least
  sum of squared ring distances over edges, so connected states sit side by
  side (a mod-4 counter becomes a square, not a bow tie). `layout: row` and
  `at` (grid positions) cover hand-made figures. An edge bends only when its
  reverse exists (15°) or a straight line would pass a state (30°, 45°,
  60°); a bent edge passing another edge's label bends further. Self loops
  and the initial arrow take the direction with the most free angle.
  *Rejected:* Graphviz (not installed in the server image, and its spline
  routing doesn't map onto TikZ edges with clickable ids), grandalf (GPL)
  and LuaTeX's graph drawing library (needs LuaLaTeX; napkin compiles with
  latex → dvisvgm).
- **Ids are states (`S0`) and edges (`S0-S1`).** All inputs from one state
  to another share one arrow with a combined label, as in textbooks, so the
  edge is the clickable unit. `active` fills a state; napkin_update moves it
  to step through a run.

## 2026-12-03: Phase 4: block diagrams

- **The kind is `blockdiagram`, not `blocks`.** A block is napkin's own unit
  of content (`napkin_show` adds blocks); a kind with the same name would
  blur tool descriptions and errors. The spec's field is still `blocks`.
- **The spec is named blocks plus DOT edge chains.** `blocks` maps a name to
  TeX in a box, `sum` or `mul`; `paths` are Graphviz-style chains
  `r -> e -> C -> G -> y`. Names that aren't blocks are signals: inputs,
  outputs (ending a path) or wire names. A sum's signs are Simulink's list of
  signs (`"+-"`), in the order its inputs appear. That is all an agent
  knows when it explains a loop, and the smallest way to say it.
  *Rejected:* Mermaid flowcharts and D2 (no summing junctions or signs, and
  their layouts don't follow block diagram conventions), Simulink/Xcos files
  (verbose XML), raw TikZ (positions by hand: the escape hatch).
- **The layout follows textbook convention, computed in Python.** The first
  path is the main line, left to right. Back edges (found by a depth-first
  search that follows the main line first) close loops; nodes that only
  lead back are feedback blocks, drawn right to left in rows below, nested
  loops outside inner ones (narrow spans stack first). Other forward paths
  are branches in rows above, a second one below where no feedback runs, so
  a parallel PID gets I above and D below. Columns are a TikZ matrix, so
  they fit the block contents; a feedback path's blocks take columns between
  its target and its take-off, and the main line stretches when there are
  too few. Wires are orthogonal (`|-`, `-|`), take-off points are dots.
  *Rejected:* interpolating feedback blocks between take-off and target
  (blocks overlapped: Python doesn't know their widths), ELK (elkjs needs
  Node at compile time), Graphviz (not installed; spline routing).
- **Scope: SISO blocks.** A box takes one input; sums and muls take more.
  Signal-flow graphs (Mason) and digital filter structures (direct forms,
  a delay column with gains to both sides) need other layouts and stay on
  the roadmap.

## 2026-12-03: Phase 4: code listings

- **Pygments lexes, TikZ typesets, on the server.** The roadmap said Shiki,
  but Shiki runs in JavaScript and would give the browser view only; the
  static path (SVG, PNG, PDF documents) needs TeX like every other figure.
  Pygments is already in the environment (a dependency of the MCP stack),
  knows every language EE courses use (C, assembly, VHDL, Verilog, Python,
  MATLAB) and gives tokens we colour ourselves. One TikZ node per line, in a
  scope `L<n>`: lines are clickable in the viewer like any figure element,
  and `highlight` is a merge-patch away, so the agent steps through code.
  *Rejected:* Shiki (no static path), the `listings`/`minted` packages
  (`minted` needs shell escape; neither gives per-line ids), Pygments'
  LaTeX formatter (fancyvrb's Verbatim can't carry our id scopes).
- **Token colours come from the theme palette** (keywords palette 1,
  numbers 2, strings 3, preprocessor 4; comments grey italic), so listings
  match the course's figures and stay colour-blind safe, instead of a
  Pygments style of their own.
- **Typewriter glyphs by code point, in OT1.** Figures compile in OT1,
  documents in T1 with Latin Modern; the listing selects OT1 typewriter in
  both, where every ASCII character is in its slot except the straight quote
  (13) and the grave (18), and `\ ` is a fixed-width space. Accented Latin-1
  letters go through inputenc (German comments work); anything else is an
  error naming the line, rather than a TeX failure.

## 2026-12-03: Phase 4: number lines

- **Interval notation is the input.** Sets are written as the agent writes
  them in text: `(-1, 3]`, `[0, inf)`, the German `]a, b[`, unions with `∪`
  (or `u`, `or`, a list), finite sets `{1, 2}`. Bounds are napkin
  expressions, so `-sqrt(2)` is placed exactly and labelled `-\sqrt{2}`
  where no tick says it already. YAML reads a leading `[` as a list, so the
  doc says to quote; an unquoted `[0, 1]` (a list of two numbers) is taken
  as the closed interval it looks like. *Rejected:* `{from, to, open}`
  objects (several times the tokens, and not how anyone writes a set),
  inequalities like `x > 2` as input (one more parser for what interval
  notation already says; the agent converts).
- **One set on the axis, several in rows.** A single set is drawn on the
  axis itself. Several sets (A, B and their intersection, to explain an
  inequality) get a labelled row each above the axis with dotted guides
  down to it, the textbook layout for solving `-1 < x < 3 ∧ x² ≥ 2`. A bound
  label too close to a tick label drops a line with a dotted leader instead
  of overlapping.
- **Tick spacing may be symbolic.** `ticks: pi/2` labels the multiples
  exactly (π/2, π, 3π/2) through SymPy; a plain number gives decimals.
- **Not covered:** sign charts (Vorzeichentabellen) are a `table`, not a
  number line.

## 2026-12-03: Phase 4: fields and phase portraits

- **One kind, three sources.** `field` takes exactly one of `f: [P, Q]`
  (any planar field or ODE system x' = P, y' = Q), `charges` (point charges)
  or `currents` (straight wires across the plane). They share the box, the
  integrator and the drawing; what differs is where lines start and how they
  are spaced. *Rejected:* separate kinds per figure type (three docs to read
  for one idea), a `potential` source (rare in the scripts; `f` with the
  gradient covers it).
- **Computed on paper, drawn by TeX.** Paths are integrated in cm inside the
  figure's box (RK4 on the field's direction, a fixed 0.5 mm step, all
  starts vectorised in NumPy), so spacing and step are even on the page
  whatever the axes' units. The result is plain TikZ over a pgfplots axis,
  compiled like every static figure, and the viewer shows that SVG with
  clickable ids. *Rejected:* computing in the browser (a second integrator
  in TypeScript to keep in step), matplotlib's streamplot (raster thinking,
  no ids, its own look).
- **Phase portraits are correct by construction.** Equilibria are found by
  Newton's method from a grid of starts and classified by the Jacobian's
  eigenvalues (saddle, node, focus, center); a click says kind and λ.
  Evenly spaced streamlines (matplotlib's cell grid: a line stops where it
  would come closer than a cell to another) start with each saddle's four
  separatrices and each node's straight-line directions, so the figure shows
  the structure, not just a texture. Cells next to a node or focus are free,
  so lines reach it; a closed orbit is drawn whole or not at all.
- **Field line density means something.** Point charges send lines in
  numbers ∝ |q| (one straight to an opposite neighbour) and equipotentials
  sit at equal steps of potential. B lines are contours of A_z in equal
  steps, so their density is |B| exactly; the arrowhead of a closed one sits
  at its bottom, away from the wire's label. Charges are 3D point charges in
  the plane through them, the textbook picture; line charges are not covered
  yet.
- **No sliders.** A field recompiles through TeX in about a second, too slow
  to follow a slider, so params are constants and the agent changes them
  with napkin_update.

## 2026-12-03: Phase 4: 3D geometry and sparse hit areas

- **geo3d projects in Python, draws plain TikZ.** The scene is projected
  orthographically with tikz-3dplot's view angles (`view: [θ, φ]`, default
  [65, 115]: x toward the viewer, y right, z up), so specs and figures read
  like the course scripts. Projecting ourselves instead of loading
  tikz-3dplot lets napkin place each label by the direction its vector
  points on paper, dash the hidden edges of a box by its face normals, and
  draw a cylinder's silhouette and back rim. A point's label goes into the
  widest gap between the arrows and lines that meet there. *Rejected:*
  three.js (a second scene description and no static export that matches
  the print figures; rotation by drag can come later as a renderer option),
  tikz-3dplot itself (no access to projected positions for labels).
- **Values are computed, never typed twice.** `cross: [a, b]` and
  `sum: [a, b]` are vectors, `span: [a, b]` is the parallelogram with area
  |a × b|, a plane through three points knows its coordinate form, a point
  given `{cyl: …}` or `{sph: …}` with a `frame` reports its coordinates and
  draws its local unit vectors. A click returns these as text.
- **Vector notation is a theme option.** `vectors: arrow | bold | plain`
  (a⃗, **a**, a), because scripts differ and one course is consistent. A
  label the agent writes is used as is.
- **Sparse elements are hit along their ink.** The viewer made the whole
  box of an element clickable, which is right for a resistor or a pin but
  wrong for a diagonal vector or a curve: its box covers its neighbours. An
  element that is wider and taller than 48 pt now gets a 10 px band along
  each stroke and one box per word of its label, and its selection halo
  traces the same outline. Compact elements keep their box.
- **No sliders yet.** Like `field`, a scene compiles through TeX; params are
  constants.

## 2026-12-03: Phase 4: transistor circuits, DIN arrows, Lcapy guards

- **Voltage arrows follow DIN 5489 with IEC symbols.** circuitikz drew them
  toward + (`voltage dir=RP`), which nobody caught because the examples had
  one arrow each. With `symbols: iec` napkin now uses `EF` (from + to −).
  Lcapy draws sources from their second node, which is right under RP but
  puts + at the wrong end under EF, so a source's voltage arrow gets `<`;
  circuitikz turns a source's current arrow along with it, which keeps it
  out of the + terminal as under RP. The rule for agents: + is at a part's
  first node, `i=` runs from the first node to the second, out of + on a
  source. Controlled sources use the DIN diamond with IEC symbols (Lcapy
  always picks the American one, whose ± marks EF would flip). `ieee`
  keeps RP and the ± marks. *Rejected:* drawing sources from their first
  node (moves every source's current arrow and label side as well).
- **Transistor stages and small-signal models are plain netlists.** Lcapy
  already draws Q, M and the controlled sources, so this row needed
  examples, a doc that says how they sit (`right` is the upright symbol,
  base 0.55 to the left) and the fixes below, not a new kind. *Rejected:*
  a `smallsignal` kind deriving the model from the transistor (the course
  draws the model by hand to teach it; a netlist is just as short).
- **Lcapy is guarded where it fails badly.** Its layout follows a graph's
  longest path and only notices a cycle of one edge, so contradictory hints
  of a certain kind appended to the path until the process ran out of
  memory; napkin patches that loop to stop at the first repeated node.
  What Lcapy prints about a size conflict (a wire that must be 0.55 long
  because a transistor fixes the distance) is captured and turned into an
  error naming the line and the length that fits. Values are only parsed
  while drawing, so a bad one (`r_{be}`) now reports its line instead of an
  internal error.

## 2026-12-03: Phase 4: sequential logic

- **A synchronous circuit is its excitation equations.** `flipflops` maps a
  flip-flop's name to its inputs (`Q1: {J: E and Q0, K: E and Q0}`); the
  keys pick the type (D, T, JK, clocked SR), and expressions may name the
  flip-flops, which is the feedback. This is how the course writes a
  counter or a state machine after the state table, so the agent copies
  it; `logic` stays one kind and `outputs` keeps working beside it. A click
  on a flip-flop gives Q⁺ from the characteristic equation, minimized over
  the signals it depends on (up to six), and warns when S = R = 1 can
  occur. *Rejected:* structural Verilog with netlistsvg (a new toolchain,
  and its layout is not a textbook drawing); a separate `sequential` kind
  (the gates are the same); deriving the circuit from an `fsm` table
  (encoding and minimization are what the student is meant to do).
- **The Huffman layout: gates, flip-flops, feedback over the top.** The
  flip-flops (circuitikz `flipflop` shapes, shrunk) stand in one column
  after the gates and are laid out like gates whose inputs are their pins,
  so the band layout carries over. Every flip-flop output that is used
  returns over the top to a rail left of the inputs; the topmost flip-flop
  gets the innermost loop, so the loops nest and never cross, and each rail
  is named under its corner. One clock line comes in under everything.
  J = K shares one gate tied to both pins. A shift register therefore comes
  out as a column rather than the usual row; that keeps one layout for
  every circuit. *Rejected:* a row layout for chains (a second layout for
  one figure type, and the agent would have to know when it applies).
- **Small closed shapes take clicks inside.** A flip-flop's scope also
  holds its output label, so it is not compact and got a band along its
  outline, which left the box itself dead. A sparse element now gets a box
  for each closed shape up to 96 pt (a body, a dot, an arrowhead) and
  bands only for strokes and large shapes.

## 2026-12-03: Phase 4: signal-flow graphs

- **Its own kind, `sfg`: branches with gains.** `branches` maps `x1 -> x2`
  (the DOT edge, as in `blockdiagram`) to the gain, an expression. That is
  how a signal-flow graph is written on paper and all Mason's rule needs.
  *Rejected:* a `blockdiagram` layout (its boxes carry the gains and sums
  have signs; in a signal-flow graph nodes are sums and branches carry the
  gains, so neither spec nor layout carries over).
- **Mason's gain formula is computed, not just drawn.** Forward paths and
  loops come from networkx (already installed with Lcapy, now declared),
  Δ from the sets of mutually non-touching loops, all in SymPy. A click on
  a node gives its transfer from the input; the last node lists P_k, Δ_k,
  L_i and Δ, in the order a textbook writes them. Past 24 loops the
  formula is left out rather than printed for pages.
- **The textbook layout: one line, arcs above and below.** A depth-first
  search from the input finds the branches that close loops; the rest is a
  DAG, ordered by longest path, so forward branches run left to right.
  Feedback arcs go below, forward branches that skip nodes above, a
  self-loop on top of its node; arcs on a side stack by span (a self-loop
  counts as a short one). Arcs are rounded trapezoids, not Bézier curves:
  a curve rises like a parabola and ran through the gain of the arc under
  it, while a trapezoid keeps a flat run a label's height above the next
  and leaves its node more steeply the higher it is, so arcs meeting at a
  node part. A node's name goes to a side no arc leaves from.

## 2026-12-03: Phase 4: digital filter structures

- **Its own kind, `filter`, computed from H(z) or the coefficients.** `H` in
  z (as `bode` takes it) or the lists `b` and `a`, and a `form`. napkin
  writes H in z⁻¹, normalizes a0 to 1, and builds the structure; the agent
  never places a delay or an adder. *Rejected:* drawing structures as
  `sfg` (the lectures draw them in block style with adders, triangles and
  z⁻¹ boxes, and a structure is fixed by the form, so placement need not
  be searched); as `blockdiagram` (its layout is a main line with loops,
  not a delay column with gains to both sides).
- **Five forms, the ones a DSP course draws.** FIR: the tapped delay line
  and its transposed form, horizontal. IIR: direct form II (the default,
  one delay column), direct form I (a delay column for x and one for y)
  and direct form II transposed, vertical, one row per delay. Feedback
  gains show −a_k, or the number itself. A zero coefficient has no gain
  and an adder with one input is left out, so `(1 + z^-2)/…` draws what
  the textbook draws. Cascade and parallel forms (second-order sections
  from the poles) are left for when a course needs them; up to 8 delays.
- **Every adder knows its sum.** The structures track what flows on each
  wire, so a click on an adder gives `w[n] = x[n] - a1*w[n-1] - …`, on a
  delay what it holds, on the output the difference equation and H(z).
  That is the step students get wrong when they read a structure.

## 2026-12-03: Phase 4: network graphs

- **`graph` reads the circuit's own netlist.** Every two-terminal part is a
  branch from its first node to its second (the reference direction of its
  current and voltage), wires and Lcapy's aliases (`0_1` is node 0) merge
  into one node, and that node is drawn at the centre of its positions in
  the schematic, so the graph looks like the circuit it came from. E and G
  count by their output pair; transistors are refused with a pointer to
  their equivalent circuit, since the graph of a three-terminal part is a
  modelling choice. `branches: {R1: [1, 2]}` gives a graph without a
  circuit. *Rejected:* Graphviz (a second layout engine, and its output
  does not resemble the schematic); a new edge-list syntax for netlists.
- **The layout of a bare graph is searched, not guessed.** Kamada–Kawai
  and, for a planar graph, a Tutte embedding with each face as the outer
  one; the candidate with the fewest crossings and nodes on branches wins,
  then the evenest branch lengths. A merged schematic node that lands on a
  branch triggers the same search. Kamada–Kawai alone drew the
  Wheatstone bridge with crossing diagonals.
- **Parallel branches arc into free space.** Of two, one stays straight and
  the other bends to the side with the wider angle at both ends (half that
  angle, 15° to 45°), so it neither leaves along a neighbour nor fills a
  face another pair bends into. Three or more fan out, and the drawing is
  stretched until there is room for their labels. Labels go where the
  measured room (to branches as drawn, arcs and their labels) is largest.
- **The default tree is a normal tree.** Voltage sources, capacitors,
  resistors, inductors, current sources last, as state-variable and
  modified-nodal methods want it; `tree` overrides it. A click gives a
  node's KCL, a tree branch's fundamental cut set as KCL, a link's
  fundamental loop as KVL (u or v by the theme), each with the clicked
  branch positive, and the counts n − 1 and b − n + 1. Tests check B·Qᵀ = 0
  for the loop and cut set matrices.
- **Slanted strokes are hit along their ink, however small.** A diagonal
  branch under 48 pt counted as compact, so its box, the whole square it
  spans, took clicks from its neighbours. An element is now compact only if
  none of its open strokes slants (thicker than 12 pt both ways) or is a
  long, shallow arc (over 48 pt, bending more than 3 pt). A closed path
  that dvisvgm ends with a stray moveto counts as closed.

## 2026-12-03: Phase 4: band diagrams

- **`band` compiles to a `plot` whose params are the physics.** n_i(T),
  E_g(T) (Varshni), V_bi, w, x_p, x_n are plot params in formula order, the
  band edges, quasi-Fermi levels, ρ, E and φ are plot curves. The browser
  recomputes all of it as the bias or temperature slider moves, and the
  static figure samples the same expressions, so there is one model.
  *Rejected:* a TikZ drawing from numbers computed once (sliders would need
  a server round trip per step); a device simulator (Poisson–drift–diffusion
  is far beyond what a lecture figure shows, and slow).
- **Textbook model, stated in the doc and refused outside it.** Boltzmann
  statistics, full ionization, an abrupt junction in the depletion
  approximation, low injection. Dopings at or above N_C/N_V (degenerate) and
  forward bias within 4·kT of V_bi (high injection, where w → 0) are errors
  naming the limit, checked at the slider's extremes. The Fermi level of a
  neutral region is kT·arsinh(N/2n_i), exact for any N, also near intrinsic.
- **Material data from one cited source.** Si, Ge, GaAs from the Ioffe NSM
  archive at 300 K (E_g, n_i, N_C, N_V, ε_r, χ, Varshni). Positions are
  relative to W_i with the tabulated n_i, so n·p = n_i² holds exactly; the
  tabulated n_i and √(N_C N_V)·e^(−E_g/2kT) differ by about 6 %, which moves
  W_C − W_F by under 2 meV. *Rejected:* computing n_i from N_C, N_V, E_g (a
  second, slightly different n_i than the one students look up).
- **The quasi-Fermi levels merge over a drawn diffusion length.** Real
  diffusion lengths are 10 to 1000 times the depletion width; drawn to scale
  the merge would be off the figure. The default L is a sixteenth of the
  widest depletion region, `L` overrides it, and the click text says so. The
  minority density is written as e^(U/U_T + s) + 1 − e^s, which stays
  positive at −2 V where 1 + (e^(U/U_T) − 1)·e^s cancels to zero.
- **Plot gained what band needed, for every plot.** `y.size` scales a
  panel's height (the bands are taller than the panels above them), `pos`
  places the label of a full-height line, `asinh`, `acosh`, `atanh` and the
  unit K are in both expression engines (conformance cases added).
- **The renderer picks JSXGraph by the data, not the kind.** A block whose
  data has `panels` is a plot, whatever its kind; the hardcoded list
  (`plot`, `bode`, `phasor`) left `band` blank in the viewer. Also, JSXGraph's
  dash 1 looked solid at 2.5 px, so `dotted` curves now use its round dots.

## 2026-12-03: Phase 4: Smith charts

- **pgfplots' `smithchart` library draws the chart; napkin computes what goes
  on it.** The grid, its labels and the (r, x) mapping are the library's (TeX
  Live has it; one `\usepgfplotslibrary` in napkin.sty). Points and paths are
  computed in the Γ plane and placed with `is smithchart cs`. The static
  figure is the viewer's figure, with clickable points, steps and circles,
  like `nyquist`. *Rejected:* the `plot` engine, which has no parametric
  curves and would redraw the grid as dozens of arcs; a slider for line
  length (one figure per step is what lecture scripts show).
- **Matching is a list of steps, each a closed-form map.** A line of the
  chart's z0 turns Γ by e^(−j4πl/λ); a line of another impedance turns Γ
  relative to its own impedance (a Möbius map), so a λ/4 transformer draws
  its own circle and lands on the formula's Z_in. A series element adds to
  z, a shunt element or stub to y, along t ∈ [0, 1], which is the constant
  r or g circle for a reactance. Steps follow each other; `from` starts a
  second solution in the next palette colour. A step's click text gives what
  it added (Δz, Δy) and where it ends, `matched` within |Γ| < 0.005.
- **Impedances are written the way engineers write them.** `100 + 50j`,
  `25 - j40`, `-j30`, `0`, `inf`, in Ω normalized by `z0` (50 by default, 1
  for normalized exercises); parts as `{L: 10nH}` at `f`. *Rejected:* `{re,
  im}` mappings as in `phasor` (longer, and not how a load is quoted).
- **The admittance grid is computed, not mirrored by the library.** Constant
  g circles and b arcs are sampled in Γ (Γ_y = −Γ_z), drawn dashed and
  light, so shunt moves are readable without a second axis; r/g target
  circles are grey, since the accent and the steps' first colour coincide.
- **Labels avoid the real axis.** A step's label sits on the outside of its
  bulge, at the first of 50 %, 40 %, 60 %, … along it that is clear of the
  real axis, where the chart's tick labels are.

## 2026-12-03: Phase 4: IC packages and more boards in `pinout`

- **An IC is a part with `board.style: dip`.** The same part file and schema
  as a dev board; the renderer draws a 300 mil DIP top view (notch up, pin-1
  dot, leads, numbers inside the body) whose size follows from the pin count,
  so a DIP part gives `rows` and no `size`. Pins are numbered counter-
  clockwise from pin 1 (left row down, right row up), as every datasheet does;
  boards opt in with `numbers: true` (the Pico prints its 1–40).
  `check_part` now insists that every pin is in exactly one row and that
  numbered rows are equally long, so a missing or doubled pin fails at load.
  *Rejected:* a separate `ic` component (same data, same clicks, same
  groups); SOIC/QFN outlines (lecture scripts show the DIP top view; another
  package is a `style` value away when one is needed).
- **A pin's id is for addressing, its `name` for printing.** Ids must be
  plain (`IN1N`, `GND13`), datasheet names need not be (`IN1−`, `3V3(OUT)`,
  seven `GND`s on the Pico); `name` defaults to the id. The click title adds
  the pin number. `tex_escape` maps U+2212 to `\textminus` for such names.
- **New parts: NE555, LM358, SN74HC00, Raspberry Pi Pico.** The DIP parts
  cite TI's current datasheets by section and table; the Pico's pin map is
  read from the image of Figure 2 in its datasheet (the text layer has no
  pin map), its GPIO limits from the RP2040 datasheet. Functions the SDK uses
  by default are marked as such in the summaries, not as separate groups.

## 2026-12-03: Phase 4: PCBs from KiCad files

- **napkin reads `.kicad_pcb` itself and draws it with TikZ.** A small reader
  (`server/src/napkin/kicad.py`) turns the KiCad 6+ S-expressions into
  absolute geometry: footprints with pads (rect, roundrect, oval, circle,
  trapezoid, chamfer, custom), tracks and arcs, vias, filled zones, board
  graphics and text. The figure is then like every other server figure:
  static, exportable, with `data-napkin-id` groups. *Rejected:* KiCanvas
  (WebGL only, so no static figure; not on npm; no hook for semantic ids or
  click events) and `kicad-cli` as a runtime dependency (hundreds of MB, and
  its SVG carries no ids). KiCad 5 files get a hint to save them in KiCad 6.
- **Checked against KiCad itself.** The example board is built by KiCad 7's
  Python API from library footprints (`components/pcb/examples/
  make-blinker.py`), passes DRC with no unconnected pads, and its pad
  positions, angles and nets as napkin reads them equal pcbnew's; the drawing
  was compared with `kicad-cli pcb export svg`.
- **A board is a file, read only where the user's files are.** `file` is a
  path, relative to `Env.files`: the working directory for `napkin serve`,
  the document's directory for `napkin render`, and None on a remote server,
  which answers with an error. *Rejected:* boards inline in the spec (8 parts
  are 40 KB, against principle 2).
- **Ids are KiCad's names.** Footprints by reference (`U1`), pads as `U1.8`,
  nets by name with only TeX- or XML-unsafe characters replaced and a leading
  `/` dropped (`+5V`, `VIN`). One id labels several groups where an element
  spans layers (a net's pour, tracks and vias each at their layer's depth).
- **Drawn as seen from the top, in KiCad's coordinates.** Millimetres with
  y down via the picture's axis vectors (`x=s cm, y=-s cm`), the board fitted
  to 12 cm. Front copper in KiCad's red, back copper paler blue, pours
  translucent, pads gold as in `pinout`; `highlight` gives palette colours and
  greys the rest. The silkscreen goes under the pads (on a board it never
  covers them), so a pad inside a footprint's outline stays clickable.
- **The origin sits at the frame's centre.** dvisvgm (`--exact-bbox`) counts
  a scaled or rotated glyph at the picture origin, because pgf transforms
  nodes with raw SVG; with the origin in a corner, every silkscreen label
  grew the page by a line.

## 2026-12-03: Plot ticks follow the sliders

- **A tick at an expression over the params moves with them.** The server
  sends each tick as `[position, label]` and adds the position's expression
  (`[1, "\\tau", "tau"]`) where it names a param; the browser evaluates it
  with the slider values, like points and lines, and moves the tick, its grid
  line and its label. Labels stay as they are: a symbolic label (`τ`) holds
  for every value, and a numeric tick has no param to follow. *Rejected:*
  documenting that ticks stay put, which leaves a `τ` tick beside a moved
  `x: tau` helper line, and re-rendering the plot on the server per move,
  which costs a round trip and doesn't work offline.

## 2026-12-04: Phase 5: an embed page for apps, offline

- **An app speaks the viewer protocol in the server's place.** The embed
  page (`web/renderer/src/embed.ts`) takes server messages and sends viewer
  messages, so an app relays the server's WebSocket when online and replays
  a saved `board` message offline, with the same code. Additions are
  small: `{"t": "ready"}`, a selection's `text` (as napkin_state words it,
  for apps that hand context to the agent themselves) and `snapshot()`.
  The viewer and the page share the glue (`protocol.ts`). *Rejected:* an
  API of its own for apps, and a page that dials the server itself (the
  app could then neither save boards nor see the selection).
- **Channels by what the host injects:** `NapkinHost.postMessage(json)` is
  what both Android mechanisms (`addJavascriptInterface`,
  `addWebMessageListener`) give a page; iOS has `webkit.messageHandlers`;
  a frame gets `postMessage`. HTML exports start through the same adapter,
  so an exported page in a WebView reports as well.
- **One file in the app:** `napkin-embed.html` inlines the standalone
  bundle and its CSS (KaTeX fonts as data URIs), 1.9 MB, written by the
  renderer build. *Rejected:* the PWA viewer from the server's origin with a
  service worker, whose cache the system may evict and which keeps the
  boards on the server. The bridge's online WebView stays as it was.
- **Compiled boards are an export format (`json`), not a new tool or
  command.** It is the session's `board` message: `napkin render doc.md -o
  doc.json` locally, `napkin_export` remotely. *Rejected:* `napkin
  compile`, which would duplicate `render`'s loading and error reporting.

## 2026-12-04: Distribution: GitHub only

- **napkin ships from its repository, not from package registries.** The
  plugin runs a clone (its `checkout` option), the remote server is built
  from the Dockerfile, and apps take `napkin-embed.html` from the web
  build. *Rejected for now:* PyPI and npm packages. `napkin` is taken on
  both, and a wheel alone would not help: the server needs TeX Live and the
  built viewer next to it, which the clone and the image already provide.

## 2026-12-05: Figures for books and apps from the command line

- **`napkin render --figures` renders a document's figures without its
  prose.** A PDF gets one page per figure, cropped to it (the `standalone`
  job the PDF export already uses for single blocks), so a LaTeX book
  includes a napkin figure with `\includegraphics[page=n]` and an app shows
  the same figure live from the `json` board. The book's text stays in the
  book, so neither output repeats it. *Rejected:* a separate `figures`
  format (the formats stay what the file is, the flag says what goes in),
  and writing the figures' TeX into the book (it would tie the book to
  napkin's macros and lose the content-hash cache).
- **`napkin catalog [kind]` prints what `napkin_catalog` returns.** Agents
  that write napkin documents headless, without the MCP server (a book or
  lesson writer in a batch job), read the kinds' docs the same way.

## 2026-12-06: Plots fit their view to the board's size

- **The plot block fits each board's view itself, on every size change;
  JSXGraph's resizing is off.** The view depends on the board's pixels
  (room for the tick labels, equal units), so a panel keeps the range it
  shows (grown by sliders, never shrunk) and its box is that range plus
  the label room at the current size. A board is drawn only once its host
  has a size. Found in an Android app: a WebView still laying out was a few
  pixels wide when the board arrived, and the label room computed for that
  width outgrew the data many times over. *Rejected:* JSXGraph's own
  resizing, which maps the first box onto the new size (or keeps the units
  and moves the origin), so a view computed too small stays wrong; and
  waiting a frame or a minimum size before drawing, which only narrows the
  window in which the host can still change.

## 2026-12-06: `eV` is a unit, counted in electronvolts

- **`0.3eV` and `50meV` are expression literals, and their value is in
  electronvolts (0.3, 0.05), not in joules.** Every other unit is SI and
  arithmetic is in base units; energies in semiconductor physics are
  given, computed and plotted in eV (band gaps, levels in a well,
  barriers), so a spec writes `E: 0.3eV` and the axis says eV. *Rejected:*
  joules (an axis of 1e-20 values, and every formula carrying `q`); plain
  numbers with an axis `unit: eV` (works, but the spec loses the unit the
  agent means, and `50m` reads as SPICE milli-something).

## 2026-12-06: Shown values, and SVGs that don't depend on the dvisvgm build

- **Without a unit, a value below 1 is shown as a plain number** (`0.8`,
  `2.5e-08`); with a unit, or from 1 up, SI prefixes stay (`300meV`,
  `4.7k`, `2.2M`). A slider at 0.8 read `800m`, which a student takes for
  metres and an agent can't tell from a length. *Rejected:* plain numbers
  for every unitless value (a gain of `2200000` reads worse than `2.2M`);
  e-notation throughout (`8e-01`).
- **napkin sorts the glyph outlines in dvisvgm's SVG** by font and
  character. Builds of dvisvgm write the font blocks in different orders,
  so the goldens failed on another TeX Live with identical drawings.
  *Rejected:* comparing goldens as sets of lines (the exported SVGs would
  still differ between machines).

## 2026-12-07: napkin checks its own layout

- **`napkin_show` and `napkin_update` warn about labels that overlap or
  that a line runs through** (`warning rc: label "−1" is crossed by b3`),
  and so do `napkin check` and `napkin render`. Agents rendered PNGs and
  looked at them to catch these, which costs a round trip, an image and
  often a revision. The check reads the figure napkin compiled anyway:
  in dvisvgm's SVG a label is one run of glyphs, named by the enclosing
  `data-napkin-id` and by its text, and a line is a stroke or a dark
  fill's outline. Glyph boxes are shrunk a little against lines (a label
  may touch one) and padded against other labels (glyphs may interleave).
  Pale grey strokes (grids) don't count, nor does a line an opaque fill
  drawn later hides (a label's background), and clip paths apply. A kind
  the browser draws (plot, phasor) is checked on its static figure, which
  has the same layout; slider moves aren't checked. pcb (positions from
  the board file), math and code opt out. *Rejected:* rasterising and
  counting overlapping pixels (needs a PNG decoder and two renders, and
  can't say which element a pixel belongs to); checking in the browser
  (only with a viewer connected, and the agent's answer can't wait for
  it); per-component collision estimates only (each kind would need its
  own, and raw TikZ none).
- **Glyph text comes from an atlas.** dvisvgm names glyphs `g<font>-<slot>`
  without saying which font, so a slot can't be read as a character. An
  atlas of the Computer Modern fonts, compiled once and cached like any
  figure, tells a figure's fonts apart by outline shape; slots then decode
  through the OT1, OML and OMS tables. *Rejected:* embedding fonts in the
  SVG (browsers dropped SVG fonts); wrapping every label in a marker (pgf
  draws tick labels itself, and raw TikZ wouldn't have them).

## 2026-12-07: components place their labels clear of what they draw

- **A label takes the clearest corner of its point, decided before
  compiling** (`napkin/placement.py`). A component hands over the lines it
  draws (in cm on the page), the frame and the labels so far; each label's
  candidates (TikZ anchors, in the component's order of preference, and
  for some kinds several points) are scored by the length of line through
  the text, the overlap with earlier labels and the share outside the
  frame, from a size estimated from the TeX. plot uses it for curve and
  point labels (the browser gets the anchor in the data), band to pick the
  end of each band its label goes to (replacing a gap rule that ignored
  label height), smith for steps (which also slide along their path) and
  points, geo3d for every placed label (a first pass records the lines).
  The layout check stays the judge of the compiled figure. *Rejected:*
  compile, check, move and recompile (a TeX run per try); force-directed
  layout (labels drift away from what they name, and results jump between
  renders).
- **Tick labels that curves cross sit on a white ground above them.** Axes
  through the origin (plot, phasor, pole-zero, root locus, Nyquist) move
  pgfplots' tick label layer above the plots. pgfplots' layers break the
  Smith chart's grid, so smith draws its real axis' labels itself, last.
- **Fixed geometry where a rule suffices:** feedback runs in logic start
  right of the output's name, Karnaugh loops run inside the widest corner
  number.

## 2026-12-07: apps show blocks in their own chat

- **`?inline=1` on the MCP URL and `GET /api/board?view=1&ids=…`.** An app
  that runs Claude Code headless (BadNotes) shows each figure where the
  agent made it, in the chat, with the embed page it already ships; a
  viewer link in the result would only tempt the agent to pass it on. The
  bridge sees `shown: a, b` in the stream and fetches exactly those blocks,
  compiled; the agent still only ever gets text. *Rejected:* returning the
  compiled board in the tool result (it would reach the agent: tokens and
  principle 2); a WebSocket relay per chat (a connection to keep alive for
  figures that are done once shown); MCP Apps (Claude Code headless has no
  MCP App host).

## 2026-12-10: venn; histograms and realizations in plot

- **venn takes what is known, not where the circles go.** `given: ["(A ∪
  B) ∩ C = ∅", "B ⊆ A"]` in the text's notation fixes which of the 2ⁿ
  regions exist; a deterministic search (pattern search over centres and
  radii on a sampled grid) finds circles where exactly those regions have
  area, forbidden ones with a margin, and the result is checked on a finer
  grid before it is drawn. Shading and labels are set expressions too, so
  "schraffieren Sie (A ∪ B) ∩ Cᶜ" is one line and can't shade the wrong
  lens. Up to three sets: beyond that circles can't show every region, and
  exam diagrams don't go there. *Rejected:* coordinates in the spec (the
  agent would place circles by hand and get tangencies wrong); a fixed
  layout per relation pattern (2⁸ cases for three sets, with subsets).
- **plot `bars` (histograms, bar charts), `marks` (a sequence as dots only)
  and the `dashdot` style.** Exams show MATLAB histograms next to a density,
  several realizations of a random sequence, and three conditional densities
  told apart by line style. Bars are rectangles from 0 under the curves, one
  id per set, coloured from the palette's end so they stay clear of the
  curves' first colours. *Rejected:* drawing histograms with `lines`
  (no fill, no legend entry, one id per edge).
- **A bare wire that skips main-line blocks gets a row of its own.** `x ->
  s` beside `x -> H -> s` (W = H(A) − A) used to run along the main line,
  through H, into the sum's top. Such a bypass is now a span like a
  branch without blocks: a row below the main line (above where feedback
  runs there), entering the sum from that side. A labelled wire into a sum
  also keeps 6 mm more, so its label clears the sum's sign.
- **Unicode in TeX: Greek, relations, arrows, set symbols, ☐ ☒ ✓.**
  napkin.sty maps them to math (`\DeclareUnicodeCharacter`), so a label or
  the prose of a document (exam transcriptions write `σ ≈ 0,5`, `☒`) needs
  no TeX spelling and pdflatex stays the engine. *Rejected:* LuaLaTeX with
  unicode-math (slower, another engine for one document mode).
- **plot: hollow points, and plots of points alone.** `open: true` draws a
  point as a hollow circle, the value a jump leaves, so a discrete CDF is
  its steps (curves with a `domain`) plus filled and hollow ends. A plot may
  hold only `points` (the support of a joint PMF); its y range is theirs.
- **A sum's north sign moves right when a west input has the top left;**
  an empty `x.label` (`""`) draws no label instead of the variable's name.

## 2026-12-10: markov; fill in plot

- **markov is its own kind, not an fsm mode.** A chain has probabilities
  where an automaton has inputs, no initial arrow, and a check worth having:
  numeric probabilities stay exact fractions, and a state whose probabilities
  do not sum to 1 is an error, which catches transcription slips. It reuses
  fsm's layout (fsm's `layout` now takes any graph with `states`, `edges`
  and an optional `initial`) and its edge drawing.
- **A matrix is read by its sums.** Columns summing to 1 mean next = Π p
  (the convention of TUM's Stochastische Signale), rows mean next = p Π;
  `stochastic` decides only when both hold for a non-symmetric matrix or an
  entry is symbolic.
- **`gap: [a, b]` draws a chain of unknown length** as fsm states with a ⋯
  pseudo-state between a and b; the edges a → b and b → a become two stubs
  each, labelled alike, under one id. That keeps the spec a real chain (its
  sums check) while the figure shows the generic state L.
- **`fill` shades under a curve** (hatched in TeX, tinted in the browser):
  `true` down to 0 over its domain, `[a, b]` only there (a probability under
  a density), or a curve's name for the area between them. A separate
  `areas` field was the alternative; fill on the curve needs no second copy
  of the expression.
- **Ticks print whole numbers below a million in full** (10000, not 1·10⁴),
  and pgfplots' own tick scaling is off: it put a stray `· 10^4` on the axis
  label. SI prefixes stay napkin's job.
- **`label: ""` keeps a curve out of the legend** (pgfplots `forget plot`):
  a density with a jump is drawn as pieces over domains, one named piece
  carries the legend entry, and the jump gets no vertical line.

## 2026-12-10: geo2d

- **A planar sketch is its own kind, not geo3d seen from above.** Field
  problems are drawn in the plane: charges at given positions, wires made of
  straight runs and arcs, an interface with the vectors on either side,
  dimension lines. geo3d has no arcs, dimensions, hatched edges or ⊙/⊗, and
  its projection and hidden-line logic would only be in the way. geo2d keeps
  geo3d's shape (name → spec sections, every name an id, coordinates by
  value, polar or by a point's name, two-pass label placement) so a spec
  reads the same.
- **An arc continues a path** (`{around: C, by: degrees}`): its radius is the
  distance from the point before, so a conductor that runs in, around and
  out is one path, one id and one arrow (`arrow: mid` sits on the arc when
  the straight runs are equal).
- **Server-rendered only** (TikZ → SVG, like venn and geo3d): nothing in a
  sketch moves, so a browser renderer would be a second copy to keep in
  step for no gain.

## 2026-12-11: filter in continuous time

- **`time: continuous` on `filter`, not a new kind.** Signals and systems
  courses draw an analog system as the same direct forms with integrators
  1/s in place of z⁻¹ (an exam asks for H(s) from such a structure). The
  structures, the coefficient handling and the click-through sums are the
  same; only the block, the signal names (x(t), ∫w(t)) and the variable of
  H change, so a flag keeps one code path. The output gives the
  differential equation that H(s)·sᴺ yields instead of a difference
  equation. *Rejected:* `blockdiagram` with 1/s blocks (its main-line
  layout tangles the feedback and feedforward taps of a direct form).

## 2026-12-11: blockdiagram: a second input chain

- **An input that starts a path through several names enters from the
  left.** Two samplers summed into one signal (`x1 -> M1 -> S`, `x2 -> M2 ->
  S`) put the second chain in a branch row; its input used to come in from
  above like a carrier, collide with the carrier and get pushed through the
  block below. Now it leads its row from the left, and a carrier whose block
  has a branch block right above it comes in from below.
