# plot: functions of one variable; params with a range become sliders

Fields: `x: [var, min, max]` or `{var, min, max, label, unit, ticks}`, `f`
(name → expression, or `{expr, label, style, color, at, domain}`), optional `params`,
`points`, `lines`, `y: {min, max, label, unit, ticks}`, `legend`, `axes`, `title`.

- Expressions: math.js syntax, always write `*`: `U0*(1 - exp(-t/tau))`,
  `t < 0 ? 0 : 1`. SI literals (`4.7k`, `5ms`, `3.3V`) also label the axes.
  Functions: sin cos tan exp ln log10 sqrt abs min max atan2 hypot mod step rect sinc.
- `params`: a constant (`5V`, or an expression of earlier params) or a slider
  `[value, min, max]`. Moves reach you via napkin_state; move one with
  napkin_update `{params: {tau: {value: 2ms}}}`.
- `points`: name → `[x, y]`. `lines`: name → `{x: v}`, `{y: v}` or `{from: [x, y],
  to: [x, y], style: dim, label: T}` (helper | dim | solid). Both follow sliders.
- `ticks: [pi/2, pi]` are typeset; `at: x` labels a curve instead of a legend;
  `style`: solid dashed dotted thin bold; `axes`: box | middle. Quote TeX in `{}`.

```plot
id: rc
x: [t, 0, 5ms]
y: {label: u_C, unit: V}
params: {U0: 5V, tau: [1ms, 0.2ms, 2ms]}
f: {uC: {expr: U0*(1 - exp(-t/tau)), label: u_C}}
lines: {tau: {x: tau, label: \tau}}
```
