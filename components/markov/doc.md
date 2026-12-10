# markov: the transition graph of a Markov chain, from its probabilities or its matrix

Fields: `P` (state → {next state: probability}) or `matrix` with `states`, optional
`stochastic`, `states`, `gap`, `active`, `layout`, `at`, `title`. Layout and drawing as in fsm.

- Probabilities: `2/3` (drawn as a fraction), `0.5`, or TeX like `p`, `1-p`. They stay exact:
  a state whose probabilities are all numbers must sum to 1, else it is an error (so a
  transcription slip shows). `0` draws no edge.
- `matrix: [[2/3, 1/2], [1/3, 1/2]]` with `states: [0, 1]`: columns that sum to 1 mean
  next = Π p (Π_ij = P(j → i)), rows that sum to 1 mean next = p Π; say `stochastic: columns`
  or `rows` if both do or an entry is symbolic.
- `layout: row` puts the states in one line (default: a ring); `states` sets the order.
- `gap: [2, L]` draws a long chain: ⋯ between neighbours 2 and L of the row, and their
  edges as stubs into it (`P: {2: {L: 1/3}, L: {2: 1/2}}`).
- Click a state: its transitions and, for a numeric chain, its stationary probability.
- Ids: states by name, edges `0-1` (from-to), loops `1-1`.

```markov
id: weather
title: Wetter
P:
  S: {S: 0.7, R: 0.3}
  R: {S: 0.4, R: 0.6}
```
