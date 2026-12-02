# pz: pole-zero map of H(s), or of H(z) with the unit circle

Fields: `H` (an expression in `s`, or in `z` for a discrete-time system), optional `params`
(constants; a slider uses its value), `title`.

- H as in bode, a ratio of polynomials: `(s + 2)/((s + 5)*(s^2 + 2*D*w0*s + w0^2))`,
  `(z + 1)^2/(z^2 - 1.2*z + 0.52)`. Always write `*`.
- Poles are ×, zeros ○; a multiple root is labelled with its multiplicity.
- Ids: poles `p1, p2, …` and zeros `z1, …`, dominant (largest real part) first. A click
  names the value; for a complex pair also ω0 and D (H(s)) or |z| (H(z)).

```pz
id: poles
H: w0^2*(s + 2)/((s + 5)*(s^2 + 2*D*w0*s + w0^2))
params: {w0: 3, D: 0.3}
```
