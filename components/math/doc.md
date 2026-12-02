# math: a LaTeX formula; \htmlId{name}{...} makes subterms clickable

Fields: `tex` (display math, KaTeX subset, no `$`), optional `labels`
(name → meaning, shown on click), `title`.

- Wrap anything the user may point at in `\htmlId{name}{...}`; a click
  reports `<id>/<name>`. Names: letters, digits, `_ . : -`.
- Use `\begin{aligned}...\end{aligned}` for several lines.
- Avoid packages KaTeX lacks (siunitx, tikz); write units as `\,\mathrm{ms}`.

```math
id: tau
tex: \htmlId{tau}{\tau} = \htmlId{R}{R}\,\htmlId{C}{C} = 1\,\mathrm{ms}
labels: {tau: time constant, R: series resistance, C: capacitance}
```
