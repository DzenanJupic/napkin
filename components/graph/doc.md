# graph: the graph of a network: tree, fundamental loops and cut sets

Fields: `netlist` (the circuit's, as in circuit) or `branches` (name → [from, to]),
optional `tree` (its branches), `loop` (a link), `cutset` (a tree branch), `title`.

- From a netlist every two-terminal part is a branch, oriented from its first node to its
  second (the reference arrow of its current and voltage); wires and aliases (`0_1`)
  merge into one node, drawn where the schematic has it. E and G count by their output;
  transistors need their equivalent circuit. `branches` draws a graph without a circuit.
- The default tree is a normal tree: voltage sources, capacitors, resistors, inductors,
  current sources last. Tree branches are bold, links dashed.
- `loop` draws a link's fundamental loop, `cutset` a tree branch's fundamental cut set in
  the accent colour.
- A click on a node gives its KCL, on a tree branch its cut set's KCL, on a link its loop's
  KVL, with the branch's own direction positive. Ids: nodes and branches by name.

```graph
id: g
netlist: |
  V1 1 0_1 ; down
  R1 1 2 ; right
  C1 2 0 ; down
  W 0_1 0 ; right
loop: R1
```
