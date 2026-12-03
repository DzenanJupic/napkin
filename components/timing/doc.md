# timing: digital timing diagram, written in WaveDrom's WaveJSON

Fields (WaveJSON): `signal` (list of `{name, wave, data, node, period, phase}`, `{}` for a
gap row, `[label, signals…]` for a group), optional `edge`, `head: {text, tick}`,
`foot: {text, tock}`, `config: {hscale}`, plus napkin's `id` per signal and `title`.

- `wave`, one character per cycle (quote it: `'01.x'`): `0 1` levels, `h l` with sharp
  edges, `H L` with an arrow, `p n` clock (`P N` with arrows), `x` undefined, `z` high-Z,
  `=` or `2`–`9` a data segment (colours 3–9) labelled from `data`, `.` repeat, `|` a break.
- `node: '..a'` marks cycle 2 as `a`, also on a row of its own (`{node: '...ab', period: 0.5}`
  for a dimension arrow); `edge: ['a<->b $t_{su}$']` draws an arrow (`-` straight, `~` curved,
  `-|`/`|-` square, `<`/`>` heads). Text may hold `$math$`.
- Ids: each signal (its `id`, or its name if that is a valid id), data segments
  `<signal>.<k>` (k counts `data` from 0), edges `<from>-<to>`.
- Clicks reach you via napkin_state. napkin_update replaces `signal` as a whole list.

```timing
id: spi
signal:
  - {name: SCLK, wave: 'l.pppp.'}
  - {name: MOSI, wave: 'x3===.x', data: [D3, D2, D1, D0]}
```
