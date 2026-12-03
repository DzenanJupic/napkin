# logic: gate diagrams from boolean functions; flip-flops make it synchronous

Fields: `outputs` (name → boolean expression), `flipflops` (name → excitation), optional
`inputs` (rails left to right; default: the expressions' names, sorted), `clock`, `title`.

- Expressions as in table: names, `0`, `1`, `not`, `and`, `xor`, `or`, parentheses. Each
  operator is one gate: `A and B and C` is a 3-input AND, `not (A or B)` a NOR; any other
  `not` is a bubble at the gate input. Write the form you want drawn (minimal SOP from kmap,
  NAND-only, …); operands go top to bottom.
- An output used in another expression is an internal signal: one gate, a labelled net.
- `flipflops`: `Q0: {D: …}`, `{T: …}`, `{J: …, K: …}` or `{S: …, R: …}`; the keys pick the
  type. Expressions may use the flip-flops' names: those outputs return over the top as
  rails. One clock line (`clock`, default `clk`, rising edge) reaches all; J = K share a gate.
- Symbols follow the theme: IEC boxes (`&`, `≥1`, `=1`) or IEEE shapes.
- Ids: inputs, flip-flops, named gates and the clock by name, other gates `g1, g2, …` in
  reading order. A click on a gate gives its expression, on a flip-flop its next state Q⁺.

```logic
id: cnt
inputs: [E]
flipflops:
  Q0: {T: E}
  Q1: {T: E and Q0}
outputs: {C: E and Q0 and Q1}
```
