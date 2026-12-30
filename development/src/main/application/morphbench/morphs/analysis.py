"""Measure morph coverage, layer contact and edge strain.

A slider may exist yet move no vertices. A cover only needs to follow skin near
the moved region, so contact is measured against nearby base vertices. A pair
of otherwise safe sliders can stretch a seam together. Reuse each shape's rest
edges for single sliders, combinations and the amplitude budget search.
"""
from __future__ import annotations

import numpy as np

from . import _offset_rows, _unordered_names
from .layer_stat import LayerStat
from .morph_stat import MorphStat
from .proximity import Proximity
from .strain import StrainAnalysis, StrainStat


class Analyzer(StrainAnalysis):
    """Computes analyses over a mesh and a set of morphs. Draws nothing and prints nothing."""

    def __init__(self, model, morph_set, contact_radius: float = 6.0,
                 min_contact: float = 0.02, strain_threshold: float = 0.25,
                 bone_share_min: float = 0.02, left_behind_min: float = 0.35,
                 bone_min_vertices: int = 8):
        # The defaults repeat DEFAULTS from config.py: the analyzer is usable with no settings
        # at all, and the facade passes the values from morphbench.json in here.
        self.model = model
        self.morphs = morph_set
        self.contact_radius = float(contact_radius)
        self.min_contact = float(min_contact)
        self.strain_threshold = float(strain_threshold)
        self.bone_share_min = float(bone_share_min)
        self.left_behind_min = float(left_behind_min)
        self.bone_min_vertices = int(bone_min_vertices)
        self._baseline = {}
        self._prox: dict[tuple[str, str], Proximity] = {}

    # ---- sliders ----------------------------------------------------------------------
    def morph_stats(self, morph_filter: str | None = None,
                    shape_filter: str | None = None) -> list[MorphStat]:
        out: list[MorphStat] = []
        for shape_name in self.morphs.shape_names():
            if shape_filter and shape_filter.lower() not in shape_name.lower():
                continue
            shape = self.model.shapes.get(shape_name)
            for morph_name in sorted(self.morphs.by_shape[shape_name]):
                if morph_filter and morph_filter.lower() not in morph_name.lower():
                    continue
                m = self.morphs.by_shape[shape_name][morph_name]
                bounds = m.region(shape) if shape is not None else None
                lengths = m.lengths()
                out.append(MorphStat(shape_name, morph_name, m.vertex_count,
                                     float(lengths.max()) if lengths.size else 0.0,
                                     float(lengths.mean()) if lengths.size else 0.0, bounds))
        return out

    def empty_morphs(self) -> list[MorphStat]:
        return [MorphStat(shape, name, 0, 0.0, 0.0, None)
                for shape in self.morphs.shape_names()
                for name, morph in sorted(self.morphs.by_shape[shape].items())
                if morph.is_empty]

    def declared_but_absent(self, expected: list[str]) -> list[str]:
        """Sliders that were expected in the file and not found there. This is how a morph the
        builder lost silently shows up: the recipe has it, the file has no trace of it."""
        have = _unordered_names(self.morphs, expected)
        return [name for name in expected if name not in have]

    # ---- layers -----------------------------------------------------------------------
    def proximity(self, follower: str, base: str) -> Proximity:
        """The nearest base vertices under the cover; computed once per pair."""
        key = (follower, base)
        if key not in self._prox:
            self._prox[key] = Proximity(self.model.shape(follower).verts,
                                        self.model.shape(base).verts, self.contact_radius)
        return self._prox[key]

    def layers(self, morph_name: str, base: str = "body",
               only_adjacent: bool = False) -> list[LayerStat]:
        """How the covers follow the base shape under this morph.

        By default every shape is listed, as before, but each one now carries `contact` and
        `adjacent`. With `only_adjacent` only those lying over shifted skin are left - the
        ones that have to follow.
        """
        touched = self.morphs.for_morph(morph_name)
        base_morph = touched.get(base)
        base_shape = self.model.shapes.get(base)
        base_max = base_morph.max_shift if base_shape is None and base_morph else 0.0
        moved = shift = None
        if base_shape is not None:
            moved = np.zeros(base_shape.vertex_count, dtype=bool)
            shift = np.zeros(base_shape.vertex_count, dtype=np.float32)
            if base_morph is not None and not base_morph.is_empty:
                keep = _offset_rows(base_morph.indices, base_shape.vertex_count)
                lens = base_morph.lengths()[keep]
                indices = base_morph.indices[keep]
                moved[indices] = True
                shift[indices] = lens
                # The shift of the skin goes by the same vertices as the shifted area:
                # numbers past the end of the shape do not count.
                base_max = float(lens.max()) if lens.size else 0.0
        out = []
        for shape_name in sorted(self.model.shape_names()):
            if shape_name == base:
                continue
            m = touched.get(shape_name)
            contact = expected = None
            if moved is not None:
                near = self.proximity(shape_name, base).nearest
                over = (near >= 0) & moved[np.maximum(near, 0)]
                contact = float(over.mean()) if over.size else 0.0
                expected = float(shift[near[over]].max()) if over.any() else 0.0
            st = LayerStat(morph_name, base, base_max, shape_name,
                           m.max_shift if m else 0.0, contact, expected, self.min_contact)
            if only_adjacent and not st.adjacent:
                continue
            out.append(st)
        return out

    # ---- bindings ---------------------------------------------------------------------
    def bone_load(self, shape_name: str, needle: str | None = None) -> list[tuple[str, int]]:
        """How many vertices each bone holds. This is how it shows that the palm and the
        fingers have different owners, and by how much the fingers outweigh them."""
        shape = self.model.shape(shape_name)
        rows = [(b.name, b.vertex_count) for b in shape.bones.values()
                if needle is None or needle.lower() in b.name.lower()]
        rows.sort(key=lambda r: -r[1])
        return rows

    def _bone_coverage(self, shape_name, morph_name):
        """Yield the intersection size and both denominators for each bone."""
        shape = self.model.shape(shape_name)
        morph = self.morphs.get(shape_name, morph_name)
        if morph is None or morph.is_empty:
            return
        count = shape.vertex_count
        touched = np.zeros(count, dtype=bool)
        touched[morph.indices[_offset_rows(morph.indices, count)]] = True
        moved = int(np.count_nonzero(touched))
        for bone in shape.bones.values():
            held = bone.mask(count) > 0.0
            hit = int(np.count_nonzero(held & touched))
            yield bone.name, hit, moved, int(np.count_nonzero(held))

    def morph_bones(self, shape_name: str, morph_name: str,
                    min_share: float | None = None) -> list[tuple[str, float]]:
        """Which bones own the vertices the morph moves.

        Answers the question "what exactly does this slider take for a paw": if the list holds
        the hand bone and none of the finger bones, the slider moves the palm apart from the
        fingers. Share None - the threshold from the settings.
        """
        min_share = self.bone_share_min if min_share is None else float(min_share)
        rows = []
        for name, hit, moved, _ in self._bone_coverage(shape_name, morph_name):
            share = hit / moved if moved else 0.0
            if share >= min_share:
                rows.append((name, share))
        rows.sort(key=lambda r: -r[1])
        return rows

    def bones_left_behind(self, shape_name: str, morph_name: str,
                          min_share: float | None = None) -> list[tuple[str, float]]:
        """Bones whose vertices the morph moves only in part.

        This is precisely the "glove": part of the bone's geometry drove off, part stayed
        behind. The share is how much of the bone's vertices did NOT move; None - the
        threshold from the settings.
        """
        min_share = self.left_behind_min if min_share is None else float(min_share)
        rows = []
        for name, hit, _, held in self._bone_coverage(shape_name, morph_name):
            if held < self.bone_min_vertices or not hit:
                continue
            left = 1.0 - hit / held
            if left >= min_share:
                rows.append((name, left))
        rows.sort(key=lambda r: -r[1])
        return rows
