"""PPB 3.0 drive calculations for a supplied pose, in Skyrim game units.

The input is the capsule *before* follow, plus its animation-to-body mapper.
PelvisFollow consumes scene rotations. BodyFollow consumes local TRACK_POSE
transforms. A scene approximation of the latter is labelled separately.
"""
from __future__ import annotations

import numpy as np

from ...common.frames import node_matrix, transform_point
from ...common.numbers import finite_number
from .ppb import NODES
from .ppb_weights import BODY, PELVIS, SOURCES, WORLD

_NAMES = tuple(NODES)
_COM = NODES["Com"]
_PELVIS = SOURCES[0]


def _number(x):
    return finite_number(x.item() if isinstance(x, np.generic) else x)


def _vector(vec):
    if not isinstance(vec, (tuple, list, np.ndarray)) or len(vec) != 3:
        raise ValueError("invalid_vector")
    return [_number(x) for x in vec]


def _basis(frame, *, rigid=True):
    """Read an affine frame and split its rotation, translation and *one* scale."""
    if isinstance(frame, dict) and "rotation" in frame:
        try:
            rot = [_vector(row) for row in frame["rotation"]]
            pos = _vector(frame["translation"])
            scale = _number(frame.get("scale", 1.))
            if scale <= 0 or len(rot) != 3:
                raise ValueError("invalid_frame")
            matrix = np.eye(4)
            matrix[:3, :3] = np.asarray(rot)
            matrix[:3, 3] = pos
        except (KeyError, TypeError):
            raise ValueError("invalid_frame") from None
    else:
        values = node_matrix(frame.tolist() if isinstance(frame, np.ndarray) else frame,
                             scale_epsilon=2e-6)
        if values is None:
            raise ValueError("invalid_frame")
        matrix = np.asarray(values, dtype=float)
        scale = float(np.linalg.norm(matrix[:3, 0]))
        matrix[:3, :3] /= scale
    r = matrix[:3, :3]
    if ((rigid and abs(scale - 1) > 2e-6) or abs(np.linalg.det(r) - 1) > 1e-3 or
            np.max(np.abs(r.T @ r - np.eye(3))) > 1e-3):
        raise ValueError("invalid_rotation")
    return matrix, scale


def _chain(parents, start):
    seen = {}
    while start is not None:
        if start not in parents or start in seen:
            raise ValueError("invalid_hierarchy")
        seen[start] = len(seen)
        start = parents[start]
    return seen


def _relative(parents, pose, body, source):
    """The pose of source in body space, ignoring common ancestors and local scale."""
    a, b = _chain(parents, body), _chain(parents, source)
    join = next((name for name in a if name in b), None)
    if join is None:
        raise ValueError("disconnected_hierarchy")

    def walk(chain):
        out = np.eye(4)
        for name in chain:
            if name == join:
                break
            if name not in pose:
                raise ValueError("missing_pose: " + name)
            local, _ = _basis(pose[name], rigid=False)
            out = local @ out
        return out

    return np.linalg.inv(walk(a)) @ walk(b)


def _pelvis_weights(wa, wb, full, knob):
    if knob < .5:
        return 0., 0.
    return (1., 1.) if knob < 1.5 or full else (wa, wb)


def motion_rule(family, role, controls=None, *, world=False):
    """Return per-end weights. Unassigned weight stays with the original body."""
    controls = controls or {}
    data = PELVIS.get(family, {}).get(role) if not world else None
    if data:
        knob = _number(controls.get("pelvisFollow", 2))
        a, b = _pelvis_weights(*data, knob)
        return dict(group="Pelvis", driver="pelvisFollow", slot="Com", side="center",
                    enabled=knob >= .5, fullByRule=data[2], skin=list(data[:2]),
                    weights=[{_PELVIS: w} if w else {} for w in (a, b)])
    if world:
        pair = WORLD.get(family, {}).get(role)
        if pair is not None:
            return dict(group="World", driver=None, slot=None, side=None, enabled=None,
                        weights=[{SOURCES[i]: w for i, w in end} for end in pair])
    else:
        row = BODY.get(family, {}).get(role)
        if row is not None:
            group, slot, left, *ends = row
            key = "bodyFollow" + group
            on = _number(controls.get(key, 1)) > .5
            return dict(group=group, driver=key, slot=_NAMES[slot],
                        side="left" if left else "right" if slot in (2, 8) else "center",
                        enabled=on, weights=[{SOURCES[i]: w for i, w in end} if on else {}
                                             for end in ends])
    return dict(group="Rigid", enabled=False, weights=[{}, {}], driver=None, slot=None, side=None)


