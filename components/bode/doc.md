# bode: Bode diagram (|H| in dB, arg H in degrees) of H(s); params with a range become sliders

Fields: `H` (an expression in `s`, or name → expression for several), optional `params`,
`w: [min, max]` in rad/s or `f: [min, max]` in Hz (default: a decade beyond the corner
frequencies), `phase` (default true), `lines` (in the magnitude panel), `title`.

- H is a ratio of polynomials in `s` times `exp(-s*T)` delays: `K/(1 + s*T)`,
  `w0^2/(s^2 + 2*D*w0*s + w0^2)`. Always write `*`. A polynomial of degree > 2 with params
  must be written as a product of first- and second-order factors.
- `params` as in plot: a constant (`1k`, `2*pi*50`) or a slider `[value, min, max]`;
  napkin_update `{params: {D: {value: 0.7}}}`. Moves and probes reach you via napkin_state.
- Curve ids: `mag`, `phase`; with several H: `<name>_mag`, `<name>_phase`.
- `lines`: `{x: w0, label: \omega_0}` marks a frequency, `{y: -3}` a level in dB.
- Phase is continuous (no wrapping), so it shows -270° for three lags.

```bode
id: pt2
H: 1/(1 + 2*D*s/w0 + (s/w0)^2)
params: {w0: 1k, D: [0.2, 0.05, 1.5]}
lines: {w0: {x: w0, label: \omega_0}}
```
