# tikz: raw TikZ, the escape hatch for figures no component covers yet

Fields: `tikz` (the picture's body; `\begin{tikzpicture}` is optional),
optional `labels` (id → meaning, shown on click), `title`.

- Prefer a component: this costs more tokens and nothing is checked. A raw
  pattern used twice should become a component.
- Clickable parts: `\begin{scope}[napkin id=P] ... \end{scope}`.
- Loaded: circuitikz, pgfplots, TikZ libraries calc, positioning,
  arrows.meta, angles, quotes, decorations.pathreplacing/.markings,
  patterns. Colours: `napkinaccent`, `napkinhelper`, `napkinc0`… (theme).
- Compute coordinates (`(60:2)`, `calc`); never place by eye.

```tikz
id: circle
tikz: |
  \draw[->] (-1.5,0) -- (1.6,0); \draw[->] (0,-1.5) -- (0,1.6);
  \draw[napkinhelper] (0,0) circle (1);
  \begin{scope}[napkin id=P]
    \fill (60:1) circle (1.5pt) node[above right] {$P$};
  \end{scope}
labels: {P: point at angle x on the unit circle}
```
