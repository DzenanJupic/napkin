"""Where napkin finds its language-neutral data and writes its cache.

In a wheel, `components/`, `parts/` and the built viewer live under
`napkin/data/`. In a source checkout they are found at the repo root.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parent


@cache
def _root() -> Path:
    bundled = _PACKAGE / "data"
    if (bundled / "components").is_dir():
        return bundled
    for parent in _PACKAGE.parents:
        if (parent / "components").is_dir() and (parent / "parts").is_dir():
            return parent
    raise RuntimeError("napkin data not found: expected components/ and parts/ next to the package")


def components_dir() -> Path:
    return _root() / "components"


def docs_dir() -> Path:
    return _root() / "docs"


def parts_dir() -> Path:
    return _root() / "parts"


def viewer_dir() -> Path:
    root = _root()
    bundled = root / "viewer"
    return bundled if bundled.is_dir() else root / "web" / "viewer" / "dist"


def renderer_dir() -> Path:
    """The standalone renderer bundle, embedded by HTML exports."""
    root = _root()
    bundled = root / "renderer"
    return bundled if bundled.is_dir() else root / "web" / "renderer" / "dist"


def cache_dir() -> Path:
    if env := os.environ.get("NAPKIN_CACHE"):
        return Path(env)
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "napkin"


def state_dir() -> Path:
    """Tokens, keys and saved boards: what must survive a restart."""
    if env := os.environ.get("NAPKIN_STATE"):
        return Path(env)
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "napkin"
