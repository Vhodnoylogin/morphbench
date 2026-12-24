"""Bounding spheres: file-space coverage of a mesh's configured morph range.

Every shape carries a sphere in the file - a centre and a radius. Morphs can move vertices
outside that sphere. This module measures file-space reach; it does not observe whether
the engine preserves or recomputes bounds, or whether a runtime shape is rendered.

What is worked out here is the sphere covering **everything the shape can turn into**: rest,
every slider at its maximum (and at its minimum, when the limit is negative), all the sliders
at once, and the worst set for each vertex - those sliders that carry it away from the centre.
The search avoids unnecessary slack, which can add rendering work if the engine uses that
bound for culling. Nothing here about rendering or about the file format: where the sphere sits
in the file is `NifPatch`'s business.
"""
from __future__ import annotations

import numpy as np


def rounded_point(point, digits=3):
    """Unbox NumPy coordinates together, keeping Python's rounding at ties."""
    if type(point) is np.ndarray and point.dtype.kind == "f":
        point = point.tolist()
    return [round(float(value), digits) for value in point]


def box_dict(bounds) -> dict | None:
    """Report axis-aligned bounds in model units, rounded only for display."""
    lo, hi = bounds if bounds is not None else (None, None)
    if lo is None:
        return None
    return {"min": rounded_point(lo, 1), "max": rounded_point(hi, 1)}


