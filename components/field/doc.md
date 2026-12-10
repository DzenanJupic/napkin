# field: vector fields and phase portraits; field lines of charges and currents

One source: `f`, `charges` or `currents`. Also `x`, `y` (`[var, min, max]`, `[min, max]` or
`{var, min, max, label, unit, ticks}`), `params` (constants), `title`, `axes` (box middle none).

- `f: [P, Q]`: x' = P, y' = Q. `through`: name → `[x, y]` (or `{at, label, color}`), the
  trajectory through it. `streamlines: true` (or a density, 1.5), separatrices first. `arrows`:
  scaled | unit | none. `nullclines: true` dashes x' = 0, y' = 0. `aspect: equal | auto`.
  Equilibria `eq1`, … by x (Jacobian; filled = stable, click: kind, λ); `equilibria: false`.
- `charges`: name → `{at: [x, y], q}`. Field lines leave + charges, as many as ∝ q (`lines`: 16
  from the largest, 0 none), end on − ones. `equipotentials`: 6 per sign in equal steps, or false.
- `currents`: name → `{at, i}`, wires (i > 0 out of the plane, ⊙). B lines in equal flux steps
  (`lines`: 8): their density is |B|. Omit x, y to fit the view. Always write `*`.
- `region: [[x, y], …]`: drawn only inside; sources outside are images (computed, not drawn).
  `walls`: name → `{from, to}` | `{path}` (+ `label`), conductors, bold. Ids: source, wall,
  through names, eq1…, streamlines, arrows, nullclines, lines, equipotentials.

```field
id: osc
x: [x, -3, 3]
y: [v, -3, 3]
f: [v, -x - 0.5*v]
streamlines: true
through: {A: [2.5, 0]}
```
