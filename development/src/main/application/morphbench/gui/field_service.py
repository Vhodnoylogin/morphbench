"""Select and retain isolated field editing sessions for the local viewer."""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from secrets import token_urlsafe

from ..common.i18n import t
from ..morphs.bodyslide import Library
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

    def __init__(self, bench):
        self.bench = bench
        self.sessions = OrderedDict()

    def request(self, body):
        if not isinstance(body, dict):
            raise ValueError(t("fields.expected"))
        op = body.get("op")
        if op == "catalog":
            keys(body, ("op", "roots"))
            return {"projects": Library(_roots(body), self.bench.env).catalog()}
        if op in ("built", "project"):
            project = None
            if op == "built":
                keys(body, ("op", "source"))
                if not body["source"] or body["source"] != self.bench.morph_source():
                    raise ValueError(t("fields.selection"))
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
