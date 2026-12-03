# smith: Smith charts of impedances and their matching steps, computed

Fields: `points` (name → impedance in Ω), optional `steps`, `z0` (Ω, default 50; 1 for
normalized values), `f` (for L and C values), `circles`, `admittance`, `title`.

- Impedances: `100 + 50j`, `25 - j40`, `0` (short), `inf` (open).
- `steps`: name → one move, in order, from the first point toward the generator:
  `{line: 0.1}` (λ; with `z0: 70.7` a line of another impedance), `{series: -j30}`,
  `{shunt: {C: 2pF}}` (or `{L: 10nH}`, `{R: 10}`; needs `f`), `{stub: short, length: 0.125}`
  (or `open`). `from: ZL` starts a step elsewhere (a second solution); `label` is TeX.
- `circles`: `vswr` (|Γ| of the first point), `r1`, `g1`, `r0.5`, …: where a series or
  shunt element moves. `admittance: true` adds the admittance grid (dashed).
- napkin computes every path and point; a click gives z, y, Γ, VSWR and return loss, on a
  step what it added and where it ends (`matched` at the centre).
- Ids: the point, step and circle names.

```smith
id: stub
points: {ZL: 100 + 50j}
steps:
  d: {line: 0.1988}
  B: {stub: short, length: 0.125}
circles: [vswr, g1]
admittance: true
```
