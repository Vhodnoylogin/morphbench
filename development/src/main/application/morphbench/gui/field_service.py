"""Select and retain isolated field editing sessions for the local viewer."""
from __future__ import annotations

from base64 import b64encode
from collections import OrderedDict
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock

from ..common.i18n import t
from ..morphs.bodyslide import Library
from ..morphs.bodyslide_build import build_project
from ..morphs.field_geometry import keys
from .field_workspace import FieldWorkspace


def _roots(body):
    roots = body["roots"]
    if (not isinstance(roots, list) or not roots
            or any(not isinstance(p, str) or not Path(p).is_absolute() for p in roots)):
        raise ValueError(t("fields.absolute"))
    return roots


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
