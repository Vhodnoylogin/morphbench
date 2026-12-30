from __future__ import annotations

import math
from pathlib import Path
import struct

import numpy as np

from ...common.i18n import t
from .packfile_layout import _Layout


#: The Havok version every skeleton of every edition of Skyrim is written with; the fields
#: read here are laid out the way it lays them.
VERSION = "hk_2010."


class _Packfile:
    """A packfile opened by PyNifly, with the three classes read here decoded on top."""

    def __init__(self, path: Path, data: bytes, havok):
        if not havok.is_havok_packfile(data):
            raise ValueError(t("ragdoll.notHavok", file=path))
        version = havok.packfile_version(data)
        if not version.startswith(VERSION):
            raise ValueError(t("ragdoll.version", file=path, version=version, want=VERSION + "*"))
        ptr, little = data[0x10], data[0x11]           # the layout rules of the header
        if not little:
            raise ValueError(t("ragdoll.bigEndian", file=path))
        if ptr not in (4, 8):
            raise ValueError(t("ragdoll.pointer", file=path, size=ptr))
        self.havok = havok
        self.path = path
        self.pack = havok.parse_packfile(data)
        self.data = data
        self.base = self.pack.data_start
        self.at = _Layout(ptr)

    # ---- the primitives: offsets are relative to the start of __data__ ---------------------
    def _u32(self, rel: int) -> int:
        return struct.unpack_from("<I", self.data, self.base + rel)[0]

    def _i16(self, rel: int) -> int:
        return struct.unpack_from("<h", self.data, self.base + rel)[0]

    def _floats(self, rel: int, count: int) -> tuple:
        return struct.unpack_from("<%df" % count, self.data, self.base + rel)

    def _object(self, rel: int) -> int | None:
        """Where a pointer to another object leads; those are the global fixups."""
        hit = self.pack.glob.get(rel)
        return None if hit is None else hit[1]

    def _array(self, rel: int) -> tuple[int | None, int]:
        """Where the items of an hkArray start, and how many there are. PyNifly's own helper
        looks for the size where a 64-bit file keeps it, so it is read here by the layout."""
        count = self._u32(rel + self.at.ptr) & 0x3FFFFFFF
        return self.pack.local.get(rel), count

    def _string(self, rel: int) -> str:
        at = self.pack.local.get(rel)
        return "" if at is None else self.pack.cstr(self.base + at)

    def _transform(self, rel: int, *, animation=False) -> np.ndarray:
        """An hkQsTransform - translation, rotation, scale - as a 4x4 matrix."""
        tx, ty, tz, _ = self._floats(rel, 4)
        qx, qy, qz, qw = self._floats(rel + 16, 4)
        sx, sy, sz, _ = self._floats(rel + 32, 4)
        norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
        if animation:
            # FSMP converts hkQsTransform to NiTransform, which has a single scale (X).
            if not all(map(math.isfinite, (tx, ty, tz, norm, sx, sy, sz))) or norm == 0 or min(sx, sy, sz) <= 0:
                raise ValueError("Invalid animation transform")
            sy = sz = sx
        norm = norm or 1.0
        rot = np.asarray(self.havok.quat_to_matrix(qx / norm, qy / norm, qz / norm, qw / norm),
                         dtype=np.float64)
        m = np.eye(4)
        m[:3, :3] = rot * np.array([sx, sy, sz])[None, :]
        m[:3, 3] = (tx, ty, tz)
        return m

    # ---- the three classes --------------------------------------------------------------
    def objects(self, class_name: str) -> list[int]:
        return [o.rel for o in self.pack.objects_of(class_name)]

    def _items(self, field: int, stride: int) -> tuple[int | None, int]:
        at, count = self._array(field)
        end = min(len(self.data), self.pack.hdrs["__data__"].local_fix)
        if at is not None and (at < 0 or self.base + at + stride * count > end):
            raise ValueError(t("ragdoll.unreadable", file=self.path, error="hkArray"))
        return at, count

    def bones(self, skeleton: int) -> list[str]:
        """The names of the bones of an hkaSkeleton, in their order."""
        at, count = self._items(skeleton + self.at.skeleton_bones, self.at.bone_size)
        if at is None:
            return []
        return [self._string(at + i * self.at.bone_size) for i in range(count)]

    def reference_pose(self, skeleton, names, *, rotations=False):
        """Read either hierarchy independently. A missing pose need not break the mapper."""
        try:
            parents, n = self._items(skeleton + self.at.skeleton_parents, 2)
            poses, m = self._items(skeleton + self.at.skeleton_pose, 48)
            if (parents is None or poses is None or not n or n != m or n != len(names)
                    or not all(names) or len({name.casefold() for name in names}) != n
                    or any(not -1 <= self._i16(parents + i * 2) < i for i in range(n))):
                return None, None
            hierarchy, pose = {}, {}
            for i, name in enumerate(names):
                j = self._i16(parents + i * 2)
                hierarchy[name] = parent = names[j] if j >= 0 else None
                if rotations:
                    # The PPB mirror uses the model-space rotations of the ragdoll
                    # reference, independently of animation offsets and NIF scales.
                    q = self._floats(poses + i * 48 + 16, 4)
                    norm2 = sum(x*x for x in q)
                    if not math.isfinite(norm2) or norm2 <= 1e-12:
                        return None, None
                    if abs(norm2 - 1) > 1e-5:
                        q = tuple(x / math.sqrt(norm2) for x in q)
                    local = np.asarray(self.havok.quat_to_matrix(*q), dtype=np.float64)
                    pose[name] = pose[parent] @ local if parent else local
                else:
                    pose[name] = self._transform(poses + i * 48, animation=True)
            return pose, hierarchy
        except (struct.error, ValueError, OverflowError):
            return None, None

    def mapper(self, rel: int) -> tuple[int | None, int | None, list[tuple[int, int, np.ndarray]]]:
        """Skeleton A, skeleton B and the simple pairs: bone of A, bone of B, aFromB."""
        at, count = self._items(rel + self.at.mapper_simple, self.at.simple_size)
        pairs = []
        for i in range(count if at is not None else 0):
            item = at + i * self.at.simple_size
            pairs.append((self._i16(item), self._i16(item + 2),
                          self._transform(item + self.at.simple_transform)))
        return self._object(rel + self.at.mapper_a), self._object(rel + self.at.mapper_b), pairs

    def ragdoll_skeleton(self, rel: int) -> int | None:
        return self._object(rel + self.at.ragdoll_skeleton)
