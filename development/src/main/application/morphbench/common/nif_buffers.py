"""Owned NumPy buffers for the BSTriShape ABI shared by both launchers."""

import numpy as np

from .mesh import xyz_rows


def texture_coordinates(shape):
    """PyNifly can throw when an optional UV array is absent."""
    try:
        uvs = shape.uvs
    except Exception:
        return None
    return np.asarray(uvs, dtype=np.float32).reshape(-1, 2) if uvs else None


def mesh_buffers(shape, library):
    """Copy SSE mesh streams once. Other shape types may override their layout."""
    if type(shape) is not getattr(library, "BSTriShape", None):
        normals = xyz_rows(shape.normals) if shape.normals else None
        return xyz_rows(shape.verts), xyz_rows(shape.tris, np.int32), normals, texture_coordinates(shape), None

    props = shape.properties
    dll = library.nifly
    handles = shape.file._handle, shape._handle
    n = props.vertexCount

    def stream(reader, count, width=3, dtype=np.float32):
        # Lengths are in scalars on input. The DLL returns complete rows.
        data = np.zeros((count, width), dtype=dtype)
        actual = reader(*handles, data.ctypes, data.size, 0)
        if actual != count and not (actual == 0 and reader is dll.getNormalsForShape):
            raise RuntimeError(f"{reader.__name__} returned {actual} of {count} rows")
        return data

    verts = stream(dll.getVertsForShape, n)
    tris = stream(dll.getTriangles, props.triangleCount, dtype=np.uint16).astype(np.int32)
    normals = stream(dll.getNormalsForShape, n) if n else None
    uvs = stream(dll.getUVs, n, 2) if n and props.hasUV else None

    # Nifly indexes one weight per vertex per palette slot. Reuse that upper
    # bound instead of scanning all vertices twice (first just for the size).
    pairs = np.empty(n, dtype=library.VERTEX_WEIGHT_PAIR)

    def weights(slot):
        # Fetch handles from the live owner. A callback retained after close
        # must not dispatch a stale pair of addresses to native code.
        count = dll.getShapeBoneWeights(shape.file._handle, shape._handle, slot, pairs.ctypes, n)
        if not 0 <= count <= n:
            raise RuntimeError(f"getShapeBoneWeights returned {count} of {n} rows")
        return pairs[:count].tolist()

    return verts, tris, normals, uvs, weights
