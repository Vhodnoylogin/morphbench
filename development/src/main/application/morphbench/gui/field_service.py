"""Isolated field workspaces for the local viewer. The browser owns the edit history."""
from __future__ import annotations

from base64 import b64encode
from collections import OrderedDict
from copy import copy
import json
from pathlib import Path
import re
from secrets import token_urlsafe
from threading import Lock

import numpy as np

from ..common.i18n import t
from .. import MorphBench
from ..morphs.bodyslide import Library
from ..morphs.bodyslide_build import build_project
from ..morphs.comparison import FieldComparison
from ..morphs.field_geometry import keys
from ..morphs.fields import name
from .web import WebPage


def _roots(body):
    roots = body["roots"]
    if (not isinstance(roots, list) or not roots
            or any(not isinstance(p, str) or not Path(p).is_absolute() for p in roots)):
        raise ValueError(t("fields.absolute"))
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
        self.bench = bench
        self.original = project.editor if project else bench.field_editor()
        self.original.check_files()
        self.reserved = project.reserved if project else set()
        self.label = project.project.get("name") if project else Path(bench.model.path).name
        self.weight = None
        self.models = {}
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
                else:
                    if companion:
                        self.models[other] = companion
            self.models[self.weight] = bench.model

        self.models = dict(sorted(self.models.items()))
        self.compare = FieldComparison(self.original, project=project, models=self.models)

    def _list(self, editor):
        return [{"name": s, "fields": [k for k in editor.names(s) if k not in self.reserved]}
                for s in editor.meshes if not self.project or s in self.project.targets]

    def describe(self):
        shapes = self._list(self.original)
        if not any(s["fields"] for s in shapes):
            raise ValueError(t("fields.noFields"))
        for part in shapes:
            key = part["name"]
            mesh = self.original.meshes[key]
            part["vertices"] = _float(mesh.points)
            part["faces"] = [WebPage._indices(self.compare.mesh(key, w).faces, len(mesh.points), "triangles")
                             for w in self.models]
            part["visibleCounts"] = [len(self.project.visible_rows(key, w)) if self.project else len(mesh.points)
                                     for w in self.models]
        return {"shapes": shapes, "label": self.label, "weights": list(self.models),
                "weight": self.weight, "warning": self.warning, "recipe": self.original.recipe()}

    def _editor(self, recipe):
        fingerprint = json.dumps(recipe, allow_nan=False, separators=(",", ":"))
        if self._cached is None or fingerprint != self._cached[0]:
            base = self._cached[1] if self._cached else self.original
            editor = base.fork(recipe)
            if self.project and any(part not in self.project.targets or key in self.reserved
                                    for part, key in editor.changed):
                raise ValueError(t("fields.reservedSlider"))
            self._cached = (fingerprint, editor)
        return self._cached[1]

    def handle(self, body):
        common = ("op", "id", "recipe")
        if body["op"] in ("package", "verify", "build"):
            if not self.project:
                raise ValueError(t("fields.openProject"))
            project = copy(self.project)
            project.editor = self._editor(body["recipe"])
            if body["op"] == "build":
                keys(body, common)
                return project
            if body["op"] == "verify":
                keys(body, (*common, "weight", "nif"))
                path = Path(body["nif"]) if isinstance(body["nif"], str) else None
                if not path or not path.is_absolute() or path.suffix.lower() != ".nif" or not self.bench.env.allows(path):
                    raise ValueError(t("fields.permitted"))
                sample = MorphBench(self.bench.cfg)
                sample.open(path, skeleton="")
                return {"shapes": project.compare_trip(sample, body["weight"]), "source": sample.morph_source()}
            keys(body, (*common, "title"))
            return project
        if body["op"] != "preview":
            raise ValueError(t("fields.request"))
        keys(body, (*common, "shape", "morph", "weight", "amount", "mask"),
             ("section", "reference", "combine", "precision"))
        editor = self._editor(body["recipe"])
        weight = body["weight"]
        shape, key = name(body["shape"]), name(body["morph"])
        if shape not in editor.meshes or (self.project and shape not in self.project.targets):
            raise ValueError(t("fields.invalidShape"))
        mask = editor.meshes[shape].mask(body["mask"])
        shapes = self._list(editor)
        for part in shapes:
            s = part["name"]
            contours = []
            pair = self.compare.preview(
                s, key, weight=weight, editor=editor, amount=body["amount"], reference=body.get("reference"),
                combine=body.get("combine"), related=s != shape, protection="joins",
                precision=body.get("precision", "source"),
                section=body.get("section"), contours=contours)
            before, after = pair["before"], pair["after"]
            part.update(before=_float(before), after=_float(after))
            if s == shape:
                part.update(mask=_float(mask), vectors=_float(pair["effective"]), original=_float(pair["original"]),
                            difference=_float(np.linalg.norm(after - before, axis=1)),
                            metrics=pair["metrics"], contours=[_float(c) for c in contours],
                            joins=_float(self.compare.mesh(s, weight).boundary("joins")))
        return {"shapes": shapes, "changed": list(editor.changed)}


