# plot: functions of one variable; params with a range become sliders

Fields: `x: [var, min, max]` (or `{var, min, max, label, unit}`), `f`
(name → expression, or `{expr, label}`), optional `params`, `points`,
`y: {min, max, label, unit}`, `title`.

- Expressions use math.js syntax: `U0*(1 - exp(-t/tau))`, `t < 0 ? 0 : 1`.
  Always write `*`. Literals take SI suffixes: `4.7k`, `100n`, `5ms`, `3.3V`.
  Functions: sin cos tan exp log ln log10 sqrt abs min max step rect tri
  sinc si atan2 hypot mod round floor ceil sign.
- `params`: a constant (`5V`) or a slider `[value, min, max]`. Slider moves
  reach you via napkin_state. Move one: napkin_update with
  `{params: {tau: {value: 2ms}}}`.
- `points`: name → `[x, y]` (expressions, follow sliders).
- Units from literals label the axes (`5ms` → `t / ms`); set `y.unit` for y.

```plot
id: rc
x: [t, 0, 5ms]
y: {label: u_C, unit: V}
params: {U0: 5V, tau: [1ms, 0.2ms, 2ms]}
f: {uC: {expr: U0*(1 - exp(-t/tau)), label: u_C}}
points: {tau: [tau, U0*(1 - exp(-1))]}
```
