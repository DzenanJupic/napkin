# fsm: a state diagram (Moore, Mealy or automaton) from its state table

Fields: `transitions` (state → {input: cell}), optional `outputs`, `initial`, `accepting`,
`active`, `layout`, `at`, `title`. napkin lays it out and draws it with TikZ automata.

- Cells: `S1` (next state) or `S1/0` (Mealy: next state/output, on the arrow).
  Moore: no output in the cells; `outputs: {S0: 0, S1: 1}` shows it in the state.
- Names are letters, digits and `_` (`S0` is typeset S₀). Quote binary codes: `"01"`.
- `initial`: default the first state. `accepting: [S2]` draws double circles.
- `active: S1` fills the current state; step through a run with napkin_update.
- `layout: row` puts the states in one line (default: a ring, ordered so connected
  states sit side by side). `at: {S0: [0, 0], S1: [1, 0], …}` places them on a grid.
- Ids: states `S0`, edges `S0-S1` (all inputs from S0 to S1 share one arrow).

```fsm
id: det
title: Mealy detector for 101
transitions:
  S0: {0: S0/0, 1: S1/0}
  S1: {0: S2/0, 1: S1/0}
  S2: {0: S0/0, 1: S1/1}
```
