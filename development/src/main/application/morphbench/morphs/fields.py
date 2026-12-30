"""Non-destructive, replayable editing of XYZ fields on one indexed model."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np

from ..common.documents import DuplicateKey, unique_keys
from ..common.environment import verify_source
from ..common.i18n import t
from . import Morph
from .field_geometry import FieldMesh, fingerprint
from .mask import keys, number


def name(value):
    if (not isinstance(value, str) or not value.strip() or value != value.strip()
            or any(ord(c) < 32 for c in value) or len(value.encode("utf-8")) > 255):
        raise ValueError(t("fields.name"))
    return value


def sparse(delta, indices=None):
    """Canonical order, one finite float32 vector per affected vertex."""
    raw = np.asarray(delta)
    with np.errstate(over="ignore", under="ignore"):
        data = np.asarray(raw, np.float32)
    if (data.ndim != 2 or data.shape[1] != 3 or not np.isfinite(data).all()
            or (raw is not data and np.any((raw != 0) & (data == 0)))):
        raise ValueError(t("fields.float32"))
    rows = np.flatnonzero(data.any(axis=1))
    if indices is None:
        return rows, data[rows]
    return (indices, data) if len(rows) == len(data) else (indices[rows], data[rows])


def decode(count, indices, deltas, *, base=None):
    if (not isinstance(indices, list) or not isinstance(deltas, list) or len(deltas) != 3 * len(indices)
            or len(indices) > count or any(type(i) is not int or not 0 <= i < count for i in indices)
            or any(i >= j for i, j in zip(indices, indices[1:]))
            or any(type(v) not in (int, float) for v in deltas)):
        raise ValueError(t("fields.triples"))
    data = np.zeros((count, 3)) if base is None else dense(base, count)
    try:
        data[indices] = np.asarray(deltas, dtype=float).reshape(-1, 3)
    except OverflowError:
        raise ValueError(t("fields.float32")) from None
    return data


def dense(morph, count):
    indices, data_rows = morph.checked_rows(count)
    data = np.zeros((count, 3), dtype=float)
    data[indices] = data_rows
    return data


def read_recipe(text):
    try:
        return json.loads(text, object_pairs_hook=unique_keys)
    except DuplicateKey:
        raise ValueError(t("fields.recipeKey")) from None


def source_id(model, morphs):
    if not (model.source_sha256 and morphs.source_sha256):
        raise ValueError(t("fields.needFiles"))
    return {"nifSha256": model.source_sha256, "triSha256": morphs.source_sha256}


def identity(basis, sources, shapes):
    return {"format": "morphbench.fields", "version": 1, "basis": basis,
            "sources": copy.deepcopy(sources), "shapes": shapes}


def preview_source(model, morphs):
    """Do not turn a clipped TRI stream into an apparently complete editable field."""
    if not model.source_sha256 or not morphs.source_sha256 or model.duplicate_shape_names:
        return None
    shapes, fields = {}, {}
    for s, sh in model.shapes.items():
        if not sh.vertex_count:
            continue
        shapes[s] = {**fingerprint(sh.verts, sh.tris), "block": sh.block}
        values = morphs.by_shape.get(s, {})
        try:
            for record in values.values():
                record.checked_rows(sh.vertex_count)
        except ValueError:
            return None
        fields[s] = list(values)
    return {"identity": identity("built", source_id(model, morphs), shapes), "fields": fields}


class FieldEditor:
    """Edits never mutate the source model, active slider values or the supplied fields."""

    def __init__(self, model, fields, sources, *, basis="built", paths=None):
        if model.duplicate_shape_names:
            raise ValueError(t("fields.duplicateShape"))
        self.model = model
        self.meshes = {s: FieldMesh(sh.verts, sh.tris) for s, sh in model.shapes.items() if len(sh.verts)}
        if not self.meshes:
            raise ValueError(t("fields.noShape"))
        self.base = {s: dict(fields.get(s, {})) for s in self.meshes}
        self.identity = identity(basis, sources, {
            s: {**m.identity, "block": model.shapes[s].block} for s, m in self.meshes.items()})
        self._paths = dict(paths or {})
        self._tri_path = None
        self._edits = {}
        self._history = []
        self._redo = []

    @classmethod
    def built(cls, model, morphs):
        editor = cls(model, morphs.by_shape, source_id(model, morphs),
                     paths={model.path: model.source_sha256, morphs.path: morphs.source_sha256})
        editor._tri_path = morphs.path
        return editor

    def tri_patch(self):
        """Encode existing fields on their original integer grid. Return bytes and a report."""
        from .tri_patch import patch
        return patch(self)

    def export_tri(self, path):
        """Save a new TRI, refusing existing files. Return the encoding report."""
        from ..common.environment import write_new_file
        if Path(path).suffix.lower() != ".tri":
            raise ValueError(t("fields.triPath"))
        data, report = self.tri_patch()
        write_new_file(path, data)
        return report

    def check_files(self):
        for path, digest in self._paths.items():
            verify_source(path, digest, message="fields.changed")

    def names(self, shape):
        return sorted(self.base[shape].keys() | {n for s, n in self._edits if s == shape}, key=str.casefold)

    @property
    def changed(self):
        return tuple(self._edits)

    def _lookup(self, shape, morph, source=False):
        if shape not in self.meshes:
            raise ValueError(t("fields.shape", shape=shape))
        if not source and (shape, morph) in self._edits:
            return self._edits[shape, morph]
        return self.base[shape].get(morph)

    def _record(self, shape, morph, source):
        record = self._lookup(name(shape), name(morph), source)
        if record is None:
            raise ValueError(t("fields.field", shape=shape, morph=morph))
        return record

    def delta(self, shape, morph, *, source=False):
        return dense(self._record(shape, morph, source), len(self.meshes[shape].points))

    def get(self, shape, morph, *, source=False):
        record = self._record(shape, morph, source)
        meta = self.identity["shapes"][shape]
        indices, xyz = record.checked_rows(meta["vertices"])
        indices, xyz = sparse(xyz, indices)
        return {"shape": shape, "morph": morph, "shapeBlock": meta["block"], "vertexCount": meta["vertices"],
                "basis": self.identity["basis"], "space": "shape", "precision": "float32",
                "topology": meta["topology"], "indices": indices.tolist(), "deltas": xyz.ravel().tolist()}

    def _plan(self, op):
        head = ("op", "shape", "morph")
        if not isinstance(op, dict) or not all(k in op for k in head):
            raise ValueError(t("fields.operation"))
        kind, shape, morph = op["op"], name(op["shape"]), name(op["morph"])
        record = self._lookup(shape, morph)
        mesh = self.meshes[shape]
        if kind != "replace" and record is None:
            raise ValueError(t("fields.field", shape=shape, morph=morph))
        if kind in ("replace", "patch"):
            partial = kind == "patch"
            keys(op, (*head, "indices", "deltas"), () if partial else ("create",))
            if op.get("create", False) is not (record is None):
                raise ValueError(t("fields.create"))
            if partial and not op["indices"]:
                raise ValueError(t("fields.empty"))
            return {morph: decode(len(mesh.points), op["indices"], op["deltas"], base=record if partial else None)}
        # Spatial operations always read a named source. A new target leaves it intact.
        if kind not in ("split", "gain", "radial"):
            raise ValueError(t("fields.unknownOp", kind=kind))
        data = dense(record, len(mesh.points))
        weight, vectors = mesh.selection(op.get("mask", {}))
        if kind == "split":
            keys(op, (*head, "inside", "outside"), ("mask",))
            first, other = name(op["inside"]), name(op["outside"])
            if first.casefold() == other.casefold():
                raise ValueError(t("fields.destinations"))
            part = data * weight[:, None]
            return {first: part, other: data - part}
        target = name(op["target"]) if "target" in op else morph
        optional = ("target", "mask")
        amount = number(op.get("amount"))
        if kind == "gain":
            keys(op, (*head, "amount"), optional)
            result = data * (1 + weight[:, None] * amount)
        else:
            keys(op, (*head, "amount"), (*optional, "add"))
            if vectors is None or type(op.get("add", False)) is not bool:
                raise ValueError(t("fields.radialAxis"))
            result = (weight * amount)[:, None] * vectors
            if op.get("add", False):
                result += data
            elif target == morph:
                raise ValueError(t("fields.radialName"))
        return {target: result}

    def _step(self, op):
        changes = self._plan(op)
        shape = op["shape"]
        create = op["op"] == "split" or "target" in op or op.get("create")
        present = {n.casefold() for n in self.names(shape)} if create else ()
        for target, delta in changes.items():
            if target.casefold() in present:
                raise ValueError(t("fields.exists", target=target, shape=shape))
            indices, values = sparse(delta)
            self._edits[shape, target] = Morph(target, shape, indices, values)

    def apply(self, operations):
        """All shapes succeed or none change. An entire batch undoes in one step."""
        batch = copy.deepcopy(operations if isinstance(operations, list) else [operations])
        if not batch:
            raise ValueError(t("fields.empty"))
        prior = self._edits
        self._edits = prior.copy()
        try:
            with np.errstate(invalid="raise", over="raise"):
                for op in batch:
                    self._step(op)
        except Exception:
            self._edits = prior
            raise
        self._history.append((prior, batch))
        self._redo.clear()
        return self

    def _restore(self, source, destination):
        if not source:
            return False
        state, batch = source.pop()
        destination.append((self._edits, batch))
        self._edits = state
        return True

    def undo(self):
        return self._restore(self._history, self._redo)

    def redo(self):
        return self._restore(self._redo, self._history)

    def recipe(self):
        return copy.deepcopy({**self.identity, "operations": [op for _, batch in self._history for op in batch]})

    def _validate(self, recipe):
        keys(recipe, (*self.identity, "operations"))
        identity = {k: recipe[k] for k in self.identity}
        if (json.dumps(identity, sort_keys=True) != json.dumps(self.identity, sort_keys=True)
                or not isinstance(recipe["operations"], list)
                or any(not isinstance(step, dict) for step in recipe["operations"])):
            raise ValueError(t("fields.recipeMismatch"))
        self.check_files()

    def fork(self, recipe):
        """Replay for a transient preview, sharing only previously validated operations."""
        self._validate(recipe)
        operations = recipe["operations"]
        # Each HTTP recipe has a flat history. Do not confuse True with 1 or a
        # floating-point vertex index with a previously checked integer.
        same = 0
        for (_, batch), step in zip(self._history, operations):
            if len(batch) != 1 or json.dumps(batch[0]) != json.dumps(step):
                break
            same += 1
        out = copy.copy(self)
        out._history = self._history[:same]
        out._redo = []
        out._edits = self._edits if same == len(self._history) else self._history[same][0]
        for step in operations[same:]:
            out.apply(step)
        return out

    def replay(self, recipe):
        self._validate(recipe)
        prior = self._edits, self._history, self._redo
        self._edits, self._history, self._redo = {}, [], []
        try:
            for op in recipe["operations"]:
                self.apply(op)
        except Exception:
            self._edits, self._history, self._redo = prior
            raise
        return self

    def preview(self, shape, morph, **options):
        """Compare the original and working fields in the unposed input mesh."""
        from .comparison import FieldComparison
        return FieldComparison(self).preview(shape, morph, **options)
