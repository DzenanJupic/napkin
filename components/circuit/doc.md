# circuit: a schematic from a netlist; click a part, drag to select a region

Fields: `netlist` (Lcapy/SPICE lines), `notes` (part → role, on click), `highlight` (parts),
`labels` (both | names | values | none), `nodes` (label node names), `title`.

- Line: `name node node [value]; hints`. Value: SI suffixes (`4.7k`) or a symbol (`r_be`, no
  braces). Hints: `right` `left` `up` `down` (`right=2`: length), `v=$u_C$`, `i=$i$`, `l=...`.
  Nodes are names; `0` is ground, `0_1`, `0_2` are more ground-net nodes at other positions.
- Parts: R C L V I D SW, W (wire), P (port: open terminals), Q (`Q1 c b e npn`), M (`M1 d g s
  nmos`), opamp (`E1 out 0 opamp in+ in-`), controlled sources `E/G out+ out- ctrl+ ctrl- gain`.
- V, E: + at the first node. I, G push current into the first node. Arrows: v from + to −,
  i from the first node to the second, out of + on sources. Show a source's direction with i=.
- `Q…; right`/`M…; right` is the upright symbol: collector/drain up, base/gate 0.55 to the left.
- Positions must agree: a closed loop needs one `right` per `left`, one `up` per `down`; two
  parts down from one node collide (add a `W`). Supply: `W t vcc; down=0.4, vcc, l=$U_B$`.

```circuit
id: rc
netlist: |
  V1 1 0_1 5; down
  R1 1 2 1k; right
  C1 2 0 100n; down, v=$u_C$
  W 0_1 0; right
notes: {R1: limits the charging current}
```
