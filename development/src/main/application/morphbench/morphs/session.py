"""Morph selection, analysis, sliders and bounding-sphere export."""
from __future__ import annotations

import math

import numpy as np

from .analysis import Analyzer
from ..common.bounds import Reach, Sphere
from ..common.i18n import t
from . import SliderState, _unordered_names


class MorphSession:
    def bodyslide(self, roots, osp, project, *, preset=None):
        """Read a named OSP set from the supplied roots in priority order."""
        from .bodyslide import Library
        opened = Library(roots, self.env).open(osp, project, self.cfg)
        if preset is not None:
            opened = opened.with_preset(preset["file"], preset["name"], sha256=preset.get("sha256"))
        return opened

    def field_editor(self):
        """Start an isolated edit on the built NIF/TRI, never an OSD project."""
        from .fields import FieldEditor
        self._require_morphs()
        return FieldEditor.built(self.model, self.morph_set)

    def morphs(self) -> list[str]:
        self._require_morphs()
        return self.morph_set.names()

    def has_morph(self, name: str) -> bool:
        """Check a single TRI name without sorting every shape's sliders."""
        return (isinstance(name, str) and self.morph_set is not None
                and name in _unordered_names(self.morph_set, [name]))

    def morph_deltas(self, shape: str, morph: str) -> dict | None:
        """The offsets of one morph on one shape: vertex numbers and the vectors they move
        by. None when the morph does not touch this shape."""
        self._require_morphs()
        m = self.morph_set.get(shape, morph)
        if m is None:
            return None
        return {"indices": m.indices, "offsets": m.offsets}

    def presets(self) -> dict:
        """The views from the settings: name -> [yaw, pitch]."""
        return {k: list(v) for k, v in self.cfg["views"].items()}

    # ---- analyses ---------------------------------------------------------------------
    def morph_stats(self, morph: str | None = None, shape: str | None = None) -> list[dict]:
        self._require_morphs()
        return [s.as_dict() for s in self.analyzer.morph_stats(morph, shape)]

    def empty_morphs(self) -> list[dict]:
        self._require_morphs()
        return [s.as_dict() for s in self.analyzer.empty_morphs()]

    def missing_morphs(self, expected: list[str]) -> list[str]:
        self._require_morphs()
        return self.analyzer.declared_but_absent(expected)

    def strain(self, amount: float = 1.0, threshold: float | None = None,
               morph: str | None = None) -> list[dict]:
        """A threshold of None means `strainThreshold` from the settings."""
        self._require_morphs()
        return [s.as_dict() for s in self.analyzer.strain_report(amount, threshold, morph)]

    def strain_set(self, values: dict | None = None, threshold: float | None = None) -> list[dict]:
        """Edge strain under a SET of sliders, rather than from a single morph.

        `values` is {morph: amount}; None means the sliders as they stand (`sliders()`). The
        rows are the ones `strain` gives, with a `sliders` field in place of `morph`; a
        threshold of None comes from the settings. An empty set is refused: there is nothing
        to measure, and keeping quiet about that would pass for an answer.
        """
        self._require_morphs()
        values = Analyzer._values(self.sliders() if values is None else dict(values))
        if not values:
            raise ValueError(t("core.emptySet"))
        have = _unordered_names(self.morph_set, values)
        for name in values:
            if name not in have:
                raise KeyError(t("core.noSlider", name=name))
        return [s.as_dict() for s in self.analyzer.strain_set(values, threshold)]

    def strain_pairs(self, amount: float = 1.0, threshold: float | None = None,
                     top: int | None = 10, by: str = "max", *, morphs=None) -> list[dict]:
        """Every pair of sliders tried: the worst `top` of them, with `gain` - how much harder
        the pair tears than the worse of the two on its own. `by` is "max" (by the largest
        strain) or "gain" (by the addition: what the combination itself brings). `top` of None
        or 0 means all of them."""
        self._require_morphs()
        rows = self.analyzer.strain_pairs(amount, threshold, top, by, morphs=morphs)
        for row in rows:
            for key in ("maxStrain", "maxA", "maxB", "gain"):
                row[key] = round(row[key], 3)
        return rows

    def budget(self, threshold: float | None = None, *, morphs=None) -> list[dict]:
        """The budget of amplitudes: at which amount each slider crosses the strain threshold.
        The search runs within `sliderRange` to a precision of `budgetResolution` from the
        settings; a `limit` of None means it does not tear within that range."""
        self._require_morphs()
        lo, hi = (float(x) for x in self.cfg["sliderRange"])
        rows = self.analyzer.budget(threshold, lo, hi, float(self.cfg["budgetResolution"]), morphs=morphs)
        for row in rows:
            row["maxAt"] = round(row["maxAt"], 3)
            if row["limit"] is not None:
                row["limit"] = round(row["limit"], 3)
        return rows

    def layers(self, morph: str, base: str | None = None,
               only_adjacent: bool = False) -> list[dict]:
        """Whether the outer layers follow the base shape (None is `baseShape` from the
        settings). `only_adjacent` keeps only those lying over skin that is being moved and
        therefore obliged to follow."""
        self._require_morphs()
        base = self.base_shape() if base is None else base
        return [s.as_dict() for s in self.analyzer.layers(morph, base, only_adjacent)]

    def morph_bones(self, shape: str, morph: str, min_share: float | None = None) -> list[dict]:
        self._require_morphs()
        return [{"bone": n, "share": round(v, 3)}
                for n, v in self.analyzer.morph_bones(shape, morph, min_share)]

    def bones_left_behind(self, shape: str, morph: str,
                          min_share: float | None = None) -> list[dict]:
        self._require_morphs()
        return [{"bone": n, "leftBehind": round(v, 3)}
                for n, v in self.analyzer.bones_left_behind(shape, morph, min_share)]

    # ---- sliders ----------------------------------------------------------------------
    def set_slider(self, name: str, value: float) -> dict:
        return self.set_sliders({name: value})

    def set_sliders(self, values: dict, *, replace=False) -> dict:
        staged = SliderState.stage(self, values, replace)
        self._sliders = staged
        return self.sliders()

    def _restore_preset(self, values, nif, tri) -> dict:
        self._sliders = SliderState.restore(self, values, nif, tri)
        return self.sliders()

    def sliders(self) -> dict:
        return dict(self._sliders)

    def reset_sliders(self) -> dict:
        self._sliders.clear()
        return {}

    # ---- bounding spheres -------------------------------------------------------------
    def reach(self, shape_name: str) -> Reach:
        """What a shape can turn into: the rest pose and every morph within the slider
        range."""
        self._require()
        shape = self.model.shape(shape_name)
        deltas = {}
        if self.morph_set is not None:
            for name in self.morph_set.names():
                m = self.morph_set.get(shape_name, name)
                if m is not None and not m.is_empty:
                    deltas[name] = np.zeros_like(shape.verts)
                    m.accumulate(deltas[name], 1.0)
        lo, hi = (float(x) for x in self.cfg["sliderRange"])
        return Reach(shape.verts, deltas, lo, hi)

    def _bounds(self, shape: str | None = None, margin: float | None = None):
        """Pair the display rows with the unrounded fits and file-space reach for writing."""
        self._require()
        margin = float(self.cfg["boundsMargin"] if margin is None else margin)
        tol = float(self.cfg["boundsTolerance"])
        cap = int(self.cfg["boundsCornerCap"])
        names = [shape] if shape else self.model.shape_names()
        rows, fits = [], {}
        for name in names:
            sh = self.model.shape(name)
            reach = self.reach(name)
            start = None if sh.bound is None else sh.bound.centre
            fits[name] = reach.fit_with_reach(margin, start, cap)
            needed, original = fits[name]
            row = {"shape": name, "block": sh.block, "vertices": sh.vertex_count,
                   "morphs": len(reach.deltas), "needed": needed.as_dict()}
            if sh.bound is None:
                row.update({"file": None, "reach": None, "excess": None, "state": None,
                            "single": None, "singleReach": None, "overCap": 0, "ok": None})
            else:
                far, state, over = original
                single, single_far = reach.farthest(sh.bound, single=True)
                radius = sh.bound.radius
                excess = far / radius - 1.0 if radius > 0.0 else None
                ok = excess <= tol if excess is not None else far <= radius
                row.update({"file": sh.bound.as_dict(), "reach": round(far, 3),
                            "excess": None if excess is None else round(excess, 4), "state": state,
                            "single": single if reach.deltas else None,
                            "singleReach": round(single_far, 3) if reach.deltas else None,
                            "overCap": over, "ok": ok})
            rows.append(row)
        return rows, fits

    def bounds(self, shape: str | None = None, margin: float | None = None) -> list[dict]:
        """The bounding spheres: the one written in the file, how far the geometry reaches,
        and the one it needs.

        `reach` is how far from the centre of the FILE's sphere the shape goes under the worst
        set of sliders (an exact walk of the corners of the cube of values,
        `Reach.reach_exact`); `excess` is how much further that is than the radius, as a
        fraction (or None for a nonpositive radius); `state` is the set to blame;
        `single` is the one slider that carries it
        furthest on its own. `needed` is the smallest sphere covering everything, with
        `boundsMargin` to spare. `ok` says the walk stayed within `boundsTolerance`. `overCap`
        counts the vertices moved by more than `boundsCornerCap` sliders: their reach is
        estimated rather than walked.
        """
        return self._bounds(shape, margin)[0]

    def bounds_write(self, path, shape: str | None = None, margin: float | None = None,
                     shrink: bool = False) -> dict:
        """Write the needed spheres into a NEW mesh file - by editing the numbers in place.

        The mesh we read belongs to someone else's mod and must not be touched; edits travel
        as a mod of their own, and writing over the source is refused. A sphere is only ever
        widened: a shape whose sphere in the file already covers everything (`ok`) is left
        alone, and a wider sphere is not shrunk - a wide sphere in the file is sometimes
        deliberate (fur under swinging physics), and the core knows nothing of such reasons;
        `shrink=True` writes the needed sphere as it is. With no morphs open there is nothing
        to write: the needed sphere without them is the rest sphere. Before writing, every
        sphere is checked against what PyNifly read: if the bytes do not match, the layout is
        not the one assumed here, and nothing is written at all.
        """
        self._require()
        if self.morph_set is None:
            raise ValueError(t("core.boundsNeedMorphs"))
        from ..common.environment import same_file
        from ..common.nifpatch import NifPatch
        if same_file(path, self.model.path):
            raise ValueError(t("core.noOverwriteMesh"))
        patch = NifPatch(self.model.path)
        rows, fits = self._bounds(shape, margin)
        written, kept = [], []
        for row in rows:
            sh = self.model.shape(row["shape"])
            if sh.block < 0 or sh.bound is None:
                continue
            centre, radius = patch.read_bounds(sh.block)
            if abs(radius - sh.bound.radius) > 1e-4 or any(
                    abs(a - b) > 1e-4 for a, b in zip(centre, sh.bound.centre)):
                raise RuntimeError(t("core.boundsMismatch", block=sh.block, shape=sh.name,
                                     centre=centre, radius=radius))
            need, original = fits[row["shape"]]
            if not shrink and row["ok"]:
                kept.append(row["shape"])
                continue
            if not shrink and need.radius <= sh.bound.radius:
                # A smaller sphere around a different centre does not mean the file's
                # sphere covers the mesh. Preserve its centre and widen it to its reach.
                far, _, _ = original
                factor = float(self.cfg["boundsMargin"] if margin is None else margin)
                need = Sphere(sh.bound.centre, max(sh.bound.radius, far * max(1.0, factor)))
            if (not np.isfinite(need.centre).all() or not math.isfinite(need.radius)
                    or need.radius > float(np.finfo(np.float32).max)):
                raise ValueError(t("core.boundsFloat", shape=sh.name))
            radius = np.float32(need.radius)
            if float(radius) < need.radius:
                radius = np.nextafter(radius, np.float32(np.inf))
            patch.write_bounds(sh.block, need.centre, radius)
            written.append(row["shape"])
        out = patch.save(path)
        return {"saved": str(out), "shapes": written, "kept": kept, "rows": rows}
