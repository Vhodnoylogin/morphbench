"""Reuse a single slider's support during combination and amplitude searches."""
from __future__ import annotations

import numpy as np

from ..common.mesh import vector_lengths, vertex_rows
from . import Morph

_PLAN_BYTES = 64 * 1024**2


def edge_change(before: np.ndarray, vectors: np.ndarray) -> np.ndarray:
    """Absolute fractional change, ignoring effectively zero rest lengths."""
    after = vector_lengths(vectors)
    ratio = np.ones(after.shape, dtype=np.result_type(after, before))
    np.divide(after, before, out=ratio, where=before > 1e-5)
    return np.abs(ratio - 1.0).astype(before.dtype, copy=False)


def affected(edges, motion):
    moved = np.any(motion != 0., axis=1)
    return moved[edges[:, 0]] | moved[edges[:, 1]]


def _bits(mask):
    return int.from_bytes(np.packbits(mask, bitorder="little"), "little")


class _Slider:
    """One fixed amplitude on one shape, cached only for the current report."""

    def __init__(self, rest, motion, threshold):
        self.motion = motion
        self.rest = rest
        edges, span, before = rest
        active = affected(edges, motion)
        self.support = _bits(active)
        self.strain = np.zeros_like(before)
        touched = edges[active]
        self.strain[active] = edge_change(before[active], span[active]
                                          + vertex_rows(motion, touched[:, 1])
                                          - vertex_rows(motion, touched[:, 0]))
        self.peak = float(self.strain.max())
        self.over = _bits(self.strain > threshold)
        self.count = self.over.bit_count()

    def combine(self, other, threshold):
        # Include both endpoints, even for a translation whose own strain is zero.
        common = self.support & other.support
        peak = max(self.peak, other.peak)
        if not common:
            return peak, self.count + other.count
        edges, span, before = self.rest
        packed = np.frombuffer(common.to_bytes((len(edges) + 7) // 8, "little"), np.uint8)
        shared = np.unpackbits(packed, count=len(edges), bitorder="little").view(bool)
        rows = np.flatnonzero(shared)
        a, b = edges.take(rows, axis=0).T
        # Preserve the exact Float32 order of displacement followed by edge_strain_set.
        end = vertex_rows(self.motion, b) + vertex_rows(other.motion, b)
        start = vertex_rows(self.motion, a) + vertex_rows(other.motion, a)
        combined = edge_change(before.take(rows), span.take(rows, axis=0) + end - start)
        maximum = float(combined.max())
        if maximum < peak:
            # The two offsets may cancel on the old worst edge.
            outside = ~shared
            maximum = max(maximum, float(self.strain.max(where=outside, initial=0.)),
                          float(other.strain.max(where=outside, initial=0.)))
        over = ((self.over | other.over) & ~common).bit_count() + np.count_nonzero(combined > threshold)
        return maximum, int(over)


def _regular(analyzer, shape, names):
    """Only native Float32 fields have the same rounding when their offsets are staged."""
    fields = analyzer.morphs.by_shape.get(shape, {})
    return all(type(m) is Morph and m.offsets.dtype == np.float32 and m.indices.dtype.kind in "iu"
               for name in names if (m := fields.get(name)) is not None)


def pair_plan(analyzer, names, amount, threshold):
    """Bound auxiliary arrays by mesh size, independent of the number of pairs.

    Larger or custom inputs can always use the streaming scalar implementation.
    """
    if not amount or not np.isfinite(amount) or threshold < 0 or not np.isfinite(threshold):
        return None
    shapes = []
    size = 0
    for shape in analyzer.model.shape_names():
        rest = analyzer.edge_lengths(shape)
        if rest is None:
            continue
        _, span, before = rest
        if before.dtype != np.float32 or not np.isfinite(before).all() or not _regular(analyzer, shape, names):
            return None
        fields = analyzer.morphs.by_shape.get(shape, {})
        active = [name for name in names if name in fields and not fields[name].is_empty]
        # XYZ per vertex, a Float32 and two packed masks per edge, plus object overhead.
        size += len(active) * (12 * analyzer.model.shape(shape).vertex_count + 5 * len(span) + 1024)
        if size > _PLAN_BYTES:
            return None
        if active:
            shapes.append((shape, rest, active))

    plan = {}
    for shape, rest, active in shapes:
        cache = {}
        for name in active:
            motion = analyzer.displacement(shape, {name: amount})
            slider = _Slider(rest, motion, threshold)
            if not np.isfinite(slider.peak):
                return None
            cache[name] = slider
        plan[shape] = cache
    return plan


def pair_extent(plan, a, b, threshold):
    best, over, where = 0., 0, None
    for shape, sliders in plan.items():
        left, right = sliders.get(a), sliders.get(b)
        if left is None and right is None:
            continue
        if left is None or right is None:
            single = left or right
            peak, count = single.peak, single.count
        else:
            peak, count = left.combine(right, threshold)
        over += count
        if where is None or peak > best:
            best, where = peak, shape
    return best, over, where


def amplitude_probe(analyzer, name, threshold):
    """Keep just the moving endpoints while stepping one slider through its range."""
    parts = []
    for shape in analyzer.model.shape_names():
        rest = analyzer.edge_lengths(shape)
        if rest is None:
            continue
        if not _regular(analyzer, shape, (name,)) or not np.isfinite(rest[2]).all():
            def scalar(value):
                mx, _, where = analyzer.strain_extent({name: value}, threshold)
                return mx, where
            return scalar
        motion = analyzer.displacement(shape, {name: 1.})
        if motion is None:
            continue
        edges, span, before = rest
        rows = np.flatnonzero(affected(edges, motion))
        a, b = edges[rows].T
        parts.append((shape, span[rows], before[rows], motion[a], motion[b]))

    def probe(value):
        best, where = 0., None
        if value:
            scale = np.float32(value)
            for shape, span, before, start, end in parts:
                current = edge_change(before, span + end * scale - start * scale)
                peak = float(current.max(initial=0.))
                if where is None or peak > best:
                    best, where = peak, shape
        return best, where
    return probe
