# plot: functions of one variable, sequences and Diracs; params with a range become sliders

Fields: `x: [var, min, max]` or `{var, min, max, label, unit, ticks, log}`, `f`
(name → expr, or `{expr, label, style, color, at, domain, stem, marks, fill}`), optional `params`,
`points`, `lines`, `arcs`, `impulses`, `bars`, `y: {min, max, label, unit, ticks, log, size}`, `legend`,
`axes` (box|middle), `aspect` (equal), `title`. `panels: [{y, f, points, lines, …}, …]` stack over one x axis.

- Expressions: math.js syntax, always write `*`: `U0*(1 - exp(-t/tau))`, `t < 0 ? 0 : 1`.
  SI literals (`4.7k`, `5ms`) label the axes. sin cos exp ln log10 sqrt abs atan2 step rect sinc.
- `params`: a constant (`5V`, or an expression of earlier params) or a slider `[value, min,
  max]`. Moves reach you via napkin_state; napkin_update `{params: {tau: {value: 2ms}}}`.
- `points`: name → `[x, y]` or `{x, y, label, open}` (`open`: hollow, a jump's end). `lines`:
  `{x: v}`, `{y: v}` or `{from, to}` + `label style color side pos` (helper dim solid arrow); `arcs`.
- `stem: true`/`T`: a sequence (`marks`: dots only); `fill: true|[a, b]|g`: hatched area to 0 or to g;
  `impulses` → `[at, w]`; `bars` → `{edges|at, heights}`; `ticks: [pi/2, tau]` follow sliders; `at: x`
  labels a curve, `label: ""` keeps it out of the legend; `style`: solid dashed dotted dashdot thin bold.

```plot
id: rc
x: [t, 0, 5ms]
y: {label: u_C, unit: V}
params: {U0: 5V, tau: [1ms, 0.2ms, 2ms]}
f: {uC: {expr: U0*(1 - exp(-t/tau)), label: u_C}}
lines: {tau: {x: tau, label: \tau}}
```
