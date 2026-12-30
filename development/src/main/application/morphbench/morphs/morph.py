"""Sparse offsets applied to a single indexed shape."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..common.i18n import t
from ..common.mesh import vector_lengths, vertex_rows


def _offset_rows(indices: np.ndarray, count: int) -> slice | np.ndarray:
    """Select matching index and offset rows. The usual full slice needs no copies."""
    return indices < count if indices.size and indices.max() >= count else slice(None)


@dataclass(slots=True, eq=False)
class Morph:
    """One slider on one shape of the mesh: which vertices it moves, and by how much."""

    name: str
    shape_name: str
    indices: np.ndarray
    offsets: np.ndarray

    @property
    def vertex_count(self) -> int:
        return int(self.indices.shape[0])

    @property
    def is_empty(self) -> bool:
        """An empty morph is a quiet breakage: it is in the file, it takes a value and
        reads back by the same number - and yet it moves not a single vertex."""
        return self.vertex_count == 0

    def checked_rows(self, count, *, error="fields.offsets"):
        """Check an editable field once. Return sorted rows without changing the file order."""
        ids, xyz = self.indices, self.offsets
        valid = (ids.ndim == 1 and ids.dtype.kind in "iu" and xyz.shape == (len(ids), 3)
                 and len(ids) <= count and np.isfinite(xyz).all())
        if valid and len(ids) and not (ids[1:] > ids[:-1]).all():
            order = ids.argsort()
            ids, xyz = ids[order], xyz[order]
            valid = not (ids[1:] == ids[:-1]).any()
        if not valid or (len(ids) and (ids[0] < 0 or ids[-1] >= count)):
            raise ValueError(t(error, shape=self.shape_name, morph=self.name))
        return ids, xyz

    def lengths(self, *, mask: np.ndarray | None = None) -> np.ndarray:
        """Return Float64 lengths of all offsets or only those selected by a mask."""
        if self.is_empty:
            return np.zeros(0, dtype=np.float64)
        offsets = self.offsets if mask is None else self.offsets[mask]
        # Square in Float64 to preserve both ends of the Float32 input range.
        return vector_lengths(offsets.astype(np.float64, copy=False))

    @property
    def max_shift(self) -> float:
        lens = self.lengths()
        return float(lens.max()) if lens.size else 0.0

    @property
    def mean_shift(self) -> float:
        lens = self.lengths()
        return float(lens.mean()) if lens.size else 0.0

    def apply(self, verts: np.ndarray, amount: float = 1.0) -> np.ndarray:
        """A new cloud of vertices; the one passed in is left alone."""
        if self.is_empty or amount == 0.0:
            return verts
        out = verts.copy()
        self.accumulate(out, amount)
        return out

    def accumulate(self, out: np.ndarray, amount: float) -> None:
        """Add offsets to a caller-owned buffer, clipping larger source meshes."""
        if self.is_empty or amount == 0.0:
            return
        rows = _offset_rows(self.indices, len(out))
        indices = self.indices[rows]
        # Gather before writing so a repeated index still uses the last offset.
        moved = vertex_rows(out, indices)
        moved += self.offsets[rows] * np.float32(amount)
        out[indices] = moved

    def region(self, shape) -> tuple[np.ndarray, np.ndarray] | None:
        """Whereabouts on the body the vertices this morph moves lie."""
        if self.is_empty:
            return None
        return shape.bounds(self.indices)

    def __repr__(self) -> str:
        return "Morph(%r/%r, vertices=%d, max=%.2f)" % (
            self.shape_name, self.name, self.vertex_count, self.max_shift)
