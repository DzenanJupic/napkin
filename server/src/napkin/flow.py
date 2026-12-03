"""Numerics for `field`: following a vector field, placing streamlines evenly,
finding and classifying equilibria, and contour lines.

Paths live on paper: coordinates in cm inside the figure's box (0..w, 0..h),
so steps and spacings are even on the page whatever the axes' units. A field
here maps (n, 2) paper points to (n, 2) vectors; only their direction counts.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import contourpy
import numpy as np

STEP = 0.05  # cm per integration step
TURN = math.cos(math.radians(100))  # a step turning further than this crossed an equilibrium
CLOSE = 0.75 * STEP  # back this near its start: the path is a closed orbit

Field = Callable[[np.ndarray], np.ndarray]
Stop = Callable[[np.ndarray], np.ndarray]  # (n, 2) points -> (n,) True where a path ends


@dataclass
class Path:
    points: np.ndarray  # (n, 2) cm, in the direction of the field
    closed: bool = False

    def lengths(self) -> np.ndarray:
        """Arc length at each point."""
        seg = np.hypot(*np.diff(self.points, axis=0).T)
        return np.concatenate([[0.0], np.cumsum(seg)])

    @property
    def length(self) -> float:
        return float(self.lengths()[-1]) if len(self.points) > 1 else 0.0

    def at(self, s: float) -> np.ndarray:
        """The point at arc length s."""
        cum = self.lengths()
        return np.array([np.interp(s, cum, self.points[:, 0]),
                         np.interp(s, cum, self.points[:, 1])])

    def arrow(self, half: float, where: float = 0.5) -> tuple[np.ndarray, np.ndarray] | None:
        """Tail and tip of a short piece along the path around `where` (of its
        length), for an arrowhead; None if the path is too short to carry one."""
        length = self.length
        if length < 12 * half:
            return None
        s = min(max(where * length, half), length - half)
        return self.at(s - half), self.at(s + half)

    def reversed(self) -> Path:
        return Path(self.points[::-1].copy(), self.closed)


def _clip_to_box(p: np.ndarray, q: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """Where each segment p -> q (rows) leaves the box lo..hi (q itself if it doesn't)."""
    t = np.ones(len(p))
    d = q - p
    with np.errstate(divide="ignore", invalid="ignore"):
        for axis in (0, 1):
            for bound, out in ((lo[axis], q[:, axis] < lo[axis]),
                               (hi[axis], q[:, axis] > hi[axis])):
                t = np.where(out, np.minimum(t, (bound - p[:, axis]) / d[:, axis]), t)
    return p + np.clip(t, 0, 1)[:, None] * d


def integrate(fld: Field, starts: np.ndarray, size: tuple[float, float], *,
              backward: bool = False, max_length: float, stop: Stop | None = None,
              margin: float = 0.0, close: bool = True) -> list[Path]:
    """Follow the field's direction from each start (RK4, a fixed step on paper)
    until the path leaves the box (grown by `margin`), reaches a stop, turns back
    (it crossed an equilibrium), closes on itself or is `max_length` long. All
    starts move at once: one field evaluation per stage for all of them."""
    sign = -1.0 if backward else 1.0
    starts = np.asarray(starts, dtype=float).reshape(-1, 2)
    n = len(starts)
    lo, hi = np.array([-margin, -margin]), np.array([size[0] + margin, size[1] + margin])

    def direction(p: np.ndarray) -> np.ndarray:
        v = sign * np.asarray(fld(p), dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            return v / np.hypot(v[:, 0], v[:, 1])[:, None]

    pts = starts.copy()
    trail = [starts.copy()]
    active = np.ones(n, dtype=bool)
    closed = np.zeros(n, dtype=bool)
    heading = np.full((n, 2), np.nan)
    for k in range(int(max_length / STEP)):
        idx = np.flatnonzero(active)
        if not len(idx):
            break
        p = pts[idx]
        k1 = direction(p)
        k2 = direction(p + STEP / 2 * k1)
        k3 = direction(p + STEP / 2 * k2)
        k4 = direction(p + STEP * k3)
        d = (k1 + 2 * k2 + 2 * k3 + k4) / 6
        new = p + STEP * d
        with np.errstate(invalid="ignore"):
            ok = np.isfinite(new).all(axis=1) & ~((heading[idx] * d).sum(axis=1) < TURN)
        outside = ok & ((new < lo) | (new > hi)).any(axis=1)
        new[outside] = _clip_to_box(p[outside], new[outside], lo, hi)
        ends = outside.copy()
        if stop is not None:
            ends |= ok & stop(new)
        if close and k > 8:
            back = ok & (np.hypot(*(new - starts[idx]).T) < CLOSE)
            new[back] = starts[idx][back]
            closed[idx[back]] = True
            ends |= back
        row = np.full((n, 2), np.nan)
        row[idx[ok]] = new[ok]
        trail.append(row)
        pts[idx[ok]] = new[ok]
        heading[idx] = d
        active[idx[~ok | ends]] = False
    stacked = np.stack(trail, axis=1)  # (n, steps, 2)
    paths = []
    for i in range(n):
        keep = np.isfinite(stacked[i, :, 0])
        path = Path(stacked[i, keep], bool(closed[i]))
        paths.append(path.reversed() if backward else path)
    return paths


def trajectory(fld: Field, start: np.ndarray, size: tuple[float, float], *, max_length: float,
               stop: Stop | None = None) -> Path:
    """The whole path through a point, both ways, in the field's direction."""
    ahead = integrate(fld, start, size, max_length=max_length, stop=stop)[0]
    if ahead.closed:
        return ahead
    behind = integrate(fld, start, size, backward=True, max_length=max_length, stop=stop)[0]
    return Path(np.concatenate([behind.points, ahead.points[1:]]))


@dataclass
class Seed:
    """Where a streamline starts: both ways from a point, or one way from an
    anchor it is drawn from (an equilibrium, for a separatrix)."""

    at: np.ndarray
    ways: tuple[bool, ...] = (True, False)  # backward?, per part, in time order
    anchor: np.ndarray | None = None


@dataclass
class Grid:
    """Which streamline took each cell, as in matplotlib's streamplot: a path
    stops where it enters a cell another path took, or one it left before.
    Cells near an equilibrium are free, so paths reach it."""

    size: tuple[float, float]
    cell: float
    free_points: list[np.ndarray] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.nx = max(1, math.ceil(self.size[0] / self.cell))
        self.ny = max(1, math.ceil(self.size[1] / self.cell))
        self.taken = np.zeros((self.ny, self.nx), dtype=bool)
        cx = (np.arange(self.nx) + 0.5) * self.cell
        cy = (np.arange(self.ny) + 0.5) * self.cell
        gx, gy = np.meshgrid(cx, cy)
        self.free = np.zeros_like(self.taken)
        for p in self.free_points:
            self.free |= np.hypot(gx - p[0], gy - p[1]) < self.cell

    def index(self, p: np.ndarray) -> tuple[int, int]:
        i = min(max(int(p[1] / self.cell), 0), self.ny - 1)
        j = min(max(int(p[0] / self.cell), 0), self.nx - 1)
        return i, j

    def walk(self, points: np.ndarray, own: set[tuple[int, int]], closed: bool = False) -> int:
        """How many points the path keeps; adds the cells it enters to `own`.
        A closed orbit may come back to its own cells."""
        current = self.index(points[0])
        for k in range(1, len(points)):
            c = self.index(points[k])
            if c == current:
                continue
            current = c
            if self.free[c]:
                continue
            if self.taken[c] or (c in own and not closed):
                return k
            own.add(c)
        return len(points)

    def take(self, path: Path) -> None:
        for p in path.points:
            c = self.index(p)
            if not self.free[c]:
                self.taken[c] = True

    def spiral(self) -> Iterable[np.ndarray]:
        """Cell centres from the border inwards, as starting points."""
        top, bottom, left, right = self.ny - 1, 0, 0, self.nx - 1
        while bottom <= top and left <= right:
            ring = [(bottom, j) for j in range(left, right + 1)]
            ring += [(i, right) for i in range(bottom + 1, top + 1)]
            if top > bottom:
                ring += [(top, j) for j in range(right - 1, left - 1, -1)]
            if right > left:
                ring += [(i, left) for i in range(top - 1, bottom, -1)]
            for i, j in ring:
                yield np.array([(j + 0.5) * self.cell, (i + 0.5) * self.cell])
            top, bottom, left, right = top - 1, bottom + 1, left + 1, right - 1


def even_streamlines(fld: Field, size: tuple[float, float], spacing: float, *,
                     first: list[Seed], taken: list[Path], free: list[np.ndarray],
                     stop: Stop | None = None) -> list[Path]:
    """Streamlines about `spacing` apart: the `first` seeds (separatrices), then
    cell centres from the border inwards, each path cut where it would come
    closer than a cell to one already drawn. Paths in `taken` are drawn
    elsewhere but keep streamlines away."""
    grid = Grid(size, spacing, free)
    for path in taken:
        grid.take(path)
    max_length = 1.5 * (size[0] + size[1])
    seeds = first + [Seed(p) for p in grid.spiral()]
    # Integrate every seed up front, all at once per direction; placing them is
    # then only bookkeeping on the grid.
    parts: dict[tuple[int, bool], Path] = {}
    for backward in (False, True):
        which = [i for i, s in enumerate(seeds) if backward in s.ways]
        if which:
            starts = np.array([seeds[i].at for i in which])
            for i, path in zip(which, integrate(fld, starts, size, backward=backward,
                                                max_length=max_length, stop=stop)):
                parts[i, backward] = path
    out = []
    for i, seed in enumerate(seeds):
        if seed.anchor is None and grid.taken[grid.index(seed.at)]:
            continue
        own: set[tuple[int, int]] = set()
        if not grid.free[grid.index(seed.at)]:
            own.add(grid.index(seed.at))
        ahead = parts.get((i, False))
        if ahead is not None and ahead.closed:  # a whole orbit, or nothing
            if grid.walk(ahead.points, own, closed=True) == len(ahead.points):
                grid.take(ahead)
                out.append(ahead)
            continue
        pieces = []
        for backward in seed.ways:
            pts = parts[i, backward].points
            pts = pts[::-1] if backward else pts  # walk away from the seed
            pts = pts[:grid.walk(pts, own)]
            pieces.append(pts[::-1] if backward else pts)
        if seed.anchor is not None:
            pts = pieces[0]
            pts = np.vstack([pts, seed.anchor]) if seed.ways[0] else np.vstack([seed.anchor, pts])
        elif len(pieces) == 2:
            pts = np.concatenate([pieces[0], pieces[1][1:]])
        else:
            pts = pieces[0]
        path = Path(pts)
        if path.length < 2 * spacing:
            continue
        grid.take(path)
        out.append(path)
    return out


# -- equilibria ------------------------------------------------------------------------

PlaneField = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


@dataclass
class Equilibrium:
    x: float
    y: float
    eig: tuple[complex, complex]
    vectors: list[np.ndarray]  # real eigenvectors, when the eigenvalues are real and distinct
    kind: str  # saddle, stable/unstable node, stable/unstable focus, center, degenerate

    @property
    def stable(self) -> bool:
        return self.kind.startswith("stable")


def jacobian(f: PlaneField, x: np.ndarray, y: np.ndarray, hx: float, hy: float
             ) -> np.ndarray:
    """(n, 2, 2) by central differences."""
    px1, qx1 = f(x + hx, y)
    px0, qx0 = f(x - hx, y)
    py1, qy1 = f(x, y + hy)
    py0, qy0 = f(x, y - hy)
    j = np.empty((len(x), 2, 2))
    j[:, 0, 0], j[:, 1, 0] = (px1 - px0) / (2 * hx), (qx1 - qx0) / (2 * hx)
    j[:, 0, 1], j[:, 1, 1] = (py1 - py0) / (2 * hy), (qy1 - qy0) / (2 * hy)
    return j


def equilibria(f: PlaneField, box: tuple[float, float, float, float], limit: int = 12
               ) -> list[Equilibrium]:
    """The zeros of f in the box, by Newton's method from a grid of starts,
    classified by the eigenvalues of the Jacobian there."""
    x0, x1, y0, y1 = box
    sx, sy = x1 - x0, y1 - y0
    gx, gy = np.meshgrid(np.linspace(x0, x1, 15), np.linspace(y0, y1, 15))
    x, y = gx.ravel().astype(float), gy.ravel().astype(float)
    p, q = (np.broadcast_to(v, x.shape) for v in f(x, y))
    scale = float(np.nanmedian(np.hypot(p, q))) or 1.0
    with np.errstate(all="ignore"):
        for _ in range(40):
            p, q = (np.broadcast_to(v, x.shape) for v in f(x, y))
            j = jacobian(f, x, y, 1e-6 * sx, 1e-6 * sy)
            det = j[:, 0, 0] * j[:, 1, 1] - j[:, 0, 1] * j[:, 1, 0]
            dx = (j[:, 1, 1] * p - j[:, 0, 1] * q) / det
            dy = (j[:, 0, 0] * q - j[:, 1, 0] * p) / det
            # A long step leaves the basin; keep it within a fifth of the box.
            shrink = np.minimum(1, 0.2 / np.maximum(np.hypot(dx / sx, dy / sy), 1e-300))
            x, y = x - shrink * dx, y - shrink * dy
        p, q = (np.broadcast_to(v, x.shape) for v in f(x, y))
        ok = (np.hypot(p, q) < 1e-9 * scale) & (x >= x0 - 1e-9 * sx) & (x <= x1 + 1e-9 * sx) \
            & (y >= y0 - 1e-9 * sy) & (y <= y1 + 1e-9 * sy)
    found: list[tuple[float, float]] = []
    for xi, yi in zip(x[ok], y[ok]):
        if all(abs(xi - a) > 1e-4 * sx or abs(yi - b) > 1e-4 * sy for a, b in found):
            found.append((xi, yi))
    if len(found) > limit:  # a curve of equilibria, not isolated points
        return []
    # Round-off away: 1e-17 is 0.
    snap = [(0.0 if abs(a) < 1e-7 * sx else a, 0.0 if abs(b) < 1e-7 * sy else b)
            for a, b in sorted(found)]
    if not snap:
        return []
    xs, ys = np.array([a for a, _ in snap]), np.array([b for _, b in snap])
    js = jacobian(f, xs, ys, 1e-5 * sx, 1e-5 * sy)
    return [_classify(a, b, jm) for (a, b), jm in zip(snap, js)]


def _classify(x: float, y: float, j: np.ndarray) -> Equilibrium:
    lam, vec = np.linalg.eig(j)
    tol = 1e-6 * max(float(np.abs(j).max()), 1e-300)
    l1, l2 = complex(lam[0]), complex(lam[1])
    vectors: list[np.ndarray] = []
    if abs(l1.imag) > tol:
        re = l1.real
        kind = "center" if abs(re) <= tol else "stable focus" if re < 0 else "unstable focus"
        if l1.imag < 0:
            l1, l2 = l2, l1
    else:
        a, b = sorted((l1.real, l2.real))
        l1, l2 = complex(a), complex(b)
        if a < -tol and b > tol:
            kind = "saddle"
        elif b < -tol:
            kind = "stable node"
        elif a > tol:
            kind = "unstable node"
        else:
            kind = "degenerate"
        if abs(a - b) > tol:  # distinct: two straight-line directions
            order = np.argsort(lam.real)
            vectors = [np.real(vec[:, k]) for k in order]
    return Equilibrium(x, y, (l1, l2), vectors, kind)


# -- contours and output ----------------------------------------------------------------

def contours(gx: np.ndarray, gy: np.ndarray, z: np.ndarray, level: float) -> list[Path]:
    """The level line of z (on the grid gx × gy) as paths."""
    gen = contourpy.contour_generator(gx, gy, z, line_type="Separate")
    return [Path(np.asarray(p)) for p in gen.lines(level) if len(p) > 1]


def simplify(points: np.ndarray, tol: float) -> np.ndarray:
    """Ramer–Douglas–Peucker: drop points closer than tol to the line their
    neighbours span."""
    if len(points) < 3:
        return points
    keep = np.zeros(len(points), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = points[b] - points[a]
        rel = points[a + 1:b] - points[a]
        norm = math.hypot(*seg)
        dist = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / norm if norm else \
            np.hypot(rel[:, 0], rel[:, 1])
        k = int(np.argmax(dist))
        if dist[k] > tol:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    return points[keep]