def to_world(local, body):
    """Apply a rigid body frame. Input geometry already includes actor scale."""
    transform, _ = _basis(body)
    rotation, offset = transform[:3, :3].tolist(), transform[:3, 3].tolist()
    radius = _number(local["radius"])
    if radius <= 0:
        raise ValueError("invalid_radius")
    return dict(p1=transform_point(rotation, offset, _vector(local["p1"])),
                p2=transform_point(rotation, offset, _vector(local["p2"])), radius=radius)


class DrivePose:
    """One immutable input pose for PPB projections. Do not mix samples or actors."""

    def __init__(self, ragdoll, *, nodes=None, track=None):
        self.ragdoll = ragdoll
        self.nodes = nodes or {}
        self.track = track
        self._frames = {}
        self._motions = {}

    def _node(self, bone):
        if bone not in self.nodes:
            raise ValueError("missing_node: " + bone)
        if bone not in self._frames:
            self._frames[bone] = _basis(self.nodes[bone], rigid=False)
        return self._frames[bone]

    def _motion(self, bone, source, scale):
        key = (bone, source, scale)
        if key in self._motions:
            return self._motions[key]
        mapping = self.ragdoll.offset(bone) if self.ragdoll else None
        if mapping is None:
            raise ValueError("missing_mapper: " + bone)
        m, _ = _basis(mapping)
        if bone == _COM:
            # PelvisFollow rotates about the hip joint, ignoring scene translations.
            parent, _ = self._node(bone)
            child, _ = self._node(source)
            g = np.eye(4)
            g[:3, :3] = parent[:3, :3].T @ child[:3, :3]
        else:
            parents = getattr(self.ragdoll, "animation_parents", None)
            rest = self.ragdoll.animation_pose
            if not parents or not rest:
                raise ValueError("missing_reference")
            ref = _relative(parents, rest, bone, source)
            if self.track is not None:
                now = _relative(parents, self.track, bone, source)
            else:
                parent, size = self._node(bone)
                child, _ = self._node(source)
                now = np.linalg.inv(parent) @ child
                now[:3, 3] /= size
            g = now @ np.linalg.inv(ref)
        relative = np.linalg.inv(m) @ g @ m
        relative[:3, 3] *= scale
        self._motions[key] = relative
        return relative

    def project(self, geometry, *, bone, family, role, controls=None, scale=1., body=None):
        """Predict a local capsule and optionally its world endpoints for a measured body.

        scale is the uniform pre-drive capsule scale. A missing driver or invalid
        pose raises an error instead of quietly returning an unchanged capsule.
        """
        size = _number(scale)
        radius = size * _number(geometry["radius"])
        if size <= 0 or radius <= 0 or not np.isfinite(radius):
            raise ValueError("invalid_scale_or_radius")
        rule = motion_rule(family, role, controls)
        group = rule["group"]
        kind = "rigid"
        if rule["enabled"]:
            kind = ("scene_rotation" if group == "Pelvis" else
                    "track_pose" if self.track is not None else "scene_estimate")
            expected = NODES[rule["slot"]].split(" [")[0]
            if rule["side"] == "left":
                expected = expected.replace("NPC R ", "NPC L ")
            if bone.split(" [")[0] != expected:
                raise ValueError("role_bone_mismatch")
        out = {}
        for name, weights in zip(("p1", "p2"), rule["weights"], strict=True):
            point = np.asarray(_vector(geometry[name])) * size
            shifted = point.copy()
            for source, w in weights.items():
                m = self._motion(bone, source, size)
                shifted += w * (m[:3, :3] @ point + m[:3, 3] - point)
            if not np.isfinite(shifted).all():
                raise ValueError("invalid_projection")
            out[name] = shifted.tolist()
        out["radius"] = radius
        if rule["enabled"] and np.linalg.norm(np.subtract(out["p1"], out["p2"])) < .01:
            raise ValueError("short_segment")
        return dict(local=out, world=to_world(out, body) if body is not None else None, rule=rule,
                    pose=kind, scale=size, source="configured_before_follow", liveConfirmed=False)
