# field: vector fields and phase portraits; field lines of charges and currents

One source: `f`, `charges` or `currents`. Also `x`, `y` (`[var, min, max]`, `[min, max]` or
`{var, min, max, label, unit, ticks}`), `params` (constants), `title`, `axes` (box middle none).

- `f: [P, Q]`: x' = P, y' = Q over the axis variables. `through`: name → `[x, y]` (or `{at,
  label, color}`), the trajectory through it. `streamlines: true` (or a density, 1.5): evenly
  spaced, separatrices first. `arrows`: scaled | unit (direction field) | none; default scaled
  alone, unit with `through`, none with streamlines. `nullclines: true` dashes x' = 0, y' = 0.
- Equilibria are found and classified (Jacobian): `eq1`, `eq2`, … by x, filled = stable; a click
  tells kind and λ. `equilibria: false` hides them. `aspect: auto` unless the spans are alike.
- `charges`: name → `{at: [x, y], q}`. Field lines leave + charges, as many as ∝ q (`lines`: 16
  from the largest), and end on − ones. `equipotentials`: 6 per sign in equal steps, or false.
- `currents`: name → `{at, i}`, wires across the plane (i > 0 out of it, ⊙). B lines in equal
  flux steps (`lines`: 8): their density is |B|. Omit x, y to fit the view. Always write `*`.
- Ids: through and source names, eq1…, streamlines, arrows, nullclines, lines, equipotentials.

```field
id: osc
x: [x, -3, 3]
y: [v, -3, 3]
f: [v, -x - 0.5*v]
streamlines: true
through: {A: [2.5, 0]}
```
