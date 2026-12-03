# table: truth table generated from boolean functions

Fields: `outputs` (name → boolean expression, or the column as a list of `0`, `1`, `x`),
optional `inputs` (most significant first; default: the expressions' names, sorted), `title`.

- Expressions: names, `0`, `1`, `not`, `and`, `xor`, `or` and parentheses, binding in that
  order (strongest first): `not A and B or C`, `A xor B xor Cin`. NAND is `not (A and B)`.
- A list column (`[0, 1, 1, x, …]`, minterm 0 first, `x` = don't care) needs `inputs`.
- Ids: rows `m0, m1, …` (the inputs read as a binary number), column headers by name.
  Clicking a row tells you the inputs and outputs; kmap cells use the same `m<k>`.
- At most 6 inputs. For a map of one output with its minimal form, use kmap.

```table
id: adder
inputs: [A, B, Cin]
outputs: {S: A xor B xor Cin, Cout: A and B or Cin and (A xor B)}
```
