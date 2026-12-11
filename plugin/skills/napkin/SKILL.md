---
name: napkin
description: When and how to show a figure with napkin while explaining electrical engineering (circuits, signals, transfer behaviour, formulas, board pinouts), and how to read what the user points at in it. Use when a figure would explain better than words, or when the user says "this", "that pin" or "here" about the napkin viewer.
---

# Explaining with napkin

napkin draws figures beside the chat from small text specs. The user can
click, select, drag and move sliders there; you get that back as text.

## When to draw

- A circuit is being discussed: draw it from a netlist rather than describing
  the topology in words. For an amplifier, draw the stage and then its
  small-signal model (controlled sources `G`/`E`) as a second circuit.
  Nodal or mesh analysis: `graph` from the same netlist shows the tree,
  and `loop`/`cutset` the fundamental loop or cut set you are writing.
- Behaviour over time or frequency (charging curves, filters, signals): a plot,
  with sliders for the parameters the user is curious about.
- A transfer function: `bode` (with sliders), `nyquist` for stability, `pz`
  for its poles and zeros, `rlocus` for a gain sweep. Write H(s) and let
  napkin compute the curves. A digital filter's structure (FIR, direct
  forms, transposed): `filter` from H(z) or `b`/`a`; the analog structure
  with integrators 1/s: `filter` with `time: continuous` and H(s).
- A control loop or signal chain: `blockdiagram`. Name the blocks, list the
  paths (`r -> e -> C -> G -> y`, `y -> e`); napkin lays it out. Mason's
  rule: `sfg` with branch gains (`x1 -> x2: G1`); napkin computes the
  transfer, and `highlight` walks through paths and loops.
- AC circuits: `phasor` for the phasor diagram. Give the parts, let sums
  (`U: {sum: [UR, UL]}`) close the polygon, mark φ with `angles`.
- Digital logic: `table` and `kmap` from a boolean expression (napkin finds
  the minimal groups), `logic` for its gate circuit, `timing` for buses and
  protocols (WaveDrom's WaveJSON), `fsm` for a state machine from its state
  table (step through a run with `active`). Counters, registers and the
  circuit of an `fsm`: `logic` with `flipflops` from the excitation
  equations.
- Firmware, HDL or scripts under discussion: `code`, with the lines you talk
  about highlighted; move the highlight with `napkin_update` as you go.
- Inequalities, domains, solution sets: `numberline` in interval notation
  (`"(-inf, -1) ∪ [2, inf)"`); show A, B and the result as rows.
- Events and sets: `venn` from what is known (`given: ["(A ∪ B) ∩ C = ∅"]`);
  napkin places the circles, `shade` hatches a set expression. Histograms:
  `plot` with `bars`; realizations of a random sequence: `stem` + `marks`; a
  probability as an area: `fill: [a, b]` on the density. Markov chains: `markov`
  from `P` or the matrix (rows that are numbers must sum to 1).
- ODE systems and fields: `field`. Phase portraits from x' = P, y' = Q
  (`streamlines: true`; napkin finds and classifies the equilibria), E field
  lines of `charges`, B lines around `currents`.
- Planar setups drawn to scale: `geo2d` for point charges, wires with arcs
  (Biot-Savart), field vectors at a material interface (`hatch` marks the
  edge), dimension lines, angles, ⊙/⊗ frames and conductors.
- Vectors in space, planes, cross products, cylindrical or spherical
  coordinates, Gaussian surfaces: `geo3d` (`cross: [a, b]` is computed, a
  point with `frame: spherical` shows r, θ, φ and its unit vectors).
- Semiconductors: `band` for the band diagram of a doped crystal or a pn
  junction from its dopings (`p`, `n` in cm⁻³), with a `bias` or `T` slider
  and `panels` for charge, field and potential; napkin computes V_bi and w.
- RF matching and transmission lines: `smith` with the load in Ω and the
  matching `steps` (line, stub, series or shunt part); napkin computes every
  move and says when it is matched.
- A derivation the user should be able to point into: math with `\htmlId`
  on the parts you will talk about.
- "Which pin…" questions about a supported board or IC (the catalog lists them):
  the pinout.
- A KiCad board the user works on: `pcb` with its `.kicad_pcb` `file` (napkin
  on their machine only); `highlight` the nets or parts you talk about, `focus`
  to crop to them. The user's clicks name footprints, pads (`U1.8`) and nets.

Don't draw for a one-line fact, and don't draw the same figure twice: change
it with `napkin_update` (highlight a pin, move a slider, add a curve).

## How

1. `napkin_catalog` once per kind you haven't used in this conversation,
   then send the smallest spec that says it. Name ids after what you will
   talk about (`R1`, `tau`, `GPIO9`): the user's clicks come back with them.
2. After `napkin_show`, say what to look at, not what the figure shows. If it
   returns a link, give it to the user once. A `warning` names labels that
   overlap or are crossed by a line: fix it with `napkin_update`. napkin checks
   the layout itself, so never export an image to look at a figure.
3. A longer explanation is a document: Markdown prose with blocks, one
   `napkin_show`. It replaces the board; `napkin_export` turns it into PDF or
   HTML when the user wants to keep it.

## Reading the user's pointer

The plugin attaches the selection to the user's next message when it
changed. When they refer to the figure and nothing is attached, call
`napkin_state`. Questions typed in the viewer may arrive as `<channel>`
messages from napkin: answer them in the chat.
