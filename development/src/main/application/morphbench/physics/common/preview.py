from __future__ import annotations

import copy

from ...common.numbers import FLOAT_MAX


class _Preview:
    """Read current field values, write only to this detached preview."""

    def __init__(self, workspace, frames, weight, warnings):
        self.workspace = workspace
        self.frames = frames
        self.result = {"mode": "configured_limits", "weight": weight, "records": [], "lines": [],
                       "warnings": copy.deepcopy(warnings)}

    def vector(self, items, size):
        if not isinstance(items, list) or len(items) != size:
            return None
        out = []
        for item in items:
            if isinstance(item, str):
                item = self.workspace._value(item) if item in self.workspace._fields else None
            if type(item) not in (int, float) or not -FLOAT_MAX <= item <= FLOAT_MAX:
                return None
            out.append(float(item))
        return out

    def warning(self, code, message, record):
        self.result["warnings"].append({"code": code, "message": message, "record": record})
