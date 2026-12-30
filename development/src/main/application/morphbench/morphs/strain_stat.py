from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..common.bounds import box_dict


@dataclass(slots=True, eq=False, repr=False, match_args=False)
class StrainStat:
    """Edge strain: by what factor the length of an edge changed under the morph.

    Zero means the shape moved as a whole and kept its form. Large values mean the morph moved
    one end of an edge and not the other: the surface is stretched, or torn. The place of the
    worst edges gives a box - it shows at once where exactly.
    """

    shape: str
    morph: str | None
    edges: int
    max_strain: float
    p99_strain: float
    over_threshold: int
    threshold: float
    worst_bounds: tuple[np.ndarray, np.ndarray] | None
    sliders: dict | None = None

    def as_dict(self) -> dict:
        who = ({"sliders": {k: round(float(v), 3) for k, v in self.sliders.items()}}
               if self.sliders is not None else {"morph": self.morph})
        return {
            "shape": self.shape, **who, "edges": self.edges,
            "maxStrain": round(self.max_strain, 3), "p99Strain": round(self.p99_strain, 3),
            "overThreshold": self.over_threshold, "threshold": self.threshold,
            "worstBounds": box_dict(self.worst_bounds),
        }
