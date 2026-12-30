from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..common.bounds import box_dict


@dataclass(slots=True, eq=False, repr=False, match_args=False)
class MorphStat:
    """One morph on one shape of the mesh, summed up."""

    shape: str
    morph: str
    vertices: int
    max_shift: float
    mean_shift: float
    bounds: tuple[np.ndarray, np.ndarray] | None

    @property
    def is_empty(self) -> bool:
        return self.vertices == 0

    def as_dict(self) -> dict:
        return {
            "shape": self.shape, "morph": self.morph, "vertices": self.vertices,
            "maxShift": self.max_shift, "meanShift": self.mean_shift,
            "bounds": box_dict(self.bounds),
        }
