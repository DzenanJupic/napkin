# code: a code listing with line numbers and highlighted lines

Fields: `code`, optional `lang`, `highlight`, `first`, `numbers`, `title`.

- `lang`: a Pygments name: `c`, `cpp`, `python`, `rust`, `vhdl`, `verilog`, `gas`,
  `armasm`, `matlab`, … (default `text`: no colours). Colours follow the theme.
- `highlight: [3, "5-7"]` (or `"3, 5-7"`) marks lines by their displayed number. Step
  through code with napkin_update `{highlight: [8]}` instead of showing it again.
- `first: 120` numbers an excerpt from line 120; `numbers: false` hides the numbers.
- ASCII and accented letters (comments in German are fine); tabs become 4 spaces.
- Ids: `L1`, `L2`, … by displayed number. A click tells you the line's text.

```code
id: blink
lang: c
highlight: [3]
code: |
  int main(void) {
      DDRB |= _BV(PB5);     // PB5 is an output
      for (;;) { PORTB ^= _BV(PB5); _delay_ms(500); }
  }
```
