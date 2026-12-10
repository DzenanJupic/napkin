# geo2d: planar sketches to scale: charges, wires, vectors, interfaces, dimensions

Sections are name → spec maps; every name is a clickable id. Coordinates: `[x, y]`, `{pol:
[r, φ°]}` (optionally `from: P`), a point's name, or a vector's name (its tip). Also `title`,
`params` (constants for expressions: `R*cos(pi/8)`), `scale` (cm per unit; default: fit).

- `points`: coordinates or `{at, label, mark, color}`; mark: dot | charge | open | out (⊙) |
  in (⊗) | none (the label alone, centred). Labels go where nothing else is drawn.
- `paths`: `{from, to}`, `{path: [P, Q, {around: C, by: 90}, …], closed}` (an arc about C,
  signed degrees) or `{circle: {center, radius}}`; `style` solid|bold|thin|dashed|helper,
  `arrow` end|start|both|mid|0.3 (share of the length), `label` (+ `label_at`), `hatch`
  left|right: ticks on that side of the direction it runs (a wall, a material's edge).
- `vectors`: `[dx, dy]` or `{from, to | dir, label, color, style, components}` (dashed legs).
  `dims`: `{from, to, label, offset}`: a |<->| dimension line, `offset` units to the left.
- `regions`: `{rect: [P, Q]}`, `{corners: […]}`, `{circle: {center, radius}}`; `fill`
  shade|hatch|white (covers)|none, `label` (at `label_at`). `texts`: `{at, text}` (TeX, centred).
- `angles`: `{at, from, to, label, right, radius}`; sides: a point, a vector, [dx, dy] or
  degrees (the smaller angle; `right: true`: the square). `frames`: `{at, right: x, up: y, out: z}`.

```geo2d
id: loop
points: {Q: {at: [1.5, 1], mark: charge, label: q}}
paths: {L: {path: [[-2, 0], [0, 0], {around: [0, 1], by: 180}, [-2, 2]], arrow: mid}}
dims: {d: {from: [0, 0], to: [0, 2], label: d, offset: -2.6}}
```
