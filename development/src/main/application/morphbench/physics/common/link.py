from __future__ import annotations


class Link:
    """A link of a chain: the bone, how many vertices of which shapes of the mesh it holds,
    and who its parent is inside the chain (or the support outside it)."""

    __slots__ = ("bone", "number", "counts", "parent")

    def __init__(self, bone: str, number: int, counts: dict[str, int], parent: str | None = None):
        self.bone = bone
        self.number = int(number)
        self.counts = dict(counts)
        self.parent = parent

    @property
    def vertices(self) -> int:
        return sum(self.counts.values())

    def as_dict(self) -> dict:
        return {"bone": self.bone, "number": self.number, "vertices": self.vertices,
                "parent": self.parent,
                "shapes": {k: v for k, v in sorted(self.counts.items()) if v}}
