"""Individual Havok capsules and partitioning for bundle fits."""
from __future__ import annotations

import numpy as np

from ...common.frames import node_matrix
from ...common.i18n import t
from ...common.mesh import nearest_batches, vector_lengths, xyz_rows
from ...common.sphere import rounded_point


def _capsule_frame(matrix) -> bool:
    # Composition accumulates the scale error of the NIF and HKX float32
    # transforms. Angular checks and the original matrix remain unchanged.
    return node_matrix(matrix.tolist(), scale_epsilon=2e-6) is not None


def _apply(matrix: np.ndarray, point: np.ndarray) -> np.ndarray:
    v = np.ones(4, dtype=np.float32)
    v[:3] = point
    return (matrix @ v)[:3]


def project_capsules(capsules, matrix):
    """A bundle shares the same rigid frame and scale, including under HKX."""
    scale = None
    for cap in capsules:
        if scale is None:
            if not _capsule_frame(matrix):
                raise ValueError(t("colliders.invalidFrame", bone=cap.bone))
            scale = float(np.linalg.norm(matrix[:3, 0].astype(np.float64)))
        yield Capsule(cap.bone, cap.index, _apply(matrix, cap.p1), _apply(matrix, cap.p2),
                      cap.radius * scale, cap.block, cap.material)


