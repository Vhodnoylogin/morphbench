"""Array operations shared by mesh readers, editors and measurements."""
from __future__ import annotations

import numpy as np


def vertex_rows(vertices: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Gather signed file indices quickly and preserve NumPy indexing for other inputs."""
    return vertices.take(indices, axis=0) if indices.dtype.kind == "i" else vertices[indices]


def vector_lengths(vectors: np.ndarray) -> np.ndarray:
    """Euclidean lengths without a general reduction over each three-component vector."""
    if vectors.shape[-1] != 3 or vectors.dtype not in (np.float32, np.float64):
        return np.linalg.norm(vectors, axis=-1)
    squared = vectors * vectors
    return np.sqrt(squared[..., 0] + squared[..., 1] + squared[..., 2])


def vertex_groups(labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Group equal rows lexicographically, retaining vertex order within each group."""
    order = np.lexsort(labels.T[::-1])
    rows = labels[order]
    boundary = np.ones(len(rows) + 1, dtype=bool)
    boundary[1:-1] = np.any(rows[1:] != rows[:-1], axis=1)
    return order, np.flatnonzero(boundary)


def indexed_rows(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sorted unique rows and the original-to-unique index, including UV seams."""
    order, bounds = vertex_groups(rows)
    ids = np.empty_like(order)
    ids[order] = np.repeat(np.arange(len(bounds) - 1), np.diff(bounds))
    return rows[order[bounds[:-1]]], ids


def triangle_key(triangles, *, oriented=False):
    """Ignore face order. Only the FRTRI association also ignores winding."""
    faces = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    if oriented:
        order = (faces.argmin(axis=1)[:, None] + np.arange(3)) % 3
        ordered = np.take_along_axis(faces, order, axis=1)
    else:
        ordered = np.sort(faces, axis=1)
    return ordered[np.lexsort(ordered.T[::-1])]


def triangle_edges(tris: np.ndarray, *, counts=False):
    """Unique undirected non-loop edges, optionally with face occurrence counts."""
    # Sort integer columns directly, so shared edges are adjacent in either winding.
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    start, end = np.concatenate((a, b, c)), np.concatenate((b, c, a))
    lo, hi = np.minimum(start, end), np.maximum(start, end)
    del start, end
    order = np.lexsort((hi, lo))
    lo, hi = lo[order], hi[order]
    change = np.ones(len(lo) + 1, dtype=bool)
    change[1:-1] = (lo[1:] != lo[:-1]) | (hi[1:] != hi[:-1])
    if counts:
        # Count all runs before discarding loops, including interleaved loops.
        uses = np.diff(np.flatnonzero(change))
        uses = uses[lo[change[:-1]] != hi[change[:-1]]]
    keep = change[:-1] & (lo != hi)
    edges = np.column_stack((lo[keep], hi[keep]))
    return (edges, uses) if counts else edges


def vertex_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """The normal at every vertex: the sum of the normals of the adjoining triangles, each
    weighted by its area, brought to unit length. A vertex with no triangles points up."""
    v = np.asarray(verts, dtype=np.float32).reshape(-1, 3)
    out = np.zeros_like(v)
    if tris is not None and len(tris):
        faces = np.asarray(tris, dtype=np.int32).reshape(-1, 3)
        a, b, c = v[faces[:, 0]], v[faces[:, 1]], v[faces[:, 2]]
        face = np.cross(b - a, c - a)          # length is twice the area: the weight comes free
        for k in range(3):
            np.add.at(out, faces[:, k], face)
    n = np.linalg.norm(out, axis=1, keepdims=True)
    flat = n[:, 0] < 1e-12
    out = out / np.maximum(n, 1e-12)
    out[flat] = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    return out.astype(np.float32)


def sphere_of(points: np.ndarray) -> tuple[np.ndarray, float]:
    """The centre and the radius of a sphere around a cloud of points: the middle of the
    extent and the greatest distance to it. An empty cloud gives zero at the origin."""
    pts = np.asarray(points, dtype=np.float32).reshape(-1, 3)
    if pts.shape[0] == 0:
        return np.zeros(3, dtype=np.float32), 0.0
    centre = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    return centre, float(vector_lengths(pts - centre).max())
