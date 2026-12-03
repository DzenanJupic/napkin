# pinout: a board or IC package view from verified part data; pins are clickable

Fields: `part`, optional `highlight` (pins in accent colour), `labels`
(function groups to print, or `all`), `title`.

- Parts are dev boards (drawn with their pads and connector) and ICs (a
  DIP top view, notch up, pins numbered counter-clockwise from pin 1).
  The catalog lists the known parts.
- The part data is checked against the datasheet and cites it. A click
  shows the pin's functions, limits and notes to the user, and reports
  `<id>/<pin>` with a one-line summary to you.
- Pins are addressed by their id in the part data (`GPIO9`, `TRIG`,
  `IN1N`); the drawing prints the datasheet name (`IN1−`) where it
  differs. Repeated pins get numbered ids (`GND3`, `GND8` on the Pico).
- Groups: adc uart spi i2c jtag usb clock strap board arduino. Default:
  adc uart usb strap board.

```pinout
id: timer
part: ne555
highlight: [TRIG, THRES]
```
