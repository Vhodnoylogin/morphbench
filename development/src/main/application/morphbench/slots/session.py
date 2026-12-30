"""Placement operations on the current workspace, with anchor lookup only when needed."""
from __future__ import annotations

from functools import wraps

import numpy as np

from .placements import Placements


def _placement(method):
    """Preserve the typed placement signature across workspace replacement and undo."""
    @wraps(method)
    def invoke(self, *args, **kwargs):
        return method(self._placements, *args, **kwargs)
    return invoke


class SlotSession:
    slots_mode = _placement(Placements.set_mode)
    slots_add = _placement(Placements.add)
    slots_select = _placement(Placements.select)
    slots_clear = _placement(Placements.clear)
    slots_remove = _placement(Placements.remove)
    slots_project = _placement(Placements.project)
    slots_metadata = _placement(Placements.set_metadata)
    slots_session = _placement(Placements.session)
    slots_restore = _placement(Placements.restore)
    slots_recipe = _placement(Placements.recipe)
    slots_replay = _placement(Placements.replay)
    slots_effective = _placement(Placements.effective)
    slots_variant_add = _placement(Placements.variant_add)
    slots_variant_select = _placement(Placements.variant_select)
    slots_variant_set = _placement(Placements.variant_set)
    slots_variant_clear = _placement(Placements.variant_clear)
    slots_variant_remove = _placement(Placements.variant_remove)
    slots_variants = _placement(Placements.variants)
    slots_layer = _placement(Placements.set_layer)
    slots_variant_preset = _placement(Placements.variant_preset)

    def slots_replace(self, metadata: dict, placements: list) -> dict:
        return self._placements.replace(metadata, placements)

    def slots_validate(self, metadata: dict, placements: list, limits: dict | None = None) -> dict:
        """Pure validation; a presenter can supply fixed numeric format constraints."""
        return Placements(self.cfg, limits).replace(metadata, placements)

    def slots_set(self, name: str, changes: dict) -> dict:
        return self._placements.set(name, changes)

    def slots_customize(self, name: str, changes: dict) -> dict:
        return self._placements.set(name, changes, customize=True)

    def slots_anchors(self) -> dict:
        """True skeleton NODE frames only; no ragdoll frames or identity fallback."""
        return {} if self.rig is None else {name: matrix.tolist() for name, matrix in self.rig.matrices.items()
                                            if np.isfinite(matrix).all()}

    def slots_preview(self) -> list:
        return self._placements.preview(self.slots_anchors())

    def slots_meshes(self) -> list:
        return self._placements.meshes(self.slots_anchors())

    def slots_state(self) -> dict:
        anchors = self.slots_anchors()
        return {"mode": self._placements.mode, "selected": self._placements.selected,
                "selectedVariant": self._placements.selected_variant, "editLayer": self._placements.edit_layer,
                "variants": self.slots_variants(),
                "project": self.slots_project(), "effective": self.slots_effective(),
                "preview": self._placements.preview(anchors), "anchors": anchors,
                "session": self.slots_session()}
