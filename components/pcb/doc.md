# pcb: a KiCad board drawn from its .kicad_pcb file; footprints, pads and nets are clickable

Fields: `file`, optional `layers`, `highlight`, `focus`, `title`.

- `file`: a KiCad 6+ board, absolute or relative to the document (or to
  where napkin runs). Only a napkin running on the user's machine reads
  files; a remote one answers with an error.
- Drawn from the top: front copper red, back copper paler blue, pads gold,
  pours translucent, the outline and front silkscreen on top. `layers`
  picks KiCad layers (default: all copper and `F.SilkS`).
- Ids: footprints by reference (`U1`), pads as `U1.8`, nets by name
  (`GND`, `+5V`; `/VIN` becomes `VIN`). A click reports the footprint's
  value and pad nets, a pad's net and shape, or a net's pads, track
  length per layer, vias and pours.
- `highlight`: nets, footprints or pads, each in its own colour; all else
  turns grey. `focus`: crop to those elements.

```pcb
id: decoupling
file: blinker.kicad_pcb
highlight: [VCC, GND, C2]
focus: [U1, C2]
```
