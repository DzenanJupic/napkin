"""Part data (`parts/<part>.yaml`), validated against `parts/schema.json`."""

from __future__ import annotations

import difflib
import json
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from .blocks import SpecError
from .paths import parts_dir


class PartLibrary:
    def __init__(self, root: Path | None = None):
        self.root = root or parts_dir()

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.yaml"))

    def get(self, name: str) -> dict[str, Any]:
        path = self.root / f"{name}.yaml"
        if not path.is_file():
            close = difflib.get_close_matches(name, self.names(), n=1)
            hint = (f"; did you mean `{close[0]}`?" if close
                    else f" (known: {', '.join(self.names())})")
            raise SpecError(f"unknown part `{name}`{hint}", "part")
        return _load(path, path.stat().st_mtime_ns)


@cache
def _validator(root: Path) -> Draft202012Validator:
    return Draft202012Validator(json.loads((root / "schema.json").read_text()))


@cache
def _load(path: Path, _mtime: int) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text())
    errors = sorted(_validator(path.parent).iter_errors(data), key=lambda e: list(e.path))
    if errors:
        where = "/".join(map(str, errors[0].absolute_path))
        raise ValueError(f"{path.name}: {where}: {errors[0].message}")
    check_part(data, path.name)
    return data


def check_part(data: dict[str, Any], name: str) -> None:
    """What the schema cannot say: rows place every pin once, numbered rows are
    equally long, notes cite real sources."""
    pins = data["pins"]
    board = data["board"]
    placed: list[str] = []
    for side, row in board["rows"].items():
        for pin in row:
            if pin not in pins:
                raise ValueError(f"{name}: board.rows.{side}: unknown pin `{pin}`")
        placed += row
    if missing := [p for p in pins if p not in placed]:
        raise ValueError(f"{name}: pins not in any row: {', '.join(missing)}")
    if twice := sorted({p for p in placed if placed.count(p) > 1}):
        raise ValueError(f"{name}: pins in more than one place: {', '.join(twice)}")
    if numbered(board) and len({len(row) for row in board["rows"].values()}) > 1:
        raise ValueError(f"{name}: numbered rows (a dip, or `numbers`) must be equally long")
    notes = [*data.get("io_limits", [])]
    for pin in pins.values():
        notes += pin.get("notes", [])
    for note in notes:
        # `ds Table 3-3, sch`: each segment starts with a source key or a section.
        for segment in note["src"].split(","):
            key = segment.split()[0]
            if key.isalpha() and key.islower() and key not in data["sources"]:
                raise ValueError(f"{name}: note cites unknown source `{key}`: {note['text']}")


def numbered(board: dict[str, Any]) -> bool:
    return board.get("style") == "dip" or board.get("numbers", False)


def pin_number(side: str, index: int, per_row: int) -> int:
    """Counter-clockwise from the top left, as on a DIP: left 1…n down, right n+1…2n up."""
    return index + 1 if side == "left" else 2 * per_row - index
