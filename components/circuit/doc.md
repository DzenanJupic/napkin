# circuit: a schematic from a netlist; click a part, drag to select a region

Fields: `netlist` (Lcapy/SPICE lines), optional `notes` (part → role,
shown on click), `highlight` (parts in accent colour), `labels`
(both | names | values | none), `nodes` (label node names), `title`.

- Line: `name node node [value]; hints`. Value takes SI suffixes (`4.7k`,
  `100n`). Hints: `right` `left` `up` `down` (`right=2` for length),
  `v=$u_C$`, `i=$i$`, `l=...` label. Nodes are names; `0` is ground.
- Parts: R C L V I D (diode), Q (`Q1 c b e npn`), M (`M1 d g s nmos`),
  E opamp (`E1 out 0 opamp in+ in-`), SW, W (wire, no value).
- Every node needs a consistent position: a closed loop needs one
  `right` for each `left` and one `up` for each `down`.
- Use `W` wires with hints to route around; `0_1`, `0_2` are extra
  ground-net nodes at other positions.

```circuit
id: rc
netlist: |
  V1 1 0_1 5; down
  R1 1 2 1k; right
  C1 2 0 100n; down, v=$u_C$
  W 0_1 0; right
notes: {R1: limits the charging current}
```
