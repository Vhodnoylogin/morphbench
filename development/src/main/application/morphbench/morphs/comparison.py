"""Shared signed field comparisons for CLI, Python and the two browser views."""
from __future__ import annotations

from copy import copy

import numpy as np

from ..common.i18n import t
from .osd import build_offsets, trip_offsets
from .field_geometry import FieldMesh
from .mask import number
from .fields import dense, name


class FieldComparison:
    """Keep deformation, display topology and source indexing separate."""

    def __init__(self, editor, *, project=None, models=None):
        self.original = editor
        self.project = project
        self.models = models or ({0: editor.model, 100: editor.model} if project else {None: editor.model})
        self._meshes = {}
        self._visible = {}

    def mesh(self, part, weight):
        if (weight is not None and type(weight) is not int) or weight not in self.models:
            raise ValueError(t("fields.noWeight"))
        slot = part, weight
        if slot not in self._meshes:
            mesh = self.original.meshes[part]
            if self.project:
                rows = self.project.visible_rows(part, weight)
                if len(rows) != len(mesh.points):
                    keep = np.zeros(len(mesh.points), dtype=bool)
                    keep[rows] = True
                    mesh = FieldMesh(mesh.points, mesh.faces[keep[mesh.faces].all(axis=1)])
                    self._visible[slot] = rows
            elif self.models[weight] is not self.original.model:
                mesh = FieldMesh(self.models[weight].shapes[part].verts, mesh.faces)
            self._meshes[slot] = mesh
        return self._meshes[slot]

    def _offsets(self, field, shape, weight, precision):
        """Model precision loss separately per slider, before combining a pair."""
        if precision == "source":
            return field
        if not self.project or precision not in ("bodyslide", "trip"):
            raise ValueError(t("fields.precision"))
        values = build_offsets(field)
        if precision == "bodyslide":
            return values
        kept = self._visible.get((shape, weight))
        if kept is None:
            return trip_offsets(values)
        output = np.zeros_like(values)
        output[kept] = trip_offsets(values[kept])
        return output

    def preview(self, shape, morph, *, weight=None, amount=1., reference=None, combine=None, precision="source",
                protection="boundary", section=None, editor=None, related=False, contours=None):
        """Evaluate a selected shape or one of its clothing layers with the same settings."""
        editor = editor or self.original
        if editor is not self.original and editor.identity != self.original.identity:
            raise ValueError(t("fields.wrongSource"))
        name(shape)
        if shape not in editor.meshes or (self.project and shape not in self.project.targets):
            raise ValueError(t("fields.unknownShape"))
        selected = [name(morph)]
        if combine is not None:
            selected.append(name(combine))
        ref = name(reference) if reference is not None else morph
        if (len(set(selected)) != len(selected) or
                (self.project and any(k in self.project.reserved for k in (*selected, ref))) or
                (not related and any(k not in editor.names(shape) for k in selected)) or
                (not related and reference is not None and ref not in editor.base[shape])):
            raise ValueError(t("fields.reserved"))
        mesh = self.mesh(shape, weight)
        source = editor.base[shape].get(ref)
        before_field = dense(source, len(mesh.points)) if source is not None else np.zeros_like(mesh.points)
        before_field = self._offsets(before_field, shape, weight, precision)
        after_field = np.zeros_like(mesh.points)
        for key in selected:
            if editor._lookup(shape, key) is not None:
                field = editor.delta(shape, key)
                after_field += self._offsets(field, shape, weight, precision)
        left = right = mesh.points
        if self.project:
            working = copy(self.project)
            working.editor = editor
            left = working.default_points(shape, weight, source=True, exclude=(ref,))
            right = working.default_points(shape, weight, exclude=(*selected, ref))
        gain = number(amount)
        before, after = left + gain * before_field, right + gain * after_field
        result = {"before": before, "after": after, "original": before_field, "effective": after_field}
        if not related:
            visible = self._visible.get((shape, weight))
            result["metrics"] = mesh.diagnostics(before, after, protection, section,
                                                 contours=contours, visible=visible)
        return result
