"""Spatial operations on displacement fields in the unposed NIF shape frame."""
from __future__ import annotations

from functools import cached_property
from hashlib import sha256
from math import isfinite

import numpy as np

from ..common.i18n import t
from ..common.mesh import face_vectors, indexed_rows, triangle_edges
from .mask import _BrushIndex, _ease, axis, keys, number, spatial_mask, vector


def fingerprint(vertices, faces):
    """A recipe binds both rest positions and ordered triangle indices."""
    return {"vertices": len(vertices), "triangles": len(faces),
            "positions": sha256(np.asarray(vertices, dtype="<f4").tobytes()).hexdigest(),
            "topology": sha256(np.asarray(faces, dtype="<u4").tobytes()).hexdigest()}


class FieldMesh:
    """Keep the original indexing. Only neighbour and boundary queries weld UV splits."""

    def __init__(self, vertices, faces):
        v, f = np.asarray(vertices, dtype="<f4"), np.asarray(faces)
        if (v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.isfinite(v).all()
                or f.ndim != 2 or f.shape[1] != 3 or f.dtype.kind not in "iu"
                or (f.size and (f.min() < 0 or f.max() >= len(v)))):
            raise ValueError(t("fields.mesh"))
        self.points = v.astype(float)
        self.faces = f.astype("<u4")
        self._distances = {}
        self._brushes = {}
        self.identity = fingerprint(v, self.faces)

    @cached_property
    def weld(self):
        positions, ids = indexed_rows(self.points.round(3))
        edges, uses = triangle_edges(ids[self.faces], counts=True)
        return positions, ids, edges, np.unique(edges[uses == 1])

    def boundary(self, protection):
        if protection == "none":
            return np.zeros(len(self.points), dtype=bool)
        positions, ids, _, boundary = self.weld
        if protection == "joins":
            # Reference-space Skyrim body joins. Ignore openings concealed by underwear.
            x, _, z = positions[boundary].T
            boundary = boundary[(z > 108) | ((np.abs(x) > 22) & (z < 81)) | (z < 13)]
        elif protection != "boundary":
            raise ValueError(t("fields.protection"))
        return np.isin(ids, boundary)

    def _distance_to(self, protection, protected):
        # Reference vertices and the two boundary selections are immutable.
        # A slider drag can reuse distances even when the fade width changes.
        if protection not in self._distances:
            positions, ids, _, _ = self.weld
            anchors = positions[np.unique(ids[protected])]
            distances = np.full(len(self.points), np.inf)
            for anchor in anchors:
                diff = self.points - anchor
                np.minimum(distances, np.einsum("ij,ij->i", diff, diff), out=distances)
            self._distances[protection] = np.sqrt(distances)
        return self._distances[protection]

    def mask(self, spec):
        mask = spatial_mask(self.points, spec, brushes=self._brushes)
        protection = spec.get("protect", "boundary")
        protected = self.boundary(protection)
        fade = number(spec.get("fade", 0.), low=0)
        if fade and protected.any():
            mask *= _ease(self._distance_to(protection, protected) / fade)
        mask[protected] = 0.
        return mask

    def smooth(self, field, weights, steps):
        if type(steps) is not int or not 1 <= steps <= 64:
            raise ValueError(t("fields.steps"))
        coords, ids, edges, _ = self.weld
        src, dst = np.concatenate((edges, edges[:, ::-1])).T
        degree = np.bincount(dst, minlength=len(coords))
        counts = np.bincount(ids)
        value = field.copy()
        for _ in range(steps):
            for col in value.T:
                welded = np.bincount(ids, col) / counts
                neighbours = np.bincount(dst, welded[src], minlength=len(coords)).astype(float, copy=False)
                np.divide(neighbours, degree, where=degree > 0, out=neighbours)
                col += (neighbours[ids] - col) * weights * (degree[ids] > 0)
        return value

    def diagnostics(self, before, after, protection="boundary", section=None, *, contours=None, visible=None):
        """Compare the actual previews, so a locked join may retain a stock offset."""
        n0, n1 = face_vectors(before, self.faces), face_vectors(after, self.faces)
        dot = np.einsum("ij,ij->i", n0, n1)
        inverted = np.flatnonzero(dot < 0)
        collapsed = np.flatnonzero((np.linalg.norm(n0, axis=1) > 1e-10)
                                   & (np.linalg.norm(n1, axis=1) <= 1e-10))
        joins = self.boundary(protection)
        distances = np.linalg.norm(after - before, axis=1)
        result = {"inverted": inverted.tolist(), "collapsed": collapsed.tolist(),
                  "joinCount": int(joins.sum()), "joinShift": float(distances[joins].max(initial=0)),
                  "maxShift": float((distances if visible is None else distances[visible]).max(initial=0))}
        if section is not None:
            keys(section, ("origin", "normal"), ("radius",))
            origin, normal = vector(section["origin"]), vector(section["normal"])
            length = np.linalg.norm(normal)
            if length < 1e-8 or not isfinite(length):
                raise ValueError(t("fields.normal"))
            radius = number(section["radius"], low=1e-8) if "radius" in section else np.inf
            result["section"] = [self.section(xyz, origin, normal / length, radius, contours=contours)
                                 for xyz in (before, after)]
        return result

    def section(self, points, origin, normal, radius, *, contours=None):
        """Length of the mesh/plane intersection. Report open cuts separately."""
        distance = (points - origin) @ normal
        side = distance[self.faces] >= 0
        faces = self.faces[side.any(axis=1) & ~side.all(axis=1)]
        if not len(faces):
            if contours is not None:
                contours.append(np.empty((0, 2, 3)))
            return {"length": 0., "segments": 0, "closed": False}
        pairs = faces[:, [[0, 1], [1, 2], [2, 0]]]
        a, b = pairs[(distance[pairs[:, :, 0]] >= 0) != (distance[pairs[:, :, 1]] >= 0)].T
        t = distance[a] / (distance[a] - distance[b])
        ends = (points[a] + t[:, None] * (points[b] - points[a])).reshape(-1, 2, 3)
        keep = (np.linalg.norm(ends - origin, axis=2) <= radius).all(axis=1)
        ends = ends[keep]
        # Half-open cuts can share a complete edge in a plane tangent to a ridge.
        _, ids = indexed_rows(ends.reshape(-1, 3).round(5))
        pairs = np.sort(ids.reshape(-1, 2), axis=1)
        unique, indices = np.unique(pairs[pairs[:, 0] != pairs[:, 1]], axis=0, return_index=True)
        segments = ends[pairs[:, 0] != pairs[:, 1]][indices]
        if contours is not None:
            contours.append(segments)
        length = np.linalg.norm(segments[:, 0] - segments[:, 1], axis=1).sum()
        degrees = np.unique(unique, return_counts=True)[1]
        return {"length": float(length), "segments": len(segments),
                "closed": bool(len(degrees) and np.all(degrees == 2))}
