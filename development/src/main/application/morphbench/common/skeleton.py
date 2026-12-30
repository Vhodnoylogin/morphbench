"""In-place local transforms in a private SSE skeleton image.

Match the file to PyNifly's node graph and decoded local transforms before
writing. No skin rebind, HKX retargeting, block rebuilding or pose baking.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import numpy as np

from .environment import write_new_file
from .i18n import t
from .numbers import finite_number, float32


def _matrix(row):
    result = np.eye(4)
    result[:3, 3] = row[:3]
    result[:3, :3] = row[3:12].reshape(3, 3).astype(np.float64) * float(row[12])
    return result


def _rotation(basis):
    # The source rotation is stored as nine float32s. Leave reflected or
    # sheared axes completely alone even if other parts of the node change.
    return bool(np.linalg.det(basis) > 0 and np.max(abs(basis.T @ basis - np.eye(3))) < 1e-5)


def _xyz(values):
    if not isinstance(values, (tuple, list)) or len(values) != 3:
        raise ValueError(t("nodes.edit"))
    return [finite_number(v) for v in values]


def _update(row, edit):
    if not edit.keys() - {"block"} or edit.keys() - {"block", "translation", "turn", "scale"}:
        raise ValueError(t("nodes.edit"))
    if "translation" in edit:
        row[:3] = [float32(v) for v in _xyz(edit["translation"])]
    if "turn" in edit:
        basis = row[3:12].reshape(3, 3).astype(np.float64)
        if not _rotation(basis):
            raise ValueError(t("nodes.rotation"))
        # Post-multiply by Rz Ry Rx. A positive turn follows the local axis.
        for i, degrees in reversed(list(enumerate(_xyz(edit["turn"])))):
            if degrees % 360:
                angle = np.deg2rad(degrees % 360)
                c, s = np.cos(angle), np.sin(angle)
                a, b = (i + 1) % 3, (i + 2) % 3
                basis[:, [a, b]] = basis[:, [a, b]] @ [[c, -s], [s, c]]
        row[3:12] = basis.ravel()
    if "scale" in edit:
        row[12] = float32(finite_number(edit["scale"]))
    if row[12] < np.finfo(np.float32).tiny or not np.isfinite(row).all():
        raise ValueError(t("nodes.edit"))


class SkeletonPose:
    """A re-readable preview and the exact NIF bytes it describes."""

    def __init__(self, rig, edits=()):
        layout = rig._source_layout(rig.path)
        if layout is None or sha256(layout.raw).hexdigest() != rig.source_sha256:
            raise ValueError(t("workspace.stale"))
        graph = rig.node_graph
        if (not graph or not graph.nodes or layout.bs_version != 100 or not layout.skyrim_header()
                or graph.reachable_blocks() != sorted(graph.nodes)
                or any(len(graph.parents.get(i, ())) != int(i != graph.root) for i in graph.nodes)):
            raise ValueError(t("nodes.layout"))
        if not isinstance(edits, (list, tuple)):
            raise ValueError(t("nodes.edit"))
        updates = {}
        for edit in edits:
            block = edit.get("block") if isinstance(edit, dict) else None
            if type(block) is not int or block not in graph.nodes or block in updates:
                raise ValueError(t("nodes.edit"))
            updates[block] = edit

        self._nodes = []
        self._source = rig.path
        self._digest = rig.source_sha256
        children = {}
        for child, parents in graph.parents.items():
            for parent in parents:
                children.setdefault(parent, []).append(child)
        pending = [(graph.root, None, np.eye(4), np.eye(4))]
        while pending:
            block, parent, before, after = pending.pop()
            key = graph.nodes[block]["name"]
            if (not layout.has_block(block) or layout.types[block] not in ("NiNode", "BSFadeNode", "NiBillboardNode")
                    or key not in rig.node_locals):
                raise ValueError(t("nodes.layout"))
            local = np.frombuffer(layout.raw, "<f4", 13, layout.transform_offset(block))
            matrix = _matrix(local)
            if not np.isfinite(local).all() or not np.array_equal(matrix, rig.node_locals[key]):
                raise ValueError(t("nodes.layout"))
            before = before @ matrix
            if block in updates:
                _update(local, updates[block])
            current = _matrix(local)
            after = after @ current
            if not np.all(np.abs(after) <= np.finfo(np.float32).max):
                raise ValueError(t("nodes.edit"))
            self._nodes.append({"block": block, "name": key, "parent": parent,
                                "translation": local[:3].tolist(), "scale": float(local[12]),
                                "rotation": local[3:12].reshape(3, 3).tolist(),
                                "canTurn": _rotation(local[3:12].reshape(3, 3).astype(np.float64)),
                                "changed": not np.array_equal(current, matrix),
                                "original": before[:3, 3].tolist(), "position": after[:3, 3].tolist()})
            pending.extend((i, block, before, after) for i in children.get(block, ()))
        self._nodes.sort(key=lambda row: row["block"])
        self._image = bytes(layout.raw)
        self._output = sha256(self._image).hexdigest()

    def report(self, find=""):
        needle = find.casefold()
        return {"space": "nif", "sourceSha256": self._digest, "resultSha256": self._output,
                "nodes": deepcopy([row for row in self._nodes if needle in row["name"].casefold()])}

    def export(self):
        if self._output == self._digest:
            raise ValueError(t("nodes.noChanges"))
        if sha256(Path(self._source).read_bytes()).hexdigest() != self._digest:
            raise ValueError(t("workspace.stale"))
        return self._image

    def save(self, path):
        if Path(path).suffix.casefold() != ".nif":
            raise ValueError(t("nodes.output"))
        return write_new_file(path, self.export())
