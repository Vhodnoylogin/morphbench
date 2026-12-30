from __future__ import annotations

from math import isfinite
from sys import float_info

import numpy as np

from ..common.i18n import t


def number(value, *, low=-np.inf, high=np.inf):
    if (type(value) not in (int, float) or abs(value) > float_info.max
            or not isfinite(value) or not low <= value <= high):
        raise ValueError(t("fields.number"))
    return float(value)


def vector(values):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError(t("fields.vector"))
    return np.array([number(value) for value in values])


def keys(obj, required, optional=()):
    if not isinstance(obj, dict) or set(required) - obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError(t("fields.parameter"))


def _ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _falloff(distance, radius, feather):
    if feather == 0:
        return (distance <= radius).astype(float)
    return _ease((radius - distance) / (radius * feather))


def axis(points, start, end, mirror=False):
    """Use the reflected axis on the opposite side. Reflect the vector back as well."""
    a, b = vector(start), vector(end)
    direction = b - a
    length = np.linalg.norm(direction)
    if not isfinite(length) or length < 1e-8:
        raise ValueError(t("fields.axis"))
    direction /= length
    relative = points.copy()
    if mirror:
        flip = relative[:, 0] * (a[0] + b[0]) < 0
        relative[flip, 0] *= -1
    relative -= a
    along = relative @ direction
    radial = relative - along[:, None] * direction
    if mirror:
        radial[flip, 0] *= -1
        radial[points[:, 0] == 0, 0] = 0
    return radial, along, length


class _BrushIndex:
    """Restrict each dab to a slab, then evaluate the same spherical falloff."""

    def __init__(self, points, mirror):
        self.points = points
        self.mirror = mirror
        if mirror:
            self.points = points.copy()
            self.points[:, 0] = np.abs(points[:, 0])
        self.dim = np.ptp(self.points, axis=0).argmax()
        self.order = np.argsort(self.points[:, self.dim])
        self.values = self.points[self.order, self.dim]

    def coverage(self, points, radius, feather):
        centers = np.array([vector(p) for p in points])
        if self.mirror:
            centers[:, 0] = np.abs(centers[:, 0])
        # Expand the candidate interval by one ULP. The distance test below
        # decides whether an exact boundary point belongs to a hard brush.
        width = np.nextafter(radius, np.inf)
        starts = self.values.searchsorted(centers[:, self.dim] - width)
        ends = self.values.searchsorted(centers[:, self.dim] + width, side="right")
        coverage = np.zeros(len(self.points))
        for center, lo, hi in zip(centers, starts, ends):
            if lo == hi:
                continue
            rows = self.order[lo:hi] if hi - lo < len(self.points) // 2 else slice(None)
            delta = self.points[rows] - center
            dist = np.sqrt(np.einsum("ij,ij->i", delta, delta))
            coverage[rows] = np.maximum(coverage[rows], _falloff(dist, radius, feather))
        return coverage


def spatial_mask(points, spec, *, brushes=None):
    """Paint and erase soft dabs, optionally restricted to a tapered axis interval."""
    keys(spec, (), ("axis", "strokes", "mirror", "protect", "fade", "invert"))
    for key in ("mirror", "invert"):
        if key in spec and type(spec[key]) is not bool:
            raise ValueError(t("fields.boolean"))
    mirror = spec.get("mirror", False)
    mask = np.ones(len(points))
    if "axis" in spec:
        band = spec["axis"]
        keys(band, ("start", "end", "radius"), ("feather", "ramp"))
        radial, along, length = axis(points, band["start"], band["end"], mirror)
        radius = number(band["radius"], low=1e-8)
        feather = number(band.get("feather", .5), low=0, high=1)
        ramp = number(band.get("ramp", .25), low=0, high=.5)
        mask *= _falloff(np.linalg.norm(radial, axis=1), radius, feather)
        mask *= _falloff(np.abs(along - length / 2), length / 2, 2 * ramp)
    if "strokes" in spec:
        strokes = spec["strokes"]
        if not isinstance(strokes, list) or not strokes:
            raise ValueError(t("fields.strokes"))
        if brushes is None:
            brushes = {}
        if mirror not in brushes:
            brushes[mirror] = _BrushIndex(points, mirror)
        paint = np.ones(len(points)) if isinstance(strokes[0], dict) and strokes[0].get("erase") else np.zeros(len(points))
        for stroke in strokes:
            keys(stroke, ("points", "radius"), ("feather", "erase", "opacity"))
            radius = number(stroke["radius"], low=1e-8)
            feather = number(stroke.get("feather", .7), low=0, high=1)
            strength = number(stroke.get("opacity", 1.), low=0, high=1)
            erase = stroke.get("erase", False)
            if type(erase) is not bool or not isinstance(stroke["points"], list) or not stroke["points"]:
                raise ValueError(t("fields.stroke"))
            coverage = brushes[mirror].coverage(stroke["points"], radius, feather)
            if erase:
                paint *= 1 - strength * coverage
            else:
                np.maximum(paint, strength * coverage, out=paint)
        mask *= paint
    return 1 - mask if spec.get("invert") else mask
