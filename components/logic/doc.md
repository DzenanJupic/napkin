# logic: gate diagram drawn from boolean functions

Fields: `outputs` (name → boolean expression), optional `inputs` (rails left to right;
default: the expressions' names, sorted), `title`.

- Expressions as in table: names, `0`, `1`, `not`, `and`, `xor`, `or`, parentheses.
  Each operator is one gate: `A and B and C` is a 3-input AND; `not (A or B)` is a
  NOR; any other `not` is a bubble at the gate input (a NOT gate where none takes it).
- The drawing follows the expression: write the form you want shown (minimal SOP from
  kmap, NAND-only, …). Operand order is top to bottom.
- An output used in another output is an internal signal: one gate, a labelled net,
  fan-out to every use. Use it to share a gate (`P` in the adder below).
- Symbols follow the theme: IEC boxes (`&`, `≥1`, `=1`) or IEEE shapes.
- Ids: inputs by name (rail and taps), named gates by name, others `g1, g2, …` in
  reading order. Clicking a gate tells you its expression.

```logic
id: fa
inputs: [A, B, Cin]
outputs:
  P: A xor B
  S: P xor Cin
  Cout: A and B or P and Cin
```
