# blockdiagram: block diagrams (control loops, signal chains) from blocks and paths

Fields: `blocks` (name → TeX in a box, `sum`, `{sum: "+-"}` or `mul`), `paths`, optional
`labels`, `groups`, `title`. napkin lays it out: you only say what connects to what.

- `paths`: DOT edge chains, `r -> e -> C -> G -> y`. The first is the main line, drawn
  left to right. Further paths add branches (drawn above or below) and feedback (drawn
  below, right to left, nested loops outside); a branch starts where its first name is,
  an input that starts one (`x2 -> M2 -> s`) from the left, a carrier (`c -> M`) above.
- Names that aren't blocks are signals: inputs (nothing leads to them), outputs (they end
  a path) or wire names (`C -> u -> G`); `labels: {x: x(t)}` sets their TeX (`x1`: x_1).
- `{sum: "+-"}`: one sign per input, in the order the inputs first appear in `paths`
  (Simulink's list). Plain `sum` adds, no signs; `mul` multiplies (an input twice: x²).
- A box takes one input (join signals with a sum); its TeX is math: `\frac{K}{1+sT}`.
- `groups: {h: {blocks: [G, s], label: h(t)}}` frames a subsystem. Ids: blocks, signals, groups.

```blockdiagram
id: loop
blocks:
  e: {sum: "+-"}
  G: \frac{K}{s(1 + sT)}
paths:
  - r -> e -> G -> y
  - y -> e
```
