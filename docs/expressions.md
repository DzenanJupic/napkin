# Expressions

Plot formulas, slider values and ranges use one syntax, evaluated by the
server (Python) and the browser (TypeScript) alike. It is math.js syntax
minus implicit multiplication, plus SI-suffixed literals. Both
implementations pass `conformance/expr.json`.

## Literals

| Written | Value | Unit |
|---|---|---|
| `4.7k` | 4700 | |
| `100n`, `10u`, `10µ`, `2.2p` | 1e-7, 1e-5, 1e-5, 2.2e-12 | |
| `5ms` | 0.005 | s |
| `100nF`, `1.5kΩ` (`1.5kOhm`), `3.3V` | 1e-7, 1500, 3.3 | F, Ω, V |
| `1MHz`, `2meg` | 1e6, 2e6 | Hz, |
| `0.3eV`, `50meV` | 0.3, 0.05 | eV |
| `1e3`, `.5` | 1000, 0.5 | |

Prefixes are case-sensitive SI: `f p n u µ m k M G T`, plus SPICE's `meg`.
Units: `s Hz V A Ω Ohm F H W S C J K eV`. A unit only labels axes; arithmetic is
plain numbers in SI base units, except `eV`, which stays in electronvolts (as
semiconductor physics counts energies): `1eV` is 1, not 1.6e-19.

Shown values (slider readouts, probes, values written back into a spec) take
the same form, three significant digits: `1.5ms`, `300meV`, `4.7k`. Without a
unit, a value below 1 stays a plain number, `0.8` and `2.5e-08`, since `800m`
reads as metres. The `formats` cases in `conformance/expr.json` pin both
implementations.

## Operators

From weakest to strongest binding: `a ? b : c`, `or`, `xor`, `and`,
`< <= > >= == !=`, `+ -`, `* /`, unary `- + not`, `^` (right-associative, so
`2^3^2 = 512`, and `-2^2 = -4`). Comparisons and logic give 1 or 0.
Write `*` explicitly: `2*pi`, not `2pi`.

## Functions and constants

`sin cos tan asin acos atan atan2(y, x) sinh cosh tanh exp log(x)
log(x, base) ln log10 log2 sqrt cbrt abs sign floor ceil round
min(a, b, …) max(a, b, …) pow(x, y) mod(x, y) hypot(x, y)`

Signal functions: `step(x)` (1 for x ≥ 0), `rect(x)` (1 for |x| ≤ ½),
`tri(x)` (max(1 − |x|, 0)), `sinc(x) = sin(πx)/(πx)`, `si(x) = sin(x)/x`.

`round` rounds half away from zero; `mod` is floored (the result takes the
sign of the divisor). Constants: `pi`, `e`.
