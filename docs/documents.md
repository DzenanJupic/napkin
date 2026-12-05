# document: Markdown with napkin blocks, a theme, and prose between them

A document is Markdown. Fenced code blocks whose info string is a kind
(```` ```plot ````) are blocks; their body is YAML. Everything else is prose,
with `$inline$` and `$$display$$` math. Showing a document replaces the board.

Front matter sets the title and the theme (the course's drawing conventions):

```yaml
---
title: Trigonometrie
theme: din            # or a mapping: {preset: din, axes: box}
---
```

| Field | Values | Default | `din` |
|---|---|---|---|
| `symbols` | `iec` (DIN EN 60617), `ieee` | iec | iec |
| `voltages` | `curved`, `straight` voltage arrows | curved | straight |
| `decimal` | `point`, `comma` | point | comma |
| `units` | axis labels `t / ms` (`slash`) or `t in ms` (`in`) | slash | in |
| `axes` | plots `box` (framed, grid) or `middle` (through the origin) | box | middle |
| `vectors` | vector labels `arrow` (a⃗), `bold`, `plain` | arrow | arrow |
| `palette`, `accent`, `helper` | `#rrggbb` colours (curves, emphasis, helper lines) | Okabe–Ito | black first |

Open one from disk with `napkin_show(path=…)` and save the board with
`napkin_export(format="md", path=…)`; `napkin render doc.md -o doc.pdf`
renders it without an agent. With `--figures`, only the figures are
rendered, without the prose: a PDF then has one page per figure, cropped
to it, for `\includegraphics[page=n]` in a LaTeX book, and a `json` board
holds only the figures (the book's text stays in the book).