class FieldService:
    """Bound the number of native model snapshots retained by abandoned browser tabs."""

    def __init__(self, bench, lock=None):
        self.bench = bench
        self.sessions = OrderedDict()
        self.lock = lock or Lock()
        self._building = Lock()
        self._closed = False

    def request(self, body):
        with self.lock:
            if self._closed:
                raise ValueError(t("fields.expired"))
            result = self._request(body)
            if body["op"] not in ("build", "package"):
                return result
            if not self._building.acquire(blocking=False):
                raise ValueError(t("fields.buildBusy"))
        # The request owns an immutable editor fork. Reacquire the viewer lock
        # only for native readback. Other tabs can work during the external build.
        try:
            if body["op"] == "package":
                try:
                    return {"zip": b64encode(result.archive(body["title"])).decode("ascii")}
                except FileExistsError as exc:
                    raise ValueError(str(exc)) from exc
            job = build_project(result, read_guard=self.lock)
            return {"report": job.report, "zip": b64encode(job.archive).decode("ascii")}
        finally:
            self._building.release()

    def close(self):
        with self.lock:
            self._closed = True
            self.sessions.clear()
        # Never abandon a private build directory when the launcher closes.
        with self._building:
            pass

    def _request(self, body):
        if not isinstance(body, dict):
            raise ValueError(t("fields.expected"))
        op = body.get("op")
        if op == "catalog":
            keys(body, ("op", "roots"), ("presets",))
            library = Library(_roots(body), self.bench.env)
            result = {"projects": library.catalog()}
            if body.get("presets") is True:
                try:
                    result["presets"] = library.presets()
                except (OSError, ValueError) as error:
                    result["presetWarning"] = str(error)
            return result
        if op in ("built", "project"):
            project = None
            if op == "built":
                keys(body, ("op", "source"))
                if not body["source"] or body["source"] != self.bench.morph_source():
                    raise ValueError(t("fields.selection"))
            else:
                keys(body, ("op", "roots", "osp", "project"), ("preset",))
                preset = body.get("preset")
                if preset is not None:
                    keys(preset, ("file", "name", "sha256"), ("set",))
                    if not isinstance(preset["sha256"], str):
                        raise ValueError(t("fields.presetFile"))
                project = self.bench.bodyslide(_roots(body), body["osp"], body["project"], preset=preset)
            item = FieldWorkspace(self.bench, project)
            answer = item.describe()
            if project:
                answer["preset"] = project.preset
            token = token_urlsafe(24)
            self.sessions[token] = item
            if len(self.sessions) > 4:
                self.sessions.popitem(last=False)
            return {"id": token, **answer}
        token = body.get("id")
        if not isinstance(token, str) or token not in self.sessions:
            raise ValueError(t("fields.expired"))
        if op == "close":
            keys(body, ("op", "id"))
            del self.sessions[token]
            return {}
        operations = body.get("recipe", {}).get("operations") if isinstance(body.get("recipe"), dict) else None
        if not isinstance(operations, list) or len(operations) > int(self.bench.cfg["workspaceActionLimit"]):
            raise ValueError(t("fields.history"))
        self.sessions.move_to_end(token)
        try:
            return self.sessions[token].handle(body)
        except (FloatingPointError, OverflowError) as exc:
            raise ValueError(t("fields.numeric")) from exc
