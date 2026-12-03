# geo3d: vectors, lines, planes, angles and solids in space

Sections are name → spec maps; every name is a clickable id. Coordinates: `[x, y, z]`,
`{cyl: [ρ, φ°, z]}`, `{sph: [r, θ°, φ°]}`, a point's name, or a vector's name (its tip). Also
`title`, `params`, `view: [θ, φ]` (tikz-3dplot, default [65, 115]), `axes: false | {length, labels}`.

- `points`: coordinates or `{at, label, frame}`; `frame: cylindrical | spherical` draws ρ/φ/z or
  r/θ/φ and the local unit vectors at the point.
- `vectors`: `[x, y, z]` or `{from, to | dir | cross: [a, b] | sum: [a, b], label, color, style:
  normal|bold|thin, components: true}`. A cross product or sum is computed; a click reports it.
- `lines`: `{from, to}`, `{path: […]}` or `{point, dir, t: [t0, t1]}`; `style: helper` (default,
  dashed) | solid | dashed | bold.
- `planes`: `{span: [a, b]}` (the parallelogram, area |a × b|), `{through: [P, Q, R]}`,
  `{point, normal, size}` or `{corners: […]}`; a click gives the coordinate form.
- `angles`: `{between: [a, b], label}` at the first vector's start; a click gives the degrees.
- `solids`: `{box: [corner, corner]}`, `{cylinder: {center, radius, height}}`, `{sphere: {center,
  radius}}`; hidden edges dashed. Labels are LaTeX; vectors get `\vec` (theme `vectors`).

```geo3d
id: cross
vectors: {a: [2, 0.3, 0], b: [0.4, 1.6, 0], n: {cross: [a, b], color: accent}}
planes: {A: {span: [a, b]}}
angles: {phi: {between: [a, b], label: \varphi}}
```
