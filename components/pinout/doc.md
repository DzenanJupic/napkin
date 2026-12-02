# pinout: a board or package view from verified part data; pins are clickable

Fields: `part`, optional `highlight` (pins in accent colour), `labels`
(function groups to print, or `all`), `title`.

- The part data is checked against the datasheet and cites it. A click
  shows the pin's functions, limits and notes to the user, and reports
  `<id>/<pin>` with a one-line summary to you.
- Groups: adc touch pwm uart spi i2c jtag usb nfc clock strap board arduino. Default:
  adc uart usb strap board.
- Pins are named as in the part data, e.g. `GPIO9`, `5V`, `GND`.

```pinout
id: esp
part: esp32-c3-supermini
highlight: [GPIO9]
```
