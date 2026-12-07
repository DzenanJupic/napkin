"""table and kmap: truth tables and Karnaugh maps of boolean functions.

Both are generated from `boolean` expressions (or given output columns), so a
table row, a map cell and a minimized group always agree. Rows and cells are
named by their minterm (`m5`: the inputs read as a binary number, the first
input most significant), so a click on a table row and on a map cell match.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .. import boolean
from ..blocks import SpecError
from ..theme import Theme, tex_color
from .base import Component, Info, Rendered

MAX_INPUTS = 6
DONT_CARE = "x"


def natural(names: list[str]) -> list[str]:
    """`x2` before `x10`."""
    return sorted(names, key=lambda n: [int(p) if p.isdigit() else p
                                       for p in re.split(r"(\d+)", n)])


@dataclass
class Function:
    """One output: its values per minterm (0, 1 or None for don't care) and,
    if it came from an expression, the expression."""

    name: str
    values: list[int | None]
    node: boolean.Node | None = None

    @property
    def ones(self) -> list[int]:
        return [k for k, v in enumerate(self.values) if v == 1]

    @property
    def dontcares(self) -> list[int]:
        return [k for k, v in enumerate(self.values) if v is None]


def _column(name: str, raw: Any, inputs: list[str], path: str) -> Function:
    """An output given as an expression, or as its column of 0/1/x, minterm 0 first."""
    n = 2 ** len(inputs)
    if isinstance(raw, list):
        if len(raw) != n:
            raise SpecError(f"expected {n} values (0, 1 or x) for {len(inputs)} inputs, "
                            f"got {len(raw)}", path)
        values: list[int | None] = []
        for v in raw:
            if v in (0, 1):
                values.append(int(v))
            elif str(v).lower() in (DONT_CARE, "-"):
                values.append(None)
            else:
                raise SpecError(f"expected 0, 1 or x, got `{v}`", path)
        return Function(name, values)
    node = boolean.parse(raw, path)
    boolean.check_names(node, inputs, path)
    return Function(name, [boolean.evaluate(node, r) for r in boolean.rows(inputs)], node)


def _inputs(spec: dict[str, Any], sources: dict[str, Any], key: str) -> list[str]:
    """Given inputs, or the expressions' names in natural order."""
    if key in spec:
        names = list(spec[key])
        if len(set(names)) != len(names):
            raise SpecError("an input is listed twice", key)
        return names
    found: list[str] = []
    for path, src in sources.items():
        if isinstance(src, list):
            raise SpecError(f"give `{key}` when an output is a list of values", path)
        boolean.variables(boolean.parse(src, path), found)
    if not found:
        raise SpecError(f"no input names in the expressions; give `{key}`", key)
    return natural(found)


def _bits(k: int, names: list[str]) -> str:
    return ", ".join(f"{n}={(k >> (len(names) - 1 - i)) & 1}" for i, n in enumerate(names))


def _value_tex(v: int | None) -> str:
    return "\\times" if v is None else str(v)


# -- table ---------------------------------------------------------------------------

class Table(Component):
    kind = "table"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        self._build(spec)
        return spec

    def _build(self, spec: dict[str, Any]) -> tuple[list[str], list[Function]]:
        outputs = spec["outputs"]
        inputs = _inputs(spec, {f"outputs.{k}": v for k, v in outputs.items()}, "inputs")
        if len(inputs) > MAX_INPUTS:
            raise SpecError(f"{len(inputs)} inputs make {2 ** len(inputs)} rows; at most "
                            f"{MAX_INPUTS} inputs", "inputs")
        clash = set(inputs) & set(outputs)
        if clash:
            raise SpecError(f"`{min(clash)}` is both an input and an output", "outputs")
        funcs = [_column(name, raw, inputs, f"outputs.{name}") for name, raw in outputs.items()]
        return inputs, funcs

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        inputs, funcs = self._build(spec)
        info = {n: Info(n, "input") for n in inputs}
        for f in funcs:
            src = spec["outputs"][f.name]
            info[f.name] = Info(f.name, f"= {src}" if f.node else "output, given column")
        for k in range(2 ** len(inputs)):
            outs = ", ".join(f"{f.name}={'x' if f.values[k] is None else f.values[k]}"
                             for f in funcs)
            info[f"m{k}"] = Info(f"m{k}", f"{_bits(k, inputs)} → {outs}")
        return Rendered(info=info, svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        inputs, funcs = self._build(spec)
        names = inputs + [f.name for f in funcs]
        widths = [max(0.75, 0.24 * len(n) + 0.45) for n in names]
        xs = [sum(widths[:i]) for i in range(len(names) + 1)]
        h = 0.5
        lines = [tex_color("napkinrule", theme.helper), "\\begin{tikzpicture}[font=\\small]"]
        for i, name in enumerate(names):  # header
            lines.append(f"\\begin{{scope}}[napkin id={name}]\\fill[white] ({xs[i]:.3f},0) "
                         f"rectangle ({xs[i + 1]:.3f},{h:.3f}); \\node at "
                         f"({(xs[i] + xs[i + 1]) / 2:.3f},{h / 2:.3f}) "
                         f"{{${boolean.name_tex(name)}$}};\\end{{scope}}")
        for k in range(2 ** len(inputs)):
            y0, y1 = -(k + 1) * h, -k * h
            shade = "napkinrule!10" if k % 2 else "white"
            cells = [(k >> (len(inputs) - 1 - i)) & 1 for i in range(len(inputs))]
            values = [_value_tex(v) for v in cells] + [_value_tex(f.values[k]) for f in funcs]
            row = [f"\\fill[{shade}] (0,{y0:.3f}) rectangle ({xs[-1]:.3f},{y1:.3f});"]
            row += [f"\\node at ({(xs[i] + xs[i + 1]) / 2:.3f},{(y0 + y1) / 2:.3f}) {{${v}$}};"
                    for i, v in enumerate(values)]
            lines.append(f"\\begin{{scope}}[napkin id=m{k}]" + " ".join(row) + "\\end{scope}")
        bottom = -(2 ** len(inputs)) * h
        split = xs[len(inputs)]
        lines += [f"\\draw[line width=0.6pt] (0,0) -- ({xs[-1]:.3f},0);",
                  f"\\draw[line width=0.6pt] ({split:.3f},{h:.3f}) -- ({split:.3f},{bottom:.3f});",
                  f"\\draw[line width=0.4pt, napkinrule] (0,{bottom:.3f}) -- "
                  f"({xs[-1]:.3f},{bottom:.3f});",
                  "\\end{tikzpicture}"]
        return "\n".join(lines)


# -- kmap ----------------------------------------------------------------------------

GRAY = {1: [0, 1], 2: [0, 1, 3, 2]}
CELL = 1.0  # cm; loops run between the corner number and the value
DIGIT = 0.1  # cm: a \tiny digit's width; the corner number is 0.12 high
INDEX_SEP = 0.018  # cm (0.5 pt) between the corner number and the cell's corner
LOOP_AIR = 0.06  # cm from the corner number to a loop's centre line
LOOP_STEP = 0.03  # cm: further in for each next group, so that loops on a cell don't touch


def _runs(positions: set[int], n: int) -> list[tuple[int, int, bool, bool]]:
    """Cyclically contiguous runs of grid positions as (first, last, open
    before, open after): a group wrapping round the edge becomes two pieces,
    each open towards the edge it continues past."""
    if len(positions) == n:
        return [(0, n - 1, False, False)]
    ordered = sorted(positions)
    runs: list[list[int]] = [[ordered[0], ordered[0]]]
    for p in ordered[1:]:
        if p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    if len(runs) == 2 and runs[0][0] == 0 and runs[1][1] == n - 1:
        return [(runs[0][0], runs[0][1], True, False), (runs[1][0], runs[1][1], False, True)]
    return [(a, b, False, False) for a, b in runs]


class Kmap(Component):
    kind = "kmap"

    def normalize(self, spec: dict[str, Any]) -> dict[str, Any]:
        if ("f" in spec) == ("minterms" in spec):
            raise SpecError("give the function as `f` (an expression) or `minterms`, not both"
                            if "f" in spec else "missing field `f` or `minterms`")
        self._build(spec)
        return spec

    def _build(self, spec: dict[str, Any]) -> tuple[list[str], Function, list[boolean.Term]]:
        names = _inputs(spec, {"f": spec["f"]} if "f" in spec else {}, "vars")
        if not 2 <= len(names) <= 4:
            raise SpecError(f"a map has 2 to 4 inputs, got {len(names)}", "vars")
        n = 2 ** len(names)
        for key in ("minterms", "dontcare"):
            bad = [k for k in spec.get(key, []) if not 0 <= k < n]
            if bad:
                raise SpecError(f"minterm {bad[0]} is outside 0…{n - 1}", key)
        if "f" in spec:
            func = _column(spec.get("name", "Y"), spec["f"], names, "f")
        else:
            func = Function(spec.get("name", "Y"),
                            [int(k in spec["minterms"]) for k in range(n)])
        both = set(spec.get("minterms", [])) & set(spec.get("dontcare", []))
        if both:
            raise SpecError(f"minterm {min(both)} is both a 1 and a don't care", "dontcare")
        for k in spec.get("dontcare", []):
            func.values[k] = None
        pos = spec.get("form", "sop") == "pos"
        terms = boolean.minimize(names, func.ones, func.dontcares, pos) \
            if spec.get("groups", True) else []
        return names, func, terms

    @staticmethod
    def _layout(names: list[str]) -> tuple[list[str], list[str], list[int], list[int]]:
        """Row and column variables (rows take the first half) and their Gray orders."""
        r = len(names) // 2
        rows, cols = names[:r], names[r:]
        return rows, cols, GRAY[len(rows)], GRAY[len(cols)]

    def _cells(self, names: list[str], term: boolean.Term, pos: bool
               ) -> tuple[set[int], set[int]]:
        """The grid rows and columns a term's group covers."""
        _, cols, rg, cg = self._layout(names)
        covered = {k for k, values in enumerate(boolean.rows(names)) if term.covers(values, pos)}
        rs, cs = set(), set()
        for k in covered:
            rbits, cbits = k >> len(cols), k & (2 ** len(cols) - 1)
            rs.add(rg.index(rbits))
            cs.add(cg.index(cbits))
        return rs, cs

    async def render(self, spec: dict[str, Any], theme: Theme) -> Rendered:
        names, func, terms = self._build(spec)
        pos = spec.get("form", "sop") == "pos"
        info = {}
        for k, v in enumerate(func.values):
            value = "x (don't care)" if v is None else str(v)
            info[f"m{k}"] = Info(f"m{k}", f"{_bits(k, names)} → {func.name}={value}")
        for i, term in enumerate(terms):
            covered = [k for k, values in enumerate(boolean.rows(names))
                       if term.covers(values, pos)]
            what = "zeros" if pos else "ones"
            info[f"g{i + 1}"] = Info(f"g{i + 1}", f"{_term_text(term, pos)}: groups the {what} "
                                                  f"in cells {', '.join(map(str, covered))}")
        return Rendered(info=info, svg=await self.static_svg(spec, theme))

    def tex(self, spec: dict[str, Any], theme: Theme) -> str:
        names, func, terms = self._build(spec)
        pos = spec.get("form", "sop") == "pos"
        rows, cols, rg, cg = self._layout(names)
        nr, nc = len(rg), len(cg)
        w, h = nc * CELL, nr * CELL
        out = [tex_color("napkinrule", theme.helper)]
        out += [tex_color(f"napkinc{i}", theme.color(i)) for i in range(max(len(terms), 1))]
        out.append("\\begin{tikzpicture}[font=\\small]")
        # Corner: row variables below the diagonal, column variables above it.
        rlab = "".join(boolean.name_tex(n) for n in rows)
        clab = "".join(boolean.name_tex(n) for n in cols)
        out += [f"\\draw[line width=0.4pt] (-{CELL:.2f},{h + CELL:.2f}) -- (0,{h:.2f});",
                f"\\node[anchor=south west, inner sep=1pt] at (-{CELL:.2f},{h:.2f}) {{${rlab}$}};",
                f"\\node[anchor=north east, inner sep=1pt] at (0,{h + CELL:.2f}) {{${clab}$}};"]
        for j, bits in enumerate(cg):
            out.append(f"\\node at ({(j + 0.5) * CELL:.3f},{h + 0.5 * CELL:.3f}) "
                       f"{{${bits:0{len(cols)}b}$}};")
        for i, bits in enumerate(rg):
            out.append(f"\\node at (-{0.5 * CELL:.3f},{h - (i + 0.5) * CELL:.3f}) "
                       f"{{${bits:0{len(rows)}b}$}};")
        for i, rbits in enumerate(rg):
            for j, cbits in enumerate(cg):
                k = (rbits << len(cols)) | cbits
                x0, y1 = j * CELL, h - i * CELL
                cx, cy = x0 + CELL / 2, y1 - CELL / 2
                out.append(
                    f"\\begin{{scope}}[napkin id=m{k}]\\filldraw[fill=white, draw=napkinrule] "
                    f"({x0:.3f},{y1 - CELL:.3f}) rectangle ({x0 + CELL:.3f},{y1:.3f}); "
                    f"\\node at ({cx:.3f},{cy:.3f}) {{${_value_tex(func.values[k])}$}}; "
                    f"\\node[anchor=south east, inner sep={INDEX_SEP}cm, font=\\tiny, "
                    f"text=napkinrule] at "
                    f"({x0 + CELL:.3f},{y1 - CELL:.3f}) {{{k}}};\\end{{scope}}")
        out.append(f"\\draw[line width=0.8pt] (0,0) rectangle ({w:.3f},{h:.3f});")
        # Loops run inside the corner numbers, the widest of which sets how far.
        clear = INDEX_SEP + max(0.12, DIGIT * len(str(nr * nc - 1))) + LOOP_AIR
        for g, term in enumerate(terms):
            out.append(self._group_tex(g, *self._cells(names, term, pos), nr, nc, w, h,
                                       clear + LOOP_STEP * (g % 4)))
        # Each term carries its group's id, so clicking it selects the loop.
        result = (" " if pos else " + ").join(
            f"\\napkinbegin{{g{g + 1}}}{{{boolean.term_tex(t, pos)}}}\\napkinend"
            for g, t in enumerate(terms)) or boolean.form_tex([], pos)
        if spec.get("groups", True):
            out.append(f"\\node[anchor=north west] at (-{CELL:.2f},-0.15) "
                       f"{{${boolean.name_tex(func.name)} = {result}$}};")
        out.append("\\end{tikzpicture}")
        return "\n".join(out)

    @staticmethod
    def _group_tex(g: int, rs: set[int], cs: set[int], nr: int, nc: int,
                   w: float, h: float, inset: float) -> str:
        """A group's loop, `inset` inside its cells: one rounded rectangle per
        piece, open where it wraps."""
        reach = 0.5 * CELL  # an open side runs past the clipped edge
        pieces = []
        for r0, r1, open_top, open_bottom in _runs(rs, nr):
            for c0, c1, open_left, open_right in _runs(cs, nc):
                x0 = c0 * CELL + inset - (reach if open_left else 0)
                x1 = (c1 + 1) * CELL - inset + (reach if open_right else 0)
                y1 = h - r0 * CELL - inset + (reach if open_top else 0)
                y0 = h - (r1 + 1) * CELL + inset - (reach if open_bottom else 0)
                pieces.append(f"\\draw[napkinc{g}, line width=1.2pt, rounded corners=6pt] "
                              f"({x0:.3f},{y0:.3f}) rectangle ({x1:.3f},{y1:.3f});")
        return (f"\\begin{{scope}}[napkin id=g{g + 1}]\\clip (-0.02,-0.02) rectangle "
                f"({w + 0.02:.3f},{h + 0.02:.3f}); " + " ".join(pieces) + "\\end{scope}")


def _term_text(term: boolean.Term, pos: bool) -> str:
    """A term in napkin's syntax, for the agent: `A and not B`, `(A or not B)`."""
    if not term.literals:
        return "0" if pos else "1"
    lits = [n if bit else f"not {n}" for n, bit in term.literals.items()]
    return " and ".join(lits) if not pos else "(" + " or ".join(lits) + ")"
