# filter: digital filter structures (FIR, direct forms) from H(z) or its coefficients

Fields: `H` (H(z), written in z) or `b` (numerator) with `a` (denominator, a0 = 1; absent
for FIR), optional `form`, `time`, `input` (default x), `output` (default y), `title`.

- H(z) = (b0 + b1 z^-1 + … + bN z^-N)/(1 + a1 z^-1 + … + aN z^-N). Coefficients are numbers
  or names (`b1`, `a2`); `H` may use names too: `(1 + z^-1)/(1 - p*z^-1)`.
- `form`: FIR `direct` (tapped delay line, default) or `transposed`; IIR `direct2` (one
  delay column, default), `direct1` (delays for x and for y) or `transposed` (direct form
  II transposed). Up to 8 delays; split longer filters into second-order sections.
- Feedback gains show −a_k (the number itself when a_k is a number). A zero coefficient
  has no gain, an adder with one input none.
- `time: continuous` draws the same structures for an analog system: integrators 1/s in
  place of z⁻¹, signals x(t), `H` written in s and read in s⁻¹ (H(s) = (b0 + b1 s^-1 + …)/
  (1 + a1 s^-1 + …)); the output gives the differential equation. Default `discrete`.
- Ids: gains `b0…`, `a1…`; delays `d1…` (`dx1…`, `dy1…` in direct1); adders `s1…` (a click
  gives the sum it computes); `x`, and `y` (the difference equation and H(z)).

```filter
id: biquad
b: [b0, b1, b2]
a: [1, a1, a2]
```
