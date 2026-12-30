"""Measure distortion of mesh edges for single sliders and combinations."""
from __future__ import annotations

import heapq
import itertools
import math

import numpy as np

from ..common.i18n import t
from ..common.mesh import triangle_edges, vector_lengths, vertex_rows
from .morph import _offset_rows
from .strain_search import amplitude_probe, edge_change, pair_extent, pair_plan
from .strain_stat import StrainStat


class _UnorderedPair(Exception):
    """A NaN score requires the original full sort to preserve its ordering."""


class StrainAnalysis:
    """The edge measurements of an Analyzer over one mesh and morph set."""

    _edges = staticmethod(triangle_edges)

    def _rest(self, shape_name):
        """Keep edges, vectors and lengths together, including empty meshes."""
        if shape_name not in self._baseline:
            shape = self.model.shape(shape_name)
            edges = self._edges(shape.tris)
            span = vertex_rows(shape.verts, edges[:, 1]) - vertex_rows(shape.verts, edges[:, 0])
            self._baseline[shape_name] = (edges, span, vector_lengths(span))
        return self._baseline[shape_name]

    def edges(self, shape_name: str) -> np.ndarray:
        return self._rest(shape_name)[0]

    def edge_lengths(self, shape_name: str):
        """Return rest edges, vectors and lengths, or None for absent or edgeless shapes."""
        rest = self._rest(shape_name) if shape_name in self.model.shapes else None
        return rest if rest and len(rest[0]) else None

    def edge_strain(self, shape_name: str, morph_name: str,
                    amount: float = 1.0) -> tuple[np.ndarray, np.ndarray] | None:
        """Strain of every edge, |after / before - 1|. Returns (edges, strain)."""
        return self._edge_strain(shape_name, morph_name, amount, sparse=False)

    def _edge_strain(self, shape_name, morph_name, amount, *, sparse):
        morph = self.morphs.get(shape_name, morph_name)
        if morph is None or morph.is_empty:
            return None
        base = self.edge_lengths(shape_name)
        if base is None:
            return None
        edges, _, before = base
        moved = morph.apply(self.model.shapes[shape_name].verts, amount)
        if sparse and 3 * morph.vertex_count < len(moved) and np.isfinite(before).all():
            # Unchanged edges contribute exactly zero to the per-vertex maxima.
            mask = np.zeros(len(moved), dtype=bool)
            mask[morph.indices[_offset_rows(morph.indices, len(moved))]] = True
            active = np.flatnonzero(mask.take(edges[:, 0]) | mask.take(edges[:, 1]))
            edges, before = vertex_rows(edges, active), before[active]
        vectors = vertex_rows(moved, edges[:, 0]) - vertex_rows(moved, edges[:, 1])
        return edges, self._strain(before, vectors)

    def vertex_strain(self, shape_name: str, morph_name: str,
                      amount: float = 1.0) -> np.ndarray:
        """The largest edge strain at each vertex - the value the colouring goes by."""
        shape = self.model.shape(shape_name)
        out = np.zeros(shape.vertex_count, dtype=np.float32)
        es = self._edge_strain(shape_name, morph_name, amount, sparse=True)
        if es is None:
            return out
        edges, strain = es
        np.maximum.at(out, edges[:, 0], strain)
        np.maximum.at(out, edges[:, 1], strain)
        return out

    def strain(self, shape_name: str, morph_name: str, amount: float = 1.0,
               threshold: float | None = None) -> StrainStat | None:
        """Edge strain of a shape from one morph. Threshold None - from the settings."""
        threshold = self.strain_threshold if threshold is None else float(threshold)
        es = self.edge_strain(shape_name, morph_name, amount)
        if es is None:
            return None
        edges, strain = es
        return self._stat(shape_name, edges, strain, threshold, morph=morph_name)

    def strain_report(self, amount: float = 1.0, threshold: float | None = None,
                      morph_filter: str | None = None) -> list[StrainStat]:
        out = []
        for shape_name in self.morphs.shape_names():
            if shape_name not in self.model.shapes:
                continue
            for morph_name in sorted(self.morphs.by_shape[shape_name]):
                if morph_filter and morph_filter.lower() not in morph_name.lower():
                    continue
                st = self.strain(shape_name, morph_name, amount, threshold)
                if st is not None:
                    out.append(st)
        out.sort(key=lambda s: -s.max_strain)
        return out

    def displacement(self, shape_name: str, values: dict) -> np.ndarray | None:
        """Total offset of every vertex of a shape under a set {morph: value} - the same as
        Morph.apply one after another, only without copies of the cloud. None - not one morph
        of the set moves this shape (absent, empty, or its value is zero)."""
        shape = self.model.shapes.get(shape_name)
        if shape is None:
            return None
        disp = None
        for name, amount in values.items():
            m = self.morphs.get(shape_name, name)
            if m is None or m.is_empty or float(amount) == 0.0:
                continue
            if disp is None:
                disp = np.zeros((shape.vertex_count, 3), dtype=np.float32)
            m.accumulate(disp, float(amount))
        return disp

    def edge_strain_set(self, shape_name: str,
                        values: dict) -> tuple[np.ndarray, np.ndarray] | None:
        """Strain of every edge under a set {morph: value}, |after / before - 1|. The offsets
        add up; the edge is measured before and after. Returns (edges, strain); None - no such
        shape, no edges, or the set does not move it."""
        base = self.edge_lengths(shape_name)
        if base is None:
            return None
        disp = self.displacement(shape_name, values)
        if disp is None:
            return None
        edges, span, before = base
        # Keep the addition before the subtraction for Float32 rounding.
        vectors = span + vertex_rows(disp, edges[:, 1]) - vertex_rows(disp, edges[:, 0])
        return edges, self._strain(before, vectors)

    _strain = staticmethod(edge_change)

    def _stat(self, shape_name: str, edges: np.ndarray, strain: np.ndarray,
              threshold: float, sliders: dict | None = None, *, morph: str | None = None) -> StrainStat:
        shape = self.model.shape(shape_name)
        worst = strain > threshold
        worst_bounds = None
        if worst.any():
            pts = vertex_rows(shape.verts, edges[worst].T.ravel())
            worst_bounds = (pts.min(axis=0), pts.max(axis=0))
        return StrainStat(shape_name, morph, int(edges.shape[0]), float(strain.max()),
                          float(np.percentile(strain, 99)), int(worst.sum()), threshold,
                          worst_bounds, sliders)

    @staticmethod
    def _values(values: dict) -> dict[str, float]:
        """The set without zeroes: a zero is not a slider, it is the absence of one."""
        return {str(k): float(v) for k, v in values.items() if float(v) != 0.0}

    def strain_set(self, values: dict, threshold: float | None = None) -> list[StrainStat]:
        """Edge strain of every shape under a set {morph: value}.

        The rows are the ones strain_report gives, only with the set in place of the morph
        name; shapes the set does not move are not listed. By decreasing largest strain.
        """
        threshold = self.strain_threshold if threshold is None else float(threshold)
        values = self._values(values)
        out = []
        if not values:
            return out
        for shape_name in self.model.shape_names():
            es = self.edge_strain_set(shape_name, values)
            if es is None:
                continue
            edges, strain = es
            out.append(self._stat(shape_name, edges, strain, threshold, values))
        out.sort(key=lambda s: -s.max_strain)
        return out

    def strain_extent(self, values: dict,
                      threshold: float | None = None) -> tuple[float, int, str | None]:
        """The set over every shape at once: the largest strain, the number of edges over the
        threshold, and the shape where the strain is largest (None - the set moves nothing)."""
        threshold = self.strain_threshold if threshold is None else float(threshold)
        best, over, where = 0.0, 0, None
        for shape_name in self.model.shape_names():
            es = self.edge_strain_set(shape_name, values)
            if es is None:
                continue
            _, strain = es
            over += int((strain > threshold).sum())
            mx = float(strain.max())
            if where is None or mx > best:
                best, where = mx, shape_name
        return best, over, where

    def active_morphs(self) -> list[str]:
        """Sliders that move at least one vertex of at least one shape of the mesh - the ones
        worth walking. Empty ones, and ones whose shapes are not in the mesh, do not count."""
        names = []
        for name in self.morphs.names():
            for shape_name, m in self.morphs.for_morph(name).items():
                if shape_name in self.model.shapes and not m.is_empty:
                    names.append(name)
                    break
        return names

    def _selected(self, morphs):
        active = self.active_morphs()
        if morphs is None:
            return active
        known = set(self.morphs.names())
        selected = set()
        for name in (morphs,) if isinstance(morphs, str) else morphs:
            if not isinstance(name, str) or name not in known:
                raise KeyError(t("core.noSlider", name=name))
            selected.add(name)
        return [name for name in active if name in selected]

    def strain_pairs(self, amount: float = 1.0, threshold: float | None = None,
                     top: int | None = 10, by: str = "max", *, morphs=None) -> list[dict]:
        """The walk of pairs: which two sliders together tear worse than each one alone.

        Every combination of two out of the non-empty morphs, at one value `amount`. A pair
        gets the largest strain and the number of edges over the threshold across every shape,
        the shape where it is largest, the strain of each one alone, and `gain`: how much worse
        the pair is than the worse of the two singles. The order `by`: "max" sorts by the
        largest strain (the top then fills with every pair that contains the worst single),
        "gain" by the addition, that is, by what the combination itself gives. `top` - how many
        of the worst to return, None or 0 - all of them. The optional morphs argument
        limits the search to exact names before any pairs are generated.
        """
        if by not in ("max", "gain"):
            raise ValueError(t("core.pairOrder", value=by))
        threshold = self.strain_threshold if threshold is None else float(threshold)
        amount = float(amount)
        names = self._selected(morphs)
        if len(names) < 2:
            return []
        standard = getattr(self.strain_extent, "__func__", None) is StrainAnalysis.strain_extent
        plan = pair_plan(self, names, amount, threshold) if standard and len(names) >= 5 else None
        if plan is None:
            singles = {n: self.strain_extent({n: amount}, threshold)[0] for n in names}
        else:
            singles = {n: max((s[n].peak for s in plan.values() if n in s), default=0.) for n in names}

        def scores(*, bounded=False):
            for a, b in itertools.combinations(names, 2):
                if plan is None:
                    mx, over, where = self.strain_extent({a: amount, b: amount}, threshold)
                else:
                    mx, over, where = pair_extent(plan, a, b, threshold)
                gain = mx - max(singles[a], singles[b])
                if bounded and (math.isnan(mx) or math.isnan(gain)):
                    raise _UnorderedPair
                yield a, b, mx, gain, over, where

        def rank(pair):
            a, b, mx, gain, _, _ = pair
            return (-gain, -mx, a, b) if by == "gain" else (-mx, a, b)

        # The default report retains only the ten worst pairs. Full reports and negative
        # slice limits still use the original stable ordering, as do unordered scores.
        selected = None
        if isinstance(top, int) and 0 < top < math.comb(len(names), 2):
            try:
                selected = heapq.nsmallest(top, scores(bounded=True), key=rank)
            except _UnorderedPair:
                pass
        if selected is None:
            selected = sorted(scores(), key=rank)
            if top:
                del selected[top:]
        return [{"a": a, "b": b, "amount": amount, "maxStrain": mx, "overThreshold": over,
                 "shape": where, "maxA": singles[a], "maxB": singles[b], "gain": gain,
                 "threshold": threshold} for a, b, mx, gain, over, where in selected]

    def budget(self, threshold: float | None = None, low: float = 0.0, high: float = 1.0,
               resolution: float = 0.005, *, morphs=None) -> list[dict]:
        """Amplitude budget: the value at which each non-empty slider crosses the threshold
        with the largest edge strain over all shapes.

        Sample both directions from zero, bisect the first observed crossing, and
        report the maximum among the sampled steps and the high endpoint. A null
        limit means the scan did not see a crossing. Narrow peaks can fall between
        samples. Optionally restrict the work to named sliders with morphs.
        """
        threshold = self.strain_threshold if threshold is None else float(threshold)
        low, high, resolution = float(low), float(high), float(resolution)
        if not all(map(math.isfinite, (low, high, resolution))) or resolution <= 0:
            raise ValueError(t("core.budgetRange"))
        out = []
        for name in self._selected(morphs):
            probe = amplitude_probe(self, name, threshold)
            top_max, top_shape = probe(high)
            row = {"morph": name, "limit": None, "maxAt": top_max, "shape": top_shape,
                   "threshold": threshold, "high": high}
            # The limit is sought outwards from zero, each side of the range on its own: a
            # value of zero does not tear, and strain is not obliged to grow with the value -
            # a collapsing morph tears in the middle and lets go at the limit. The range is
            # walked in steps, and the first stretch where the threshold is crossed is halved.
            for end, key in ((high, "limit"), (low, "limitLow")):
                if (end > 0.0) == (key == "limitLow") or end == 0.0:
                    continue
                steps = max(4, int(round(abs(end) / max(resolution * 8.0, 1e-6))))
                steps = min(steps, 64)
                a = 0.0
                found = None
                for i in range(1, steps + 1):
                    x = end * i / steps
                    mx, shape = probe(x)
                    row["maxAt"] = max(row["maxAt"], mx)
                    if mx > threshold:
                        found = (a, x, shape)
                        break
                    a = x
                if found is None:
                    continue
                a, b, where = found
                while abs(b - a) > resolution:
                    mid = 0.5 * (a + b)
                    if mid == a or mid == b:
                        break
                    mx, shape = probe(mid)
                    if mx > threshold:
                        b, where = mid, shape
                    else:
                        a = mid
                row[key] = 0.5 * (a + b)
                if key == "limit" or row["limit"] is None:
                    row["shape"] = where
            out.append(row)
        out.sort(key=lambda r: (r["limit"] is None,
                                r["limit"] if r["limit"] is not None else -r["maxAt"]))
        return out
