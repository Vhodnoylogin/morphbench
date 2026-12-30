"""Non-destructive, replayable editing of XYZ fields on one indexed model."""
from __future__ import annotations

import copy
import json
from hashlib import file_digest

import numpy as np

from ..common.i18n import t
from . import Morph
from .field_geometry import FieldMesh, axis, fingerprint, keys, number


def name(value):
    if (not isinstance(value, str) or not value.strip() or value != value.strip()
            or any(ord(c) < 32 for c in value) or len(value.encode("utf-8")) > 255):
        raise ValueError(t("fields.name"))
    return value


def sparse(delta):
    """Canonical order, one finite float32 vector per affected vertex."""
    with np.errstate(over="ignore"):
        data = np.asarray(delta, np.float32)
    if data.ndim != 2 or data.shape[1] != 3 or not np.isfinite(data).all():
        raise ValueError(t("fields.float32"))
    indices = np.flatnonzero(data.any(axis=1))
    return indices, data[indices]


def decode(count, indices, deltas):
    if (not isinstance(indices, list) or not isinstance(deltas, list) or len(deltas) != 3 * len(indices)
            or len(indices) > count or any(type(i) is not int or not 0 <= i < count for i in indices)
            or any(i >= j for i, j in zip(indices, indices[1:]))
            or any(type(v) not in (int, float) for v in deltas)):
        raise ValueError(t("fields.triples"))
    data = np.zeros((count, 3), dtype=np.float64)
    data[indices] = np.asarray(deltas, dtype=float).reshape(-1, 3)
    return data


def dense(morph, count):
    indices = morph.indices
    if (indices.ndim != 1 or indices.dtype.kind not in "iu" or morph.offsets.shape != (len(indices), 3)
            or (len(indices) and (indices.min() < 0 or indices.max() >= count))
            or len(np.unique(indices)) != len(indices) or not np.isfinite(morph.offsets).all()):
        raise ValueError(t("fields.offsets", shape=morph.shape_name, morph=morph.name))
    data = np.zeros((count, 3), dtype=float)
    data[indices] = morph.offsets
    return data


def read_recipe(text):
    def unique(entries):
        result = dict(entries)
        if len(result) != len(entries):
            raise ValueError(t("fields.recipeKey"))
        return result
    return json.loads(text, object_pairs_hook=unique)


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
        fields[s] = []
        for key, record in morphs.by_shape.get(s, {}).items():
            ids = record.indices
            if (ids.size and (ids.max() >= sh.vertex_count or ids.min() < 0
                              or len(np.unique(ids)) != len(ids) or not np.isfinite(record.offsets).all())):
                return None
            fields[s].append(key)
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
        data, report = self.tri_patch()
        write_new_file(path, data)
        return report

    def check_files(self):
        for path, digest in self._paths.items():
            with open(path, "rb") as f:
                if file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError(t("fields.changed", file=path.name))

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

    def delta(self, shape, morph, *, source=False):
        record = self._lookup(name(shape), name(morph), source)
        if record is None:
            raise ValueError(t("fields.field", shape=shape, morph=morph))
        return dense(record, len(self.meshes[shape].points))

    def get(self, shape, morph, *, source=False):
        indices, xyz = sparse(self.delta(shape, morph, source=source))
        meta = self.identity["shapes"][shape]
        return {"shape": shape, "morph": morph, "shapeBlock": meta["block"], "vertexCount": meta["vertices"],
                "basis": self.identity["basis"], "space": "shape", "precision": "float32",
                "topology": meta["topology"], "indices": indices.tolist(), "deltas": xyz.ravel().tolist()}

    def _plan(self, op):
        head = ("op", "shape", "morph")
        if not isinstance(op, dict) or not all(k in op for k in head):
            raise ValueError(t("fields.operation"))
        kind, shape, morph = op["op"], name(op["shape"]), name(op["morph"])
        exists = self._lookup(shape, morph) is not None
        mesh = self.meshes[shape]
        if kind == "replace":
            keys(op, (*head, "indices", "deltas"), ("create",))
            if op.get("create", False) is not (not exists):
                raise ValueError(t("fields.create"))
            return {morph: decode(len(mesh.points), op["indices"], op["deltas"])}
        # Spatial operations always read a named source. A new target leaves it intact.
        data = self.delta(shape, morph)
        spec = op.get("mask", {})
        weight = mesh.mask(spec)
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
        elif kind == "smooth":
            keys(op, (*head, "amount", "steps"), optional)
            if not 0 <= amount <= 1:
                raise ValueError(t("fields.strength"))
            result = mesh.smooth(data, weight * amount, op["steps"])
        elif kind == "mix":
            keys(op, (*head, "amount", "other"), optional)
            result = data + self.delta(shape, name(op["other"])) * (weight * amount)[:, None]
        elif kind == "radial":
            keys(op, (*head, "amount"), (*optional, "add"))
            if "axis" not in spec or type(op.get("add", False)) is not bool:
                raise ValueError(t("fields.radialAxis"))
            band = spec["axis"]
            vectors, _, _ = axis(mesh.points, band["start"], band["end"], spec.get("mirror", False))
            result = (weight * amount)[:, None] * vectors
            if op.get("add", False):
                result += data
            elif target == morph:
                raise ValueError(t("fields.radialName"))
        else:
            raise ValueError(t("fields.unknownOp", kind=kind))
        return {target: result}

    def _step(self, op):
        changes = self._plan(op)
        shape = op["shape"]
        present = {n.casefold() for n in self.names(shape)}
        for target, delta in changes.items():
            if op["op"] == "split" or "target" in op or op.get("create"):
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

    def undo(self):
        if not self._history:
            return False
        prior, batch = self._history.pop()
        self._redo.append((self._edits, batch))
        self._edits = prior
        return True

    def redo(self):
        if not self._redo:
            return False
        following, batch = self._redo.pop()
        self._history.append((self._edits, batch))
        self._edits = following
        return True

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