class Capsule:
    """A segment with a thickness: two ends and a radius. The main shape of a character's bodies.

    The ends are in the coordinates of their own bone until the capsule is taken into world
    space by `transformed`. On that move the radius is multiplied by the scale of the bone.
    `block` is the number of the block in the skeleton file - the handle for editing a
    capsule in place; -1 on a capsule that has never been written anywhere.
    """

    __slots__ = ("bone", "index", "p1", "p2", "radius", "block", "material", "source_radii")

    def __init__(self, bone: str, index: int, p1, p2, radius: float, block: int = -1,
                 material: int = 0, *, source_radii=None):
        self.bone = bone
        self.index = int(index)
        self.p1 = np.asarray(p1, dtype=np.float32).reshape(3)
        self.p2 = np.asarray(p2, dtype=np.float32).reshape(3)
        self.radius = float(radius)
        self.block = int(block)
        self.source_radii = source_radii
        # The Havok material is a number out of the file; a new capsule inherits it from
        # the shape it replaces.
        self.material = int(material)

    # ---- fitting to a cloud -----------------------------------------------------------
    @classmethod
    def fit(cls, points, bone: str = "", index: int = 0,
            percentile: float = 90.0) -> "Capsule | None":
        """A capsule fitted to a cloud of points: the axis along the widest spread, the radius
        from the skin.

        The axis is the principal direction of the cloud, the one the points are spread widest
        along: for an arm, a shin or a tail that is the direction of the bone itself. The
        radius is not the largest distance to the axis but a percentile of it: one vertex
        sticking out must not inflate the capsule over a whole limb. The ends step back inwards
        only as far as the hemispheres can still contain the selected skin points. Subtracting
        the radius unconditionally would leave the end rings of a cylinder outside the caps.

        An outlier is thrown out BEFORE the axis is estimated: one vertex poking sideways
        spoils not only the radius - the percentile would have held that - but the axis
        itself: the principal direction of the cloud swings towards it, and the length of
        the limb becomes the width of the capsule. Measuring has to be done from the middle
        rather than from the axis - there is no axis yet; for a long cloud that is safe,
        because its ends hold plenty of points and the threshold rises together with them.
        """
        pts = xyz_rows(points)
        if pts.shape[0] < 4:
            return None
        centre = pts.mean(axis=0)
        rel = pts - centre
        far = vector_lengths(rel)
        keep = far <= max(float(np.percentile(far, 98.0)) * 2.0, 1e-4)
        if keep.sum() >= 4 and not keep.all():
            centre = pts[keep].mean(axis=0)
            rel = pts[keep] - centre
        axis = cls._principal(rel)
        along = rel @ axis
        across = vector_lengths(rel - along[:, None] * axis)
        radius = float(np.percentile(across, float(percentile)))
        if radius <= 1e-4:
            return None
        selected = across <= radius
        slack = np.sqrt(np.maximum(0.0, radius * radius - across[selected] ** 2))
        lo = float(np.min(along[selected] + slack))
        hi = float(np.max(along[selected] - slack))
        # Each retained point constrains the nearest end. Overlapping constraints need
        # only a sphere; otherwise this is the shortest segment for the chosen radius.
        half = max(0.0, (hi - lo) * 0.5)
        mid = centre + axis * ((hi + lo) * 0.5)
        return cls(bone, index, mid - axis * half, mid + axis * half, radius)

    @staticmethod
    def _principal(rel: np.ndarray) -> np.ndarray:
        """The principal direction of a cloud: the one its points are spread widest along."""
        _, _, vh = np.linalg.svd(rel, full_matrices=False)
        return vh[0] / max(float(np.linalg.norm(vh[0])), 1e-6)

    # ---- sizes ------------------------------------------------------------------------
    @property
    def length(self) -> float:
        """Length of the axis between the ends - without the caps on them."""
        # Two finite file-space float32 endpoints can have a distance larger than
        # float32. Measure in doubles so editor summaries remain valid JSON.
        return float(np.linalg.norm(np.subtract(self.p2, self.p1, dtype=np.float64)))

    def _lengths(self):
        length = self.length
        return length, length + 2.0 * self.radius

    @property
    def total(self) -> float:
        """Length of the whole capsule: the axis plus the two half-spheres."""
        return self._lengths()[1]

    @property
    def centre(self) -> np.ndarray:
        return (self.p1 + self.p2) * 0.5

    def transformed(self, matrix: np.ndarray) -> "Capsule":
        return next(project_capsules((self,), matrix))

    def distance_to(self, points: np.ndarray) -> np.ndarray:
        """Distance from every point to the surface of the capsule: minus means inside.

        This is how a fit is checked: positive values at skin vertices mean the capsule does
        not reach the body, negative ones that it pokes out of it.
        """
        pts = xyz_rows(points)
        axis = self.p2 - self.p1
        span = float(axis @ axis)
        if span < 1e-9:
            return vector_lengths(pts - self.p1) - self.radius
        along = np.clip(((pts - self.p1) @ axis) / span, 0.0, 1.0)
        near = self.p1[None, :] + along[:, None] * axis[None, :]
        return vector_lengths(pts - near) - self.radius

    # ---- triangles for the presentation layer -----------------------------------------
    def mesh(self, segments: int = 12) -> tuple[np.ndarray, np.ndarray]:
        """Triangles of the capsule: a cylinder between the ends and a half-sphere on each.

        This is geometry, not a picture: drawing it is left to whoever draws the triangles
        of the skin.
        """
        seg = max(4, int(segments))
        rings = max(2, seg // 3)
        axis = self.p2 - self.p1
        length = float(np.linalg.norm(axis))
        w = axis / length if length > 1e-6 else np.array([0.0, 0.0, 1.0], np.float32)
        # Any pair perpendicular to the axis: take the unit vector least aligned with it.
        tmp = np.eye(3, dtype=np.float32)[int(np.argmin(np.abs(w)))]
        u = np.cross(w, tmp)
        u = u / max(float(np.linalg.norm(u)), 1e-6)
        v = np.cross(w, u)

        angles = np.linspace(0.0, 2.0 * np.pi, seg, endpoint=False, dtype=np.float32)
        circle = (np.cos(angles)[:, None] * u[None, :]
                  + np.sin(angles)[:, None] * v[None, :])

        # Rings: the half-sphere at one end, the seam, the seam, the half-sphere at the other.
        lat = np.linspace(-np.pi / 2.0, 0.0, rings + 1, dtype=np.float32)
        levels = []
        for a in lat:                                    # the lower cap
            levels.append((self.p1 + w * (np.sin(a) * self.radius), np.cos(a)))
        for a in lat[::-1]:                              # the upper cap
            levels.append((self.p2 - w * (np.sin(a) * self.radius), np.cos(a)))

        verts = np.vstack([base[None, :] + circle * (self.radius * float(k))
                           for base, k in levels]).astype(np.float32)
        tris = []
        for r in range(len(levels) - 1):
            a0, b0 = r * seg, (r + 1) * seg
            for i in range(seg):
                j = (i + 1) % seg
                tris.append((a0 + i, b0 + i, b0 + j))
                tris.append((a0 + i, b0 + j, a0 + j))
        return verts, np.asarray(tris, dtype=np.int32)

    def as_dict(self) -> dict:
        return self._row(precise=False)

    def _row(self, *, precise):
        """Editor endpoints and radius must survive the next edit at full precision."""
        length, total = self._lengths()
        return {"bone": self.bone, "index": self.index,
                "p1": self.p1.tolist() if precise else rounded_point(self.p1),
                "p2": self.p2.tolist() if precise else rounded_point(self.p2),
                "radius": self.radius if precise else round(self.radius, 3),
                "length": round(length, 3), "total": round(total, 3)}

    def copy(self) -> "Capsule":
        """An independent capsule, including the source material and block identity."""
        return Capsule(self.bone, self.index, self.p1.copy(), self.p2.copy(), self.radius,
                       self.block, self.material, source_radii=self.source_radii)

    def matches(self, other):
        return (self.block == other.block and self.material == other.material and self.radius == other.radius
                and np.array_equal(self.p1, other.p1) and np.array_equal(self.p2, other.p2))

    def __repr__(self) -> str:
        return "Capsule(%r#%d, length=%.1f, radius=%.1f)" % (
            self.bone, self.index, self.length, self.radius)


SPLIT_METHODS = ("axis", "kmeans")


def principal_axis(points: np.ndarray) -> np.ndarray:
    pts = xyz_rows(points)
    return Capsule._principal(pts - pts.mean(axis=0))


def split_points(points: np.ndarray, count: int, method: str = "kmeans",
                 iterations: int = 30) -> list[np.ndarray]:
    """Cut a cloud into `count` pieces; the answer is lists of point numbers.

    `axis` gives slices of equal count along the principal direction of the cloud: it suits
    limbs, which have one. `kmeans` gives clusters by nearness, started from points spread
    evenly along that same axis: a head has no principal direction, but it does have a skull,
    a face and jaws, and the clusters find those on their own. Empty pieces are dropped.
    """
    pts = xyz_rows(points)
    n = min(len(pts), max(1, int(count)))
    if method not in SPLIT_METHODS:
        raise ValueError(t("colliders.badSplit", have=", ".join(SPLIT_METHODS)))
    if pts.shape[0] == 0:
        return []
    if n == 1:
        return [np.arange(pts.shape[0], dtype=np.int32)]
    relative = pts - pts.mean(axis=0)
    order = np.argsort(relative @ Capsule._principal(relative), kind="stable")
    slices = np.array_split(order, n)
    if method == "axis":
        return [np.sort(chunk.astype(np.int32)) for chunk in slices]
    # k-means: the first centres are the middles of the slices along the axis, then nearness.
    centres = np.stack([pts[chunk].mean(axis=0) for chunk in slices])
    labels = np.zeros(pts.shape[0], dtype=np.int32)
    for iteration in range(max(1, int(iterations))):
        new = np.empty_like(labels)
        for rows, nearest, _ in nearest_batches(pts, centres, squared=True):
            new[rows] = nearest
        if iteration and np.array_equal(new, labels):
            break
        labels = new
        for k in range(centres.shape[0]):
            mine = labels == k
            if mine.any():
                centres[k] = pts[mine].mean(axis=0)
    return [np.flatnonzero(labels == k).astype(np.int32) for k in np.unique(labels)]
