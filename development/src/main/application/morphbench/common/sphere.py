"""Bounding spheres in the coordinate precision of the model."""

import numpy as np

from .mesh import vector_lengths, xyz_rows


def rounded_point(point, digits=3):
    """Unbox NumPy coordinates together, keeping Python's rounding at ties."""
    if type(point) is np.ndarray and point.dtype.kind == "f":
        point = point.tolist()
    return [round(float(value), digits) for value in point]


class Sphere:
    """A centre and a radius - as the file holds them and as they ought to be."""

    __slots__ = ("centre", "radius")

    def __init__(self, centre, radius: float):
        self.centre = np.asarray(centre, dtype=np.float32).reshape(3)
        self.radius = float(radius)

    def reach(self, points: np.ndarray) -> float:
        """How far from this sphere's centre the cloud reaches."""
        pts = xyz_rows(points, np.float64)
        return float(vector_lengths(pts - self.centre).max()) if pts.size else 0.0

    def as_dict(self) -> dict:
        return {"centre": rounded_point(self.centre), "radius": round(self.radius, 3)}

    def __repr__(self) -> str:
        return "Sphere(%s, r=%.2f)" % (self.centre.round(2).tolist(), self.radius)


def enclosing_sphere(points: np.ndarray, iterations: int = 100, start=None) -> Sphere:
    """Search for a tighter sphere covering a cloud, without an optimality guarantee.

    It starts from the middle of the bounding box (or from the centre the caller names);
    then the centre is dragged towards the farthest point in shrinking steps (the
    Badoiu-Clarkson iteration), and at every step the radius is taken from the farthest point
    OF THE WHOLE CLOUD - so the sphere covers everything after any number of steps, and the
    steps only make it tighter. The centre with the smallest sphere is the one kept; it
    cannot come out worse than the start.
    """
    pts = xyz_rows(points, np.float64)
    if pts.shape[0] == 0:
        return Sphere(np.zeros(3, np.float32), 0.0)
    if start is None:
        start = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    best_c = np.asarray(start, dtype=np.float32).reshape(3)
    best_r = float("inf")
    # Compare candidates at the Float32 centres the file can actually store.
    c = best_c.astype(np.float64)
    axes = np.ascontiguousarray(pts.T)
    d = np.empty(len(pts), dtype=np.float64)
    delta = np.empty_like(d)
    for k in range(1, max(1, int(iterations)) + 2):
        centre = c.astype(np.float32)
        # Reuse the two scratch vectors. Take the root before argmax to preserve ties.
        np.subtract(axes[0], centre[0], out=d)
        np.square(d, out=d)
        for i in (1, 2):
            np.subtract(axes[i], centre[i], out=delta)
            np.square(delta, out=delta)
            d += delta
        np.sqrt(d, out=d)
        far = int(d.argmax())
        r = float(d[far])
        if r < best_r:
            best_c, best_r = centre, r
        c = c + (pts[far] - c) / (k + 1.0)
    return Sphere(best_c, best_r)
