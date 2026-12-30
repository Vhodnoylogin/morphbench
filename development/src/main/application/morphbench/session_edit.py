from __future__ import annotations

import copy

from .common.i18n import t
from .physics.workspace import PhysicsWorkspace


class SessionEdit:
    """A detached editing candidate with one publication point.

    Loaded model/morph data, config, environment and read caches are shared. View,
    placement/navigation and slider state are isolated; geometry/source-document
    owners are copied only for actions that edit them. The caller serializes live
    access (HTTP already holds its session lock). Registry/filesystem writes are
    deliberately outside this in-memory transaction. commit transfers ownership:
    the candidate becomes unusable. Callers use facade operations while staged,
    never retain references to its mutable owner fields beyond publication.
    """

    def __init__(self, origin, *, editors=False):
        self._origin = origin
        self.candidate = copy.copy(origin)
        names = ("view", "_placements", "_sliders", "_workspace_tabs")
        if editors:
            names += ("rig", "_fsmp_workspace", "_cbpc_workspace", "_ppb_workspace", "_ppb_binding")
        memo = {id(origin.cfg): origin.cfg}  # Keep the same Config across staged owners.
        for name in names:
            if (value := getattr(origin, name, None)) is not None:
                staged = value._stage() if isinstance(value, PhysicsWorkspace) else copy.deepcopy(value, memo)
                self.candidate.__dict__[name] = staged

    def commit(self):
        if self.candidate is None:
            raise ValueError(t("workspace.invalid", field="edit"))
        # Replacing the mapping also preserves removal of optional owners; a plain
        # update would retain stale fields deleted from the candidate.
        state = self.candidate.__dict__
        self.candidate.__dict__ = {}
        self.candidate = None
        self._origin.__dict__ = state
