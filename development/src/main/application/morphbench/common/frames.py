"""Conversions and checks shared by NIF skinning, collider and physics frames."""
import itertools
import math

import numpy as np

from .numbers import finite_number


class HavokBodyFrames(dict[str, np.ndarray]):
    """Body and bone transforms can have identical names and numeric values."""

    def copy(self):
        return type(self)(self)


def nif_matrix(buf, dtype=np.float64):
    """NIF transform in game units. Only the basis carries uniform scale."""
    matrix = np.eye(4, dtype=dtype)
    matrix[:3, :3] = np.asarray(buf.rotation, dtype=dtype) * float(buf.scale)
    matrix[:3, 3] = np.asarray(buf.translation, dtype=dtype)
    return matrix


def valid_skin_frames(nodes):
    """Check a palette of bone transforms without orthogonalizing its measured axes."""
    if (nodes.ndim != 3 or nodes.shape[1:] != (4, 4) or nodes.dtype.kind not in "fiu"
            or not np.isfinite(nodes).all() or not (nodes[:, 3] == (0, 0, 0, 1)).all()):
        return False
    basis = nodes[:, :3, :3].astype(np.float64, copy=False)
    # VRIK skin poses showed a relative singular-value spread up to 1.52e-4.
    # Bound both shear and unequal scale, independently of rotation and actor size.
    try:
        with np.errstate(over="ignore", invalid="ignore"):
            determinant = np.linalg.det(basis)
            scales = np.linalg.svd(basis, compute_uv=False)
    except np.linalg.LinAlgError:
        return False
    # The blended map is stored as float32. Reject scale that would collapse there.
    return (np.isfinite(determinant).all() and (determinant > 0).all()
            and (scales[:, -1] >= np.finfo(np.float32).tiny).all()
            and (scales[:, 0] <= 1.0002 * scales[:, -1]).all())


def node_matrix(frame, *, scale_epsilon=1e-6):
    """A finite affine row-major 4x4 node frame (never a Havok body frame)."""
    if isinstance(frame, dict):
        if frame.get("source", "node") in ("ragdoll", "havok", "body"):
            return None
        frame = frame.get("matrix")
    try:
        rows = [[finite_number(value) for value in row] for row in frame]
    except (TypeError, ValueError):
        return None
    if len(rows) != 4 or any(len(row) != 4 for row in rows):
        return None
    if rows[3] != [0.0, 0.0, 0.0, 1.0]:
        return None
    # A sheared/nonuniform/singular node frame has no unambiguous angular glyph.
    columns = [[rows[row][col] for row in range(3)] for col in range(3)]
    lengths = [math.sqrt(sum(value * value for value in col)) for col in columns]
    if not all(math.isfinite(size) and size > 0 for size in lengths):
        return None
    epsilon = 1e-6  # Numerical equality, not a physical/configurable threshold.
    if max(lengths) - min(lengths) > scale_epsilon * max(lengths):
        return None
    for a, b in itertools.combinations(range(3), 2):
        if abs(sum(x * y for x, y in zip(columns[a], columns[b]))) > epsilon * lengths[a] * lengths[b]:
            return None
    determinant = (rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1])
                   - rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0])
                   + rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0]))
    return rows if math.isfinite(determinant) and determinant > 0 else None


def transform_point(basis, origin, point):
    """Map local XYZ using a row-major basis and translation in game units."""
    x, y, z = point[:3]
    return [offset + sum((row[0] * x, row[1] * y, row[2] * z)) for row, offset in zip(basis, origin)]


def projected_segments(points, project):
    """Project each vertex once and keep neighbouring line endpoints independent."""
    for a, b in itertools.pairwise(map(project, points)):
        yield a.copy(), b
