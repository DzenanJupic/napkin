# blockdiagram: block diagrams (control loops, signal chains) from blocks and paths

Fields: `blocks` (name → TeX in a box, `sum`, `{sum: "+-"}` or `mul`), `paths`, optional
`labels`, `title`. napkin lays it out: you only say what connects to what.

- `paths`: DOT edge chains, `r -> e -> C -> G -> y`. The first is the main line, drawn
  left to right. Further paths add branches (drawn above or below) and feedback (drawn
  below, right to left, nested loops outside); a branch starts where its first name is.
- Names that aren't blocks are signals: one nothing leads to is an input, one that
  ends a path is an output, any other names its wire (`C -> u -> G`). `labels: {x: x(t)}`
  sets a signal's TeX (default: `x1` as x_1).
- `{sum: "+-"}`: one sign per input, in the order the inputs first appear in `paths`
  (Simulink's list of signs). Plain `sum` adds and draws no signs; `mul` multiplies.
- A box takes one input (join signals with a sum). Its TeX is math: `\frac{K}{1+sT}`.
- Ids: block names and signal names (inputs, outputs, named wires).

```blockdiagram
id: loop
blocks:
  e: {sum: "+-"}
  G: \frac{K}{s(1 + sT)}
paths:
  - r -> e -> G -> y
  - y -> e
```
