# rlocus: root locus of 1 + K·H = 0 for K from 0 to ∞

Fields: `H` (the open loop without the gain K, in s or z, as for bode), optional `K`
(gains whose closed-loop poles are marked), `params` (current values are used), `title`.

- Napkin computes the branches and the landmarks: asymptotes with their centroid,
  breakaway points, and where the locus crosses the stability boundary (the jω axis,
  or the unit circle for H(z)) with the gain there. Arrows point towards growing K.
- Write H without K: `1/(s*(s + 1)*(s + 2))`, not `K/(…)`. A negative gain in H gives
  the complementary locus. Delays have no root locus.
- Ids: open-loop poles `p1…` and zeros `z1…` (dominant first), branches `b1…`,
  `asym`, breakaway points `bp1…`, crossings `c1…` (one per conjugate pair),
  marked gains `K1…`. Clicking one tells you the point and its K; a marked gain
  lists its closed-loop poles and whether the loop is stable.
- For the poles of one fixed H, use pz; for the frequency response, bode or nyquist.

```rlocus
id: rl
H: 1/(s*(s + 1)*(s + 2))
K: [1]
```
