from __future__ import annotations

from math import isfinite

import numpy as np

from ..common.i18n import t
from ..common.numbers import is_number


def number(value, *, low=-np.inf, high=np.inf):
    if type(value) not in (int, float) or not is_number(value) or not low <= value <= high:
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


def spatial_mask(points, spec):
    """Return the axis weights and radial directions from the same projection."""
    keys(spec, (), ("axis", "mirror", "protect", "fade", "invert"))
    radial = None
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
    return (1 - mask if spec.get("invert") else mask), radial
