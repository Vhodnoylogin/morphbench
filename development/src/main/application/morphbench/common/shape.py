"""Indexed geometry, skinning and dominant vertex ownership."""
from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from .bone import Bone
from .bounds import Sphere
from .file_visibility import unknown_visibility
from .frames import HavokBodyFrames, node_matrix, valid_skin_frames
from .mesh import sphere_of


def _array_snapshot(array):
    """A value key for mutable numeric buffers, independent of their memory layout."""
    return array.shape, array.dtype, array.tobytes()


class Shape:
    """One shape of the mesh: the skin, a fur shell, a seam patch, the claws, the eyes."""

    def __init__(self, name: str, verts: np.ndarray, tris: np.ndarray,
                 normals: np.ndarray | None, uvs: np.ndarray | None,
                 bones: dict[str, Bone], textures: list[str] | None = None):
        self.name = name
        self.verts = verts
        self.tris = tris
        self.normals = normals
        self.uvs = uvs
        self.bones = bones
        self.skin_bones: dict[int, Bone] = {}
        self.skin_to_bone = {}
        self._pose_cache = (None, None, None)
        self._posed_vertices = (None, None)
        self.has_skin = bool(bones)
        self.textures = textures or []
        # How the shape is written in the file: the bounding sphere and the block number -
        # for checking it and for patching it.
        self.bound: Sphere | None = None
        self.block: int = -1
        self.file_visibility = unknown_visibility()
        # The dominant bone of each vertex is worked out once: the shapes do not change.
        self._dominant: np.ndarray | None = None

    @property
    def vertex_count(self) -> int:
        return int(self.verts.shape[0])

    @property
    def triangle_count(self) -> int:
        return int(self.tris.shape[0])

    def pose_map(self, nodes):
        """Blend the supplied bone pose after morphs, using the original skin transforms.

        A ragdoll frame must never enter skinning. Refuse an incomplete palette as a
        unit so a mismatch cannot tear the mesh along the edge of a missing bone.
        """
        if (not self.skin_to_bone or not isinstance(nodes, Mapping)
                or isinstance(nodes, HavokBodyFrames) or isinstance(self.skin_to_bone, HavokBodyFrames)):
            return None
        weighted = [name for name, bone in self.bones.items() if bone.weights]
        try:
            palette = np.asarray([nodes.get(name) for name in weighted])
            binds = np.asarray([self.skin_to_bone.get(name) for name in weighted])
        except (TypeError, ValueError, OverflowError):
            return None
        # Replay clients may update the same mapping or even the same arrays in place.
        source, previous, pose = self._pose_cache
        snapshot = weighted, _array_snapshot(palette), _array_snapshot(binds)
        if source is nodes and snapshot == previous:
            return pose
        if binds.shape != palette.shape or binds.dtype.kind not in "fiu" or not valid_skin_frames(palette):
            return None
        pose = self._blend_pose(weighted, palette, binds)
        if pose is not None:
            self._pose_cache = (nodes, snapshot, pose)
            self._posed_vertices = (None, None)
        return pose

    def _blend_pose(self, weighted, palette, binds):
        matrix = np.zeros((self.vertex_count, 3, 4), dtype=np.float64)
        total = np.zeros(self.vertex_count, dtype=np.float64)
        for name, node, bind in zip(weighted, palette, binds, strict=True):
            bone = self.bones[name]
            indices = np.fromiter(bone.weights, dtype=np.int64)
            weights = np.fromiter(bone.weights.values(), dtype=np.float64)
            if ((indices < 0).any() or (indices >= self.vertex_count).any()
                    or (weights < 0).any() or not np.isfinite(weights).all()):
                return None
            if node_matrix(bind.tolist()) is None:
                return None
            frame = node[:3] @ bind
            if not np.isfinite(frame).all():
                return None
            matrix[indices] += weights[:, None, None] * frame
            total[indices] += weights
        if (total <= 0).any() or not np.isfinite(total).all():
            return None
        matrix /= total[:, None, None]
        if not (np.abs(matrix) <= np.finfo(np.float32).max).all():
            return None
        # Keep each coefficient contiguous across vertices for the repeated skinning pass.
        return np.ascontiguousarray(matrix.transpose(1, 2, 0), dtype=np.float32).transpose(2, 0, 1)

    def posed(self, vertices, nodes):
        pose = self.pose_map(nodes)
        if pose is None:
            return vertices
        # Different slider evaluations may return new arrays with identical coordinates.
        snapshot = _array_snapshot(np.asarray(vertices))
        previous, result = self._posed_vertices
        if snapshot == previous:
            return result.copy(order="K")
        result = np.einsum("ijk,ik->ij", pose[:, :, :3], vertices) + pose[:, :, 3]
        self._posed_vertices = (snapshot, result.copy(order="K"))
        return result

    def bounds(self, indices=None) -> tuple[np.ndarray, np.ndarray]:
        """The extent of a cloud of vertices: the least and the greatest along each axis.
        Vertex numbers outside the shape are thrown away: the morph file may have been built
        for another mesh."""
        if indices is None:
            v = self.verts
        else:
            idx = np.asarray(indices, dtype=np.int32)
            v = self.verts.take(idx[(idx >= 0) & (idx < self.vertex_count)], axis=0)
        if v.size == 0:
            return np.zeros(3, np.float32), np.zeros(3, np.float32)
        return v.min(axis=0), v.max(axis=0)

    def sphere(self, indices=None) -> tuple[np.ndarray, float]:
        """The centre and the radius around the whole shape, or around some of its vertices."""
        v = self.verts if indices is None else self.verts[np.asarray(indices, dtype=np.int32)]
        return sphere_of(v)

    def bone(self, name: str) -> Bone | None:
        return self.bones.get(name)

    def bones_containing(self, needle: str) -> list[Bone]:
        low = needle.lower()
        return [b for n, b in self.bones.items() if low in n.lower()]

    def bone_vertices(self, needle: str, exact: bool = False) -> np.ndarray:
        """The numbers of the vertices held by bones with such a name: a substring, case
        ignored, or the exact name. The substring `Finger` gathers every finger."""
        bones = [self.bones.get(needle)] if exact else self.bones_containing(needle)
        ids = {i for bone in bones if bone for i in bone.weights if 0 <= i < self.vertex_count}
        return np.asarray(sorted(ids), dtype=np.int32)

    def dominant_bone(self) -> np.ndarray:
        """For each vertex - the number of the bone that holds it harder than any other.

        This is the answer to "what is this point attached to": it is what shows that the
        palm and the fingers have different owners, and where the border between them runs.
        """
        if self._dominant is None:
            n = self.vertex_count
            best = np.full(n, -1, dtype=np.int32)
            best_w = np.zeros(n, dtype=np.float32)
            for i, bone in enumerate(self.bones.values()):
                indices, weights = bone.rows(n)
                take = weights > best_w[indices]
                selected = indices[take]
                best[selected] = i
                best_w[selected] = weights[take]
            self._dominant = best
        return self._dominant

    def owned_vertices(self, bone_name: str, min_weight: float = 0.0,
                       dominant: bool = True) -> np.ndarray:
        """The numbers of the vertices that belong to the bone with this exact name.

        `dominant` gives a vertex to the bone that holds it harder than any other, and that
        is the default. Without it chains - a tail, the fingers - smear out: neighbouring
        links share the same vertices, each link sees almost the whole tail and swells to
        cover all of it. The weight threshold stays a lower bound all the same: a vertex
        that nobody really holds goes to nobody.
        """
        bone = self.bones.get(bone_name)
        if bone is None:
            return np.zeros(0, dtype=np.int32)
        indices, weights = bone.rows(self.vertex_count)
        take = (weights >= float(min_weight)) & (weights > 0.0)
        if dominant:
            take &= self.dominant_bone()[indices] == self.bone_order().index(bone_name)
        return np.sort(indices[take].astype(np.int32))

    def bone_order(self) -> list[str]:
        return list(self.bones.keys())

    def held_bones(self, min_vertices: int = 1) -> list[str]:
        """The bones this shape really belongs to: dominant over at least `min_vertices` of
        its vertices. A bone with a tiny weight at the edge of the shape does not get in
        here: the head bone holds a little of the neck skin too, but the skin is not the
        head."""
        owners = self.dominant_bone()
        counts = np.bincount(owners[owners >= 0], minlength=len(self.bones))
        minimum = max(1, int(min_vertices))
        return [name for name, count in zip(self.bones, counts) if count >= minimum]

    def __repr__(self) -> str:
        return "Shape(%r, vertices=%d, triangles=%d, bones=%d)" % (
            self.name, self.vertex_count, self.triangle_count, len(self.bones))
