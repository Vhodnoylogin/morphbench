from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True, eq=False, repr=False, match_args=False)
class LayerStat:
    """How well a cover follows the base shape under one and the same morph.

    `contact` - the share of the cover's vertices lying over the shifted area of the base
    shape; `adjacent` - whether the cover is adjacent to the morph, that is, whether it has to
    follow at all; `expected_max` - the largest shift of the skin right under the cover: that
    is how far it should have moved. `ratio` is still taken against the shift of the whole skin.
    """

    morph: str
    base: str
    base_max: float
    follower: str
    follower_max: float
    ratio: float = field(init=False)
    contact: float | None = None
    expected_max: float | None = None
    min_contact: float = 0.0

    def __post_init__(self):
        self.ratio = self.follower_max / self.base_max if self.base_max > 1e-6 else 0.0

    @property
    def missing(self) -> bool:
        return self.follower_max == 0.0

    @property
    def adjacent(self) -> bool | None:
        """None - adjacency was not computed: the base shape is not in the mesh."""
        if self.contact is None:
            return None
        return self.contact >= self.min_contact

    def as_dict(self) -> dict:
        return {"morph": self.morph, "base": self.base,
                "baseMax": round(self.base_max, 3), "follower": self.follower,
                "followerMax": round(self.follower_max, 3), "ratio": round(self.ratio, 3),
                "missing": self.missing,
                "contact": None if self.contact is None else round(self.contact, 3),
                "adjacent": self.adjacent,
                "expectedMax": None if self.expected_max is None
                else round(self.expected_max, 3)}
