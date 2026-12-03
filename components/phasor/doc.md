# phasor: phasor diagram (Zeigerdiagramm); params with a range become sliders

Fields: `phasors` (name → phasor), optional `angles`, `params` (as in plot), `title`.

- A phasor: `[re, im]`, `{mag, angle}` (angle in degrees, counter-clockwise from Re),
  `{re, im}`, or `{sum: [A, B, …]}`. Objects also take `from` (start at that phasor's
  tip), `scale`, `label`, `color`. Values are expressions over params.
- A sum is computed, never typed in: its parts are drawn head to tail from its start, so
  Kirchhoff's laws close as polygons. A phasor is in at most one sum.
- `angles`: name → `[A, B]`, an arc from A to B (φ = arg B − arg A), e.g. `phi: [I, U]`.
  Default labels: first letter underlined, the rest subscript (`UR` → U̲_R).
- A quantity (one colour) = phasors sharing a first letter (U…, I…) or a sum. One drawn
  tiny beside the rest is scaled by a round factor (info says so); `scale: 1` keeps it.
- Clicking a phasor tells you its value (|X|∠φ and re + im j); sliders move everything.

```phasor
id: rl
params: {R: 100, L: [300mH, 50mH, 1H], w: 2*pi*50, I0: 1}
phasors:
  I: [I0, 0]
  UR: {mag: R*I0, angle: 0}
  UL: {mag: w*L*I0, angle: 90}
  U: {sum: [UR, UL]}
angles: {phi: [I, U]}
```