def vertex_rows(vertices: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Gather signed file indices quickly and preserve NumPy indexing for other inputs."""
    return vertices.take(indices, axis=0) if indices.dtype.kind == "i" else vertices[indices]


def vector_lengths(vectors: np.ndarray) -> np.ndarray:
    """Euclidean lengths without a general reduction over each three-component vector."""
    if vectors.shape[-1] != 3 or vectors.dtype not in (np.float32, np.float64):
        return np.linalg.norm(vectors, axis=-1)
    squared = vectors * vectors
    return np.sqrt(squared[..., 0] + squared[..., 1] + squared[..., 2])


def vertex_groups(labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Group equal rows lexicographically, retaining vertex order within each group."""
    order = np.lexsort(labels.T[::-1])
    rows = labels[order]
    boundary = np.ones(len(rows) + 1, dtype=bool)
    boundary[1:-1] = np.any(rows[1:] != rows[:-1], axis=1)
    return order, np.flatnonzero(boundary)


class Sphere:
    """A centre and a radius - as the file holds them and as they ought to be."""

    __slots__ = ("centre", "radius")

    def __init__(self, centre, radius: float):
        self.centre = np.asarray(centre, dtype=np.float32).reshape(3)
        self.radius = float(radius)

    def reach(self, points: np.ndarray) -> float:
        """How far from this sphere's centre the cloud reaches."""
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        return float(np.linalg.norm(pts - self.centre, axis=1).max()) if pts.size else 0.0

    def as_dict(self) -> dict:
        return {"centre": rounded_point(self.centre), "radius": round(self.radius, 3)}

    def __repr__(self) -> str:
        return "Sphere(%s, r=%.2f)" % (self.centre.round(2).tolist(), self.radius)


def enclosing_sphere(points: np.ndarray, iterations: int = 100, start=None) -> Sphere:
    """Search for a tighter sphere covering a cloud, without an optimality guarantee.

    It starts from the middle of the bounding box (or from the centre the caller names);
    then the centre is dragged towards the farthest point in shrinking steps (the
    Badoiu-Clarkson iteration), and at every step the radius is taken from the farthest point
    OF THE WHOLE CLOUD - so the sphere covers everything after any number of steps, and the
    steps only make it tighter. The centre with the smallest sphere is the one kept; it
    cannot come out worse than the start.
    """
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if pts.shape[0] == 0:
        return Sphere(np.zeros(3, np.float32), 0.0)
    if start is None:
        start = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    best_c = np.asarray(start, dtype=np.float32).reshape(3)
    best_r = float("inf")
    # Compare candidates at the Float32 centres the file can actually store.
    c = best_c.astype(np.float64)
    axes = np.ascontiguousarray(pts.T)
    d = np.empty(len(pts), dtype=np.float64)
    delta = np.empty_like(d)
    for k in range(1, max(1, int(iterations)) + 2):
        centre = c.astype(np.float32)
        # Reuse the two scratch vectors. Take the root before argmax to preserve ties.
        np.subtract(axes[0], centre[0], out=d)
        np.square(d, out=d)
        for i in (1, 2):
            np.subtract(axes[i], centre[i], out=delta)
            np.square(delta, out=delta)
            d += delta
        np.sqrt(d, out=d)
        far = int(d.argmax())
        r = float(d[far])
        if r < best_r:
            best_c, best_r = centre, r
        c = c + (pts[far] - c) / (k + 1.0)
    return Sphere(best_c, best_r)


class Reach:
    """Reach over the configured additive morph range. Named sample states guide the
    centre search; they are not an exhaustive set of slider combinations. reach_exact
    evaluates corners per vertex group at a fixed centre, with a conservative coordinate
    box for groups above the cap. needed uses that reach for its final radius.

    A shape with no vertices at all is a normal thing in someone else's mesh - a name kept
    for its properties, a stump left by an exporter - and it reaches nowhere. Every answer
    here is zero for it and none of them is an error: refusing the file would take the other
    shapes of the mesh down with it."""

    def __init__(self, rest: np.ndarray, deltas: dict[str, np.ndarray],
                 low: float = 0.0, high: float = 1.0):
        self.rest = np.asarray(rest, dtype=np.float32).reshape(-1, 3)
        self.deltas = {n: np.asarray(d, dtype=np.float32).reshape(-1, 3) for n, d in deltas.items()}
        self.low, self.high = float(low), float(high)

    def states(self, centre) -> dict[str, np.ndarray]:
        """Named clouds: rest, each slider, all at once, the worst set from the centre."""
        c = np.asarray(centre, dtype=np.float64).reshape(3)
        out = {"rest": self.rest}
        if not self.deltas:
            return out
        total = np.zeros_like(self.rest, dtype=np.float64)
        low_total = np.zeros_like(total) if self.low < 0.0 else None
        for name, d in self.deltas.items():
            high = np.multiply(d, self.high, dtype=np.float64)
            total += high
            out["%s=%g" % (name, self.high)] = self.rest + high
            if low_total is not None:
                low = np.multiply(d, self.low, dtype=np.float64)
                low_total += low
                out["%s=%g" % (name, self.low)] = self.rest + low
        out["all=%g" % self.high] = self.rest + total
        if low_total is not None:
            out["all=%g" % self.low] = self.rest + low_total
        away = self.rest - c
        worst = self.rest.copy()
        for d in self.deltas.values():
            dot = np.einsum("ij,ij->i", d, away)
            worst = worst + d * np.where(dot > 0.0, self.high, self.low if self.low < 0.0 else 0.0)[:, None]
        out["worst"] = worst
        return out

    def cloud(self, centre) -> np.ndarray:
        return np.vstack(list(self.states(centre).values()))

    def reach_exact(self, centre, cap: int = 12) -> tuple[float, str, int]:
        """The farthest from the centre any vertex can sit under ANY set of sliders - and
        the set that puts it there.

        The distance |rest + sum x_i d_i - c| is convex in x, so the largest value is at a
        corner of the cube of values, where every slider stands at one of its limits. There
        are 2^N corners, but only the k sliders that touch a vertex act on it, so 2^k corners
        are tried per group of vertices sharing one set - on a body that is hundreds of groups
        of three to six sliders. Vertices touched by more than `cap` sliders are measured by
        a conservative coordinate-box bound, and their number is returned
        third: as long as it is zero the answer is exact.
        """
        c = np.asarray(centre, dtype=np.float64).reshape(3)
        names = list(self.deltas)
        if self.rest.shape[0] == 0:
            return 0.0, "rest", 0
        local = self.rest - c
        rest_reach = float(np.linalg.norm(local, axis=1).max())
        if not names:
            return rest_reach, "rest", 0
        stack = np.stack([self.deltas[k] for k in names], axis=1)            # (n, m, 3)
        touch = np.any(stack != 0.0, axis=2)                                  # (n, m)
        best, best_state, over = rest_reach, "rest", 0
        lo, hi = self.low, self.high
        # The first slider occupies the high bit, preserving Boolean row order on ties.
        order, edges = vertex_groups(np.packbits(touch, axis=1, bitorder="big"))
        tables = {}
        for begin, end in zip(edges[:-1], edges[1:]):
            idx = order[begin:end]
            cols = np.flatnonzero(touch[idx[0]])
            k = int(cols.size)
            if k == 0:
                continue
            if k > int(cap):
                over += int(idx.size)
                # Bound each coordinate over every allowed slider value. The box may be
                # wider than the true reachable cloud, but never understates its reach.
                d = stack[idx][:, cols, :].astype(np.float64)
                a, b = d * lo, d * hi
                lower = local[idx] + np.minimum(a, b).sum(axis=1)
                upper = local[idx] + np.maximum(a, b).sum(axis=1)
                farthest = np.maximum(np.abs(lower), np.abs(upper))
                r = float(np.linalg.norm(farthest, axis=1).max())
                if r > best:
                    best, best_state = r, "worst"
                continue
            if k not in tables:
                # All groups of this width use the same limits and corner order.
                bits = np.arange(1 << k)[:, None] & (1 << np.arange(k))
                tables[k] = np.where(bits, hi, lo)
            corners = tables[k]
            for start in range(0, idx.size, 512):
                rows = idx[start:start + 512]
                d = stack[rows[:, None], cols]                                # (v, k, 3)
                pos = local[rows][None, :, :] + np.einsum("ck,vkd->cvd", corners, d)
                dist = np.linalg.norm(pos, axis=2)                             # (2^k, v)
                ci, vi = np.unravel_index(int(np.argmax(dist)), dist.shape)
                r = float(dist[ci, vi])
                if r > best:
                    best = r
                    best_state = ",".join("%s=%g" % (names[cols[j]], corners[ci, j])
                                          for j in range(k) if corners[ci, j] != 0.0) or "rest"
        return best, best_state, over

    def farthest(self, sphere: Sphere, single: bool = False) -> tuple[str, float]:
        """Which state goes farthest from the centre of the sphere, and by how much.
        Without `single` the corners are searched exactly (`reach_exact`); with `single`
        only the lone sliders are compared: what is to blame all by itself."""
        if not single:
            r, state, _ = self.reach_exact(sphere.centre)
            return state, r
        best, reach = "rest", 0.0
        for name, pts in self.states(sphere.centre).items():
            if name in ("rest", "worst") or name.startswith("all="):
                continue
            r = sphere.reach(pts)
            if r > reach:
                best, reach = name, r
        return best, reach

    def needed(self, margin: float = 1.0, iterations: int = 100, start=None,
               cap: int = 12) -> Sphere:
        """The sphere covering every state, with `margin` to spare (a share of the radius,
        1 being none).

        The worst set depends on the centre and the centre depends on the cloud, hence two
        passes: the cloud taken from the middle of the rest pose gives a centre, the cloud
        taken from that centre gives the final sphere. The radius is always measured over the
        whole cloud, then reach_exact covers the configured range at the chosen centre
        (conservatively for over-cap vertices). A `start` the caller names is also evaluated;
        the radius before margin cannot exceed the reach evaluated at that centre.
        """
        return self.fit_with_reach(margin, start, cap, iterations)[0]

    def fit_with_reach(self, margin: float, start, cap: int,
                       iterations: int = 100) -> tuple[Sphere, tuple[float, str, int] | None]:
        """Return the fitted sphere and, when supplied, the original centre's reach report."""
        if self.rest.shape[0] == 0:
            original = None if start is None else (0.0, "rest", 0)
            return Sphere(np.zeros(3, np.float32), 0.0), original
        low, high = self.rest.min(axis=0).astype(np.float64), self.rest.max(axis=0)
        centre = enclosing_sphere(self.cloud((low + high) * 0.5), iterations, start).centre
        centre = enclosing_sphere(self.cloud(centre), iterations, centre).centre
        exact, _, _ = self.reach_exact(centre, cap)
        original = None if start is None else self.reach_exact(start, cap)
        if original is not None and original[0] < exact:
            centre, exact = start, original[0]
        return Sphere(centre, exact * max(1.0, float(margin))), original
