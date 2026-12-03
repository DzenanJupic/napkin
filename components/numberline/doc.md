# numberline: number lines with intervals, unions and points

Fields: `sets` and/or `points`, optional `var` (default x), `range`, `ticks`, `title`.

- `sets`: name → interval notation, quoted (YAML reads `[` as a list): `"(-1, 3]"`,
  `"[0, inf)"`, `"]a, b["` (open), unions `"(-inf, -1) ∪ [2, inf)"` or a list, finite
  sets `"{1, 2}"`, or `{set: …, label: …}`. Bounds are expressions: `-sqrt(2)`, `pi/2`.
- One set is drawn on the axis; several get a row each, labelled, with guides to the
  axis: show A, B and their intersection to explain an inequality.
- `points`: name → value or `{at, label, open}`.
- Bounds and points are placed exactly and labelled in exact form (`-\sqrt{2}`) where
  no tick label says it already. `range: [from, to]` (default: fits the content);
  `ticks`: a spacing (`1`, `pi/2`) or a list of values to label.
- Ids: set and point names.

```numberline
id: ineq
sets:
  A: "(-1, 3)"
  B: "(-inf, -sqrt(2)] ∪ [sqrt(2), inf)"
  S: "[sqrt(2), 3)"
```
