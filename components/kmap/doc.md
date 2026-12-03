# kmap: Karnaugh map of a boolean function, with its minimal groups and result

Fields: `f` (a boolean expression, as in table) or `minterms` (with `vars`), optional
`dontcare` (minterm numbers), `vars` (2–4 names, most significant first; default: the
names in `f`, sorted), `name` (default Y), `form` (sop: group ones, pos: group zeros),
`groups` (default true), `title`.

- Rows take the first half of `vars`, columns the rest, both in Gray code; each cell shows
  its value and, small, its minterm number. Don't cares show as ×.
- The groups come from Quine–McCluskey (minimal, correct by construction); groups wrap
  around the edges. The result below the map is the minimal SOP or POS.
- Ids: cells `m0 … m15`, groups `g1, g2, …` (a group and its term in the result share
  the id). Clicks reach you via napkin_state with the cells or the term.
- To teach grouping step by step, show the map with `groups: false` first.

```kmap
id: km
f: not B and not D or A and C
dontcare: [7]
```
