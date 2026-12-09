# venn: Venn diagrams of up to three sets, laid out from what is known about them

Fields: `sets` (list of names, or name → TeX label), optional `given`, `shade`, `regions`,
`universe`, `title`. You say what is known; napkin finds circles whose regions are exactly
the ones it allows, so disjoint sets never touch and a subset stays inside its superset.

- `given`: statements in the text's notation: `A ∩ C = ∅`, `(A ∪ B) ∩ C = ∅`, `B ⊆ A`,
  `A ∩ B ≠ ∅`. Without any, all sets overlap. Operators: `∪ ∩ \` (or `\cup \cap \setminus`,
  `| &`), complement `A^c` or `~A`, `∅`, `Ω`, parentheses.
- `shade`: an expression or a list of them, hatched (the answer of "schraffieren Sie …").
- `regions`: expression → label written into that region: probabilities, elements.
- `universe`: the box's label (default `\Omega`), `false` for none.
- Ids: the set names, `shade` and `universe`.

```venn
id: abc
sets: [A, B, C]
given: ["(A ∪ B) ∩ C = ∅"]
shade: "A ∩ B^c"
regions: {"A ∩ B": "0{,}1"}
```
