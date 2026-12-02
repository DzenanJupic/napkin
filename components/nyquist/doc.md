# nyquist: Nyquist plot (locus of H(jω) in the complex plane) of H(s)

Fields: `H` (an expression in `s`, or name → expression for several), optional `params`
(constants; a slider uses its value), `w: [min, max]` in rad/s (default: a decade beyond the
corner frequencies), `negative` (draw ω < 0 dashed, default true), `title`.

- H as in bode: `K/((1 + s)*(1 + s/2)*(1 + s/5))`, `exp(-s*T)/(1 + s)`. Always write `*`.
- The arrow shows increasing ω. The critical point −1 is marked; its id is `crit`.
- Ids: the locus is `H` (or each name); clicks reach you via napkin_state.
- Poles on the imaginary axis (integrators): set `w` so the locus stays in view.

```nyquist
id: loop
H: K/((1 + s)*(1 + s/2)*(1 + s/5))
params: {K: 4}
```
