# band: energy band diagrams of a doped semiconductor or an abrupt pn junction

Fields: `n` (donors N_D), `p` (acceptors N_A) in cm⁻³, optional `bias` (U in V, p against n),
`T` (K, default 300), `material` (Si, Ge, GaAs), `panels`, `L`, `title`.

- `n` or `p` alone: flat bands of a neutral crystal with W_F computed (try a `T` slider).
  Both: a pn junction, p left, n right, in the depletion approximation.
- `bias` and `T` take a value or a slider `[value, min, max]`; everything is recomputed as it
  moves. Under bias the quasi-Fermi levels W_Fn, W_Fp split by qU and merge over a diffusion
  length `L` (µm, drawn short by default). Forward bias must stay below V_bi.
- `panels`: any of `charge` (ρ/q), `field`, `potential`, drawn above the bands.
- Energies are W (IEC theme) or E (IEEE); a click on a band gives its distance to W_F, on
  the edges `xp`/`xn` the depletion widths, on a panel V_bi, w and the peak field.
- Ids: `Ec`, `Ev`, `Ei`, `EF` (or `EFn`, `EFp`), `xp`, `xn`, `rho`, `field`, `phi`, sliders
  `U`, `T`. Material data: Ioffe NSM archive, 300 K.

```band
id: pn
p: 1e16
n: 1e17
bias: [0.3, -1, 0.6]
panels: [field, potential]
```
