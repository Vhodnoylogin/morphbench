"""Sparse skin weights for one bone on one shape."""
from dataclasses import KW_ONLY, dataclass, field

import numpy as np


@dataclass(eq=False, slots=True)
class Bone:
    name: str
    weights: dict[int, float]
    _: KW_ONLY
    block: int | None = None
    node_name: str | None = None
    wrapper_labels: tuple[str, ...] = ()
    _cache: tuple = field(default=(None, None, None), init=False, repr=False)

    def add_weights(self, pairs):
        """Merge repeated palette slots and same-name blocks without losing weight."""
        for index, weight in pairs:
            self.weights[index] = self.weights.get(index, 0.) + weight

    @property
    def vertex_count(self) -> int:
        return len(self.weights)

    def rows(self, count):
        """Read the current dictionary, clipping only for geometry queries."""
        snapshot, ids, values = self._cache
        if self.weights != snapshot:
            snapshot = self.weights.copy()
            ids = np.fromiter(snapshot, dtype=np.intp, count=len(snapshot))
            values = np.fromiter(snapshot.values(), dtype=np.float32, count=len(snapshot))
            ids.flags.writeable = values.flags.writeable = False
            self._cache = snapshot, ids, values
        if len(ids) and (ids.min() < 0 or ids.max() >= count):
            keep = (ids >= 0) & (ids < count)
            return ids[keep], values[keep]
        return ids, values

    def mask(self, count: int) -> np.ndarray:
        """Weights in vertex order, zero outside the bone."""
        out = np.zeros(count, dtype=np.float32)
        ids, out_values = self.rows(count)
        out[ids] = out_values
        return out

    def __repr__(self) -> str:
        return "Bone(%r, vertices=%d)" % (self.name, self.vertex_count)
