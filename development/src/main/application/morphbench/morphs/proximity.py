from __future__ import annotations

import numpy as np

from ..common.mesh import vertex_groups


class Proximity:
    """Who lies under whom: for every vertex of the cover, the nearest vertex of the base
    shape within the radius, or -1 when there is no base shape nearby.

    Computed once per pair of shapes and reused by every morph: this is work done once, not in
    the hot path. The search runs over a uniform grid with a cell the size of the radius:
    candidates are taken from the 27 neighbouring cells, and the exact distance decides.
    """

    __slots__ = ("radius", "nearest", "distance")

    _OFFSETS = np.array([(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                         for dz in (-1, 0, 1)], dtype=np.int64)
    # Limit temporary arrays for the 27 neighbouring cells and for dense distance tables.
    _CELL_BATCH = 16
    _PAIR_BATCH = 65536

    def __init__(self, follower_verts: np.ndarray, base_verts: np.ndarray, radius: float):
        self.radius = float(radius)
        self.nearest, self.distance = self._build(
            np.asarray(follower_verts, dtype=np.float32).reshape(-1, 3),
            np.asarray(base_verts, dtype=np.float32).reshape(-1, 3), self.radius)

    @staticmethod
    def _keys(cells: np.ndarray) -> np.ndarray:
        # Three cell coordinates in one number; the shift by 2**20 makes them non-negative.
        c = cells + (1 << 20)
        return (c[..., 0] << 42) | (c[..., 1] << 21) | c[..., 2]

    @classmethod
    def _candidates(cls, cells, base_keys):
        """Yield base indices in neighbour order, preserving input order within a cell."""
        order = np.argsort(base_keys, kind="stable")
        keys = base_keys[order]
        for start in range(0, len(cells), cls._CELL_BATCH):
            block = cells[start:start + cls._CELL_BATCH]
            neighbours = cls._keys(block[:, None, :] + cls._OFFSETS)
            left = np.searchsorted(keys, neighbours, side="left")
            right = np.searchsorted(keys, neighbours, side="right")
            for lo, hi in zip(left, right):
                ranges = [order[x:y] for x, y in zip(lo, hi) if y > x]
                yield np.concatenate(ranges) if ranges else None

    @classmethod
    def _build(cls, fv: np.ndarray, bv: np.ndarray, radius: float):
        n = fv.shape[0]
        nearest = np.full(n, -1, dtype=np.int32)
        dist = np.full(n, np.inf, dtype=np.float32)
        if n == 0 or bv.shape[0] == 0 or radius <= 0.0:
            return nearest, dist
        bkeys = cls._keys(np.floor(bv / radius).astype(np.int64))
        cells = np.floor(fv / radius).astype(np.int64)
        # The cover is grouped by the cells themselves, not by the packed keys: two far-apart
        # cells can share a key, and then a group would get someone else's neighbours. On the
        # base side a shared key only adds candidates, which the distance then throws out.
        order, bounds = vertex_groups(cells)
        candidates = cls._candidates(cells[order[bounds[:-1]]], bkeys)
        for a, b, cand in zip(bounds[:-1], bounds[1:], candidates):
            if cand is None:
                continue
            x, y, z = np.ascontiguousarray(bv[cand].T)
            batch = max(1, cls._PAIR_BATCH // len(cand))
            for start in range(a, b, batch):
                members = order[start:min(start + batch, b)]
                u, v, w = fv[members].T[:, :, None]
                # Round to Float32 distances before choosing the first tied candidate.
                d = np.sqrt((u - x)**2 + (v - y)**2 + (w - z)**2)
                j = d.argmin(axis=1)
                best = d[np.arange(len(members)), j]
                ok = best <= radius
                nearest[members[ok]] = cand[j[ok]]
                dist[members[ok]] = best[ok]
        return nearest, dist

    @property
    def covered(self) -> np.ndarray:
        """Mask of the cover vertices with the base shape under them within the radius."""
        return self.nearest >= 0
