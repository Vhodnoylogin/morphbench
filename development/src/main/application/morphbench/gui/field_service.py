"""Isolated field workspaces for the local viewer. The browser owns the edit history."""
from __future__ import annotations

from base64 import b64encode
from collections import OrderedDict
from copy import copy
import json
from pathlib import Path
import re
from secrets import token_urlsafe

import numpy as np

from .. import MorphBench
from ..morphs.bodyslide import Library
from ..morphs.field_geometry import FieldMesh, keys, number
from ..morphs.fields import dense, name
from .web import WebPage


def _roots(body):
    roots = body["roots"]
    if (not isinstance(roots, list) or not roots
            or any(not isinstance(p, str) or not Path(p).is_absolute() for p in roots)):
        raise ValueError("Choose one or more absolute BodySlide directories")
    return roots


def _float(values):
    with np.errstate(over="raise", invalid="raise"):
        return WebPage._b64(values, "<f4")


def _other_weight(bench, weight):
    path = Path(bench.model.path)
    other = path.with_name(path.stem[:-1] + str(weight // 100) + path.suffix)
    if not bench.env.allows(other) or not other.is_file():
        return None
    companion = MorphBench(bench.cfg)
    companion.open(other, skeleton="")
    if (not companion.morph_source() or companion.morph_set.source_sha256 != bench.morph_set.source_sha256
            or companion.model.duplicate_shape_names
            or companion.model.shapes.keys() != bench.model.shapes.keys()):
        return None
    for key, part in bench.model.shapes.items():
        loaded = companion.model.shapes[key]
        if loaded.vertex_count != part.vertex_count or not np.array_equal(loaded.tris, part.tris):
            return None
    return companion.model


class FieldWorkspace:
    """Keep one immutable shape basis. Changing the displayed weight never reindexes a brush."""

    def __init__(self, bench, project=None):
        self.project = project
        self.original = project.editor if project else bench.field_editor()
        self.original.check_files()
        self.reserved = project.reserved if project else set()
        self.label = project.project.get("name") if project else Path(bench.model.path).name
        self.weight = None
        self.models = {}
        self._meshes = {}
        self._cached = None
        self.warning = ""
        if project:
            self.weight = 0
            self.models = {0: project.model, 100: project.model}
        else:
            match = re.search(r"_([01])\.nif$", self.label, re.I)
            if match:
                self.weight = int(match[1]) * 100
                other = 100 - self.weight
                try:
                    companion = _other_weight(bench, other)
                except (OSError, TypeError, ValueError, RuntimeError) as exc:
                    self.warning = str(exc)
                if companion:
                    self.models[other] = companion
            self.models[self.weight] = bench.model

    def _mesh(self, part, weight):
        if (part, weight) not in self._meshes:
            mesh = self.original.meshes[part]
            if self.project:
                keep = np.zeros(len(mesh.points), dtype=bool)
                keep[self.project.visible_rows(part, weight)] = True
                if not keep.all():
                    mesh = FieldMesh(mesh.points, mesh.faces[keep[mesh.faces].all(axis=1)])
            elif weight != self.weight:
                mesh = FieldMesh(self.models[weight].shapes[part].verts, mesh.faces)
            self._meshes[part, weight] = mesh
        return self._meshes[part, weight]

    def _list(self, editor):
        return [{"name": s, "fields": [k for k in editor.names(s) if k not in self.reserved]}
                for s in editor.meshes if not self.project or s in self.project.targets]

    def describe(self):
        shapes = self._list(self.original)
        if not any(s["fields"] for s in shapes):
            raise ValueError("No editable XYZ fields on this model")
        for part in shapes:
            key = part["name"]
            mesh = self.original.meshes[key]
            part["vertices"] = _float(mesh.points)
            part["faces"] = [WebPage._indices(self._mesh(key, w).faces, len(mesh.points), "triangles")
                             for w in self.models]
            part["visibleCounts"] = [len(self.project.visible_rows(key, w)) if self.project else len(mesh.points)
                                     for w in self.models]
        return {"shapes": shapes, "label": self.label, "weights": list(self.models),
                "weight": self.weight, "warning": self.warning, "recipe": self.original.recipe()}

    def _editor(self, recipe):
        fingerprint = json.dumps(recipe, allow_nan=False, separators=(",", ":"))
        if self._cached is None or fingerprint != self._cached[0]:
            # replay() replaces its own containers. Source and welded mesh caches stay shared.
            editor = copy(self.original).replay(recipe)
            if self.project and any(part not in self.project.targets or key in self.reserved
                                    for part, key in editor.changed):
                raise ValueError("Cannot change a reserved BodySlide slider")
            self._cached = (fingerprint, editor)
        return self._cached[1]

    def handle(self, body):
        common = ("op", "id", "recipe")
        if body["op"] == "package":
            keys(body, (*common, "title"))
            if not self.project:
                raise ValueError("An OSP project is required to write OSD files")
            project = copy(self.project)
            project.editor = self._editor(body["recipe"])
            return {"zip": b64encode(project.archive(body["title"])).decode("ascii")}
        if body["op"] != "preview":
            raise ValueError("Unknown field request")
        keys(body, (*common, "shape", "morph", "weight", "amount", "mask"),
             ("section", "reference", "combine"))
        editor = self._editor(body["recipe"])
        weight = body["weight"]
        if (weight is not None and type(weight) is not int) or weight not in self.models:
            raise ValueError("No matching build for that weight")
        shape, key = name(body["shape"]), name(body["morph"])
        reference = name(body.get("reference", key))
        selected = [key]
        if "combine" in body:
            selected.append(name(body["combine"]))
        if (shape not in editor.meshes or (self.project and shape not in self.project.targets)
                or len(set(selected)) != len(selected)
                or any(k in self.reserved or k not in editor.names(shape) for k in selected)
                or ("reference" in body and reference not in editor.base[shape])):
            raise ValueError("Unknown, duplicate or reserved field")
        amount = number(body["amount"])
        mask = editor.meshes[shape].mask(body["mask"])
        shapes = self._list(editor)
        if self.project:
            working = copy(self.project)
            working.editor = editor
        for part in shapes:
            s = part["name"]
            mesh = self._mesh(s, weight)
            stock = editor.base[s].get(reference)
            source = np.zeros_like(mesh.points) if stock is None else dense(stock, len(mesh.points))
            edited = np.zeros_like(mesh.points)
            for morph in selected:
                if morph in part["fields"]:
                    edited += editor.delta(s, morph)
            left = right = mesh.points
            if self.project:
                defaults = self.project.default_points
                left = defaults(s, weight, exclude=(reference,), source=True)
                right = working.default_points(s, weight, exclude=(*selected, reference))
            before, after = left + amount * source, right + amount * edited
            part.update(before=_float(before), after=_float(after))
            if s == shape:
                contours = []
                metrics = mesh.diagnostics(before, after, "joins", body.get("section"), contours=contours)
                part.update(mask=_float(mask), vectors=_float(edited), original=_float(source),
                            difference=_float(np.linalg.norm(after - before, axis=1)),
                            metrics=metrics, contours=[_float(c) for c in contours],
                            joins=_float(mesh.boundary("joins")))
        return {"shapes": shapes, "changed": list(editor.changed)}


class FieldService:
    """Bound the number of native model snapshots retained by abandoned browser tabs."""

    def __init__(self, bench):
        self.bench = bench
        self.sessions = OrderedDict()

    def request(self, body):
        if not isinstance(body, dict):
            raise ValueError("Expected a field request")
        op = body.get("op")
        if op == "catalog":
            keys(body, ("op", "roots"))
            return {"projects": Library(_roots(body), self.bench.env).catalog()}
        if op in ("built", "project"):
            project = None
            if op == "built":
                keys(body, ("op", "source"))
                if not body["source"] or body["source"] != self.bench.morph_source():
                    raise ValueError("The active NIF/TRI changed. Reload the model.")
            else:
                keys(body, ("op", "roots", "osp", "project"))
                project = self.bench.bodyslide(_roots(body), body["osp"], body["project"])
            item = FieldWorkspace(self.bench, project)
            answer = item.describe()
            token = token_urlsafe(24)
            self.sessions[token] = item
            if len(self.sessions) > 4:
                self.sessions.popitem(last=False)
            return {"id": token, **answer}
        token = body.get("id")
        if not isinstance(token, str) or token not in self.sessions:
            raise ValueError("Reopen the field editor and load your recipe")
        if op == "close":
            keys(body, ("op", "id"))
            del self.sessions[token]
            return {}
        operations = body.get("recipe", {}).get("operations") if isinstance(body.get("recipe"), dict) else None
        if not isinstance(operations, list) or len(operations) > int(self.bench.cfg["workspaceActionLimit"]):
            raise ValueError("Invalid field history")
        self.sessions.move_to_end(token)
        try:
            return self.sessions[token].handle(body)
        except (FloatingPointError, OverflowError) as exc:
            raise ValueError("Field is outside the supported numeric range") from exc
