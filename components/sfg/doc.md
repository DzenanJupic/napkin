# sfg: signal-flow graphs (Mason) from branches and their gains

Fields: `branches` (`x1 -> x2` → gain), optional `labels` (node → TeX), `highlight`
(chains like `x2 -> x3 -> x2`, drawn in the accent colour), `title`.

- Gains are expressions: `G1`, `-H2`, `1/s`, `0.5`, `K/(s + a)`. One branch per pair of
  nodes: add parallel gains into one.
- The node no branch leads to is the input. All nodes sit on one line so that forward
  branches run left to right; feedback arcs go below, forward branches that skip nodes
  above, self-loops (`x2 -> x2`) on top.
- Mason's gain formula is computed: a click on a node gives its transfer from the input,
  on the last node also the forward paths P_k, loops L_i, Δ and Δ_k.
- Ids: nodes by name, branches as `x1-x2`. Walk through paths and loops by changing
  `highlight` with napkin_update.

```sfg
id: loop
branches:
  R -> e: 1
  e -> y: G
  y -> e: -H
  y -> C: 1
labels: {R: R(s), C: C(s)}
```
