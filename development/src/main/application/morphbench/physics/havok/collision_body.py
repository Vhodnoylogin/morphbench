"""Editable capsule lists with their original topology and material."""
from __future__ import annotations

from ...common.i18n import t
from .capsule import Capsule


class CollisionBody:
    """One physical body: a bone, its capsules and what that body is to the engine."""

    def __init__(self, bone: str, capsules: list[Capsule], physics: dict,
                 kind: str = "bhkRigidBody", shape_kind: str = "bhkCapsuleShape",
                 editable: bool = True, shape_children: list[str] | None = None, *,
                 fixed_topology: bool = False):
        self.bone = bone
        self.capsules = capsules
        self.physics = physics
        self.kind = kind
        self.shape_kind = shape_kind
        # Direct child kinds, not the flattened capsule list: a one-child list is
        # distinct from a direct capsule, and nested/wrapped children have different
        # runtime addresses. None means the original list layout is not known.
        self.shape_children = tuple(shape_children) if shape_children is not None else None
        self.editable = bool(editable)
        self.fixed_topology = fixed_topology
        self._original_capsules = [cap.copy() for cap in capsules]

    @property
    def original(self):
        """Expose the initial numeric rows without sharing arrays with the save baseline."""
        return [(c.p1.copy(), c.p2.copy(), c.radius, c.material, c.block) for c in self._original_capsules]

    @property
    def changed(self) -> bool:
        return (len(self.capsules) != len(self._original_capsules)
                or any(not a.matches(b) for a, b in zip(self.capsules, self._original_capsules)))

    def _editor_fields(self, changed):
        return {"kind": self.kind, "shapeKind": self.shape_kind, "editable": self.editable,
                "fixedTopology": self.fixed_topology, "changed": changed}

    def require_editable(self, *, topology: bool = False) -> None:
        """A partly understood shape cannot safely be replaced by its known capsules."""
        if not self.editable:
            raise ValueError(t("colliderEditor.unsupported", bone=self.bone,
                               kind=self.shape_kind))
        if topology and self.fixed_topology:
            raise ValueError(t("colliderEditor.fixedTopology", bone=self.bone))

    def reset(self) -> None:
        """Restore the loaded shape, including metadata, without advancing its baseline."""
        self.capsules = [cap.copy() for cap in self._original_capsules]

    @property
    def material(self) -> int:
        """The Havok material of the previous shape - new capsules inherit it."""
        return self.capsules[0].material if self.capsules else 0

    @property
    def is_bundle(self) -> bool:
        """A bundle: one body made of several capsules. That is how a shape is made to
        follow a silhouette."""
        return len(self.capsules) > 1

    def refit(self, capsules) -> list[Capsule]:
        """Replace the shape of the body: with one fitted capsule or with a bundle. The new
        capsules get their numbers in order, the material of the previous shape, and no block
        - writing is what gives them that."""
        self.require_editable(topology=True)
        if isinstance(capsules, Capsule):
            capsules = [capsules]
        material = self.material
        out = []
        for i, cap in enumerate(capsules):
            cap.bone, cap.index, cap.block = self.bone, i, -1
            if not cap.material:
                cap.material = material
            out.append(cap)
        self.capsules = out
        return out

    def as_dict(self) -> dict:
        return {
            "bone": self.bone, "kind": self.kind, "capsules": len(self.capsules),
            "physics": self.physics,
            "shapes": [c.as_dict() for c in self.capsules],
        }

    def __repr__(self) -> str:
        return "CollisionBody(%r, capsules=%d)" % (self.bone, len(self.capsules))
