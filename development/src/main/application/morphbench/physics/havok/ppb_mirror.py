"""PPB 3 mirror policy for body-local endpoints (CapFix.cpp, 7cd6f23)."""

from __future__ import annotations

import re

import numpy as np

from .ppb import NODES

LEFT = {
    "Hand": "NPC L Hand [LHnd]", "Fore": "NPC L Forearm [LLar]",
    "Upper": "NPC L UpperArm [LUar]", "Thigh": "NPC L Thigh [LThg]",
    "Calf": "NPC L Calf [LClf]", "Foot": "NPC L Foot [Lft ]",
}
_X = np.diag([-1., 1., 1.])
_TAG = re.compile(r"\s+\[[^\[\]]+\]$")


def _identity(name):
    # Some werewolf nodes carry the opposite bracket tag. Keep the anatomical
    # side from the full stem and reject multiple candidates for that stem.
    return _TAG.sub("", name.strip()).casefold()


def unique_bone(names, target):
    key = _identity(target)
    matches = [name for name in names if _identity(name) == key]
    return matches[0] if len(matches) == 1 else None


def mirror_plan(ragdoll, slot, tolerance=0.05):
    """Resolve a right/left pair without inventing a left child of a central list.

    A missing HKX gives the documented provisional X reflection. Its source is
    explicit so it cannot qualify as a matched live pair or enable a transfer.
    """
    if slot not in LEFT:
        return None
    if (isinstance(tolerance, bool) or not isinstance(tolerance, (float, int))
            or not 0 <= tolerance < 100):
        tolerance = 0.05
    out = dict(slot=slot, mode="fallback", matrix=_X.tolist(), tolerance=tolerance,
               reason="missing_reference", verified=False)
    if ragdoll is None or not ragdoll.ragdoll_rotations:
        return out
    names = ragdoll.ragdoll_bones
    right = names.get(unique_bone(names, NODES[slot]))
    left = names.get(unique_bone(names, LEFT[slot]))
    if not right or not left or right == left:
        return dict(out, reason="ambiguous_pair")
    poses = ragdoll.ragdoll_rotations
    if right not in poses or left not in poses:
        return dict(out, reason="missing_pair")
    rr, rl = (np.asarray(poses[bone], dtype=float) for bone in (right, left))
    if any(rot.shape != (3, 3) or not np.isfinite(rot).all() or
           abs(np.linalg.det(rot) - 1) > 0.01 for rot in (rr, rl)):
        return dict(out, reason="invalid_rotation")
    computed = rl.T @ _X @ rr
    if not np.isfinite(computed).all() or np.max(np.abs(computed.T @ computed - np.eye(3))) > 0.01:
        return dict(out, reason="invalid_rotation")
    deviation = float(np.max(np.abs(computed - _X)))
    use = deviation > tolerance
    return dict(out, mode="hkx" if use else "x", reason=None, verified=True, deviation=deviation,
                right=right, left=left, matrix=(computed if use else _X).tolist())


def reflected(geometry, mapping):
    """Reflect the two endpoints. The local radius and source record stay unchanged."""
    matrix = np.asarray(mapping["matrix"])
    return dict(geometry, p1=(matrix @ geometry["p1"]).tolist(), p2=(matrix @ geometry["p2"]).tolist())
