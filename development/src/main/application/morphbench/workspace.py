"""Session transactions, history, recipe validation and replay across domains."""
from __future__ import annotations

import copy
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps

from .common.i18n import t
from .physics.havok import CapsuleIndexError
from .physics.workspace import PhysicsWorkspace
from .plugins.session import AddonSessionMixin  # Python compatibility


WORKSPACE_TABS = {
    "morphs": ("sliders", "display"),
    "colliders": ("edit", "display"),
    "physics": ("configuration", "ranges"),
    "slots": ("author", "display"),
}

# Release navigation is deliberately narrower than the scripted workspace API.
# Keep experimental owners and old recipes usable without offering their pages.
WORKSPACE_ENABLED_MODES = ("morphs", "colliders", "physics")


_WORKSPACE_ACTIONS = {
    "workspace_mode": (1, 1), "workspace_tab": (1, 1),
    "morph_restore": (2, 2),
    "respect_file_visibility": (1, 2),
    "physics_replace": (1, 1), "physics_set": (2, 2), "physics_weight": (1, 1),
    "ppb_replace": (1, 1), "ppb_set": (2, 2),
    "ppb_to_collider": (3, 3), "ppb_from_collider": (3, 3),
    "ppb_link": (3, 3), "ppb_unlink": (0, 0),
    "collider_select": (1, 2), "collider_set": (3, 3),
    "collider_translate": (3, 3), "collider_add": (4, 4),
    "collider_remove": (1, 2), "collider_reset": (0, 0),
}


_PPB_TRANSFERS = ("ppb_to_collider", "ppb_from_collider", "ppb_link")
_CAPSULE_INDEX = dict.fromkeys(_PPB_TRANSFERS, 2) | {
    "collider_select": 1, "collider_set": 1, "collider_translate": 1, "collider_remove": 1,
}


def _workspace_call(action):
    """Decode the wire arguments without mutating a saved recipe or relaxing the Python API."""
    if not isinstance(action, dict) or action.keys() != {"method", "args"}:
        raise ValueError(t("workspace.invalid", field="action"))
    name, args = action["method"], action["args"]
    if not isinstance(name, str) or name not in _WORKSPACE_ACTIONS or not isinstance(args, list):
        raise ValueError(t("workspace.invalid", field="method"))
    lo, hi = _WORKSPACE_ACTIONS[name]
    if not lo <= len(args) <= hi:
        raise ValueError(t("workspace.invalid", field="arguments"))
    if name == "collider_set" and not isinstance(args[2], dict):
        raise ValueError(t("colliderEditor.changes"))
    # JSON numbers have no separate integer type in the browser.
    pos = _CAPSULE_INDEX.get(name)
    if pos is not None and pos < len(args) and type(args[pos]) is float and args[pos].is_integer():
        args = args.copy()
        args[pos] = int(args[pos])
    return name, args


def recipe_actions(recipe, source, *, require_source=False):
    """Validate a recipe envelope/loaded identity without reading files or state."""
    if (not isinstance(recipe, dict) or recipe.get("format") != "morphbench-workspace"
            or recipe.get("version") != 1 or not isinstance(recipe.get("actions"), list)):
        raise ValueError(t("workspace.invalid", field="recipe"))
    geometry = any(str(action.get("method", "")).startswith("collider_")
                   or action.get("method") in _PPB_TRANSFERS
                   for action in recipe["actions"] if isinstance(action, dict))
    if (require_source and source is None) or ((require_source or geometry) and recipe.get("source") != source):
        raise ValueError(t("workspace.stale"))
    return recipe["actions"]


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


@contextmanager
def _workspace_batch(bench):
    """Commit a staged batch only if its final recovery recipe fits."""
    edit = bench.edit_session(editors=True)
    candidate = edit.candidate
    editing = getattr(bench, "_workspace_editing", False)
    candidate._workspace_editing = True
    yield candidate
    candidate._workspace_check_recipe()
    if editing:
        candidate._workspace_editing = editing
    else:
        candidate.__dict__.pop("_workspace_editing", None)
    edit.commit()


def workspace_edit(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        # A direct edit adds at most seven numeric fields and one geometry action.
        # Batches check once on exit. Fitting stages arbitrary bundles separately.
        if (getattr(self, "_workspace_editing", False)
                or self._workspace_recipe_size() + 8 <= int(self.cfg["workspaceActionLimit"])):
            return method(self, *args, **kwargs)
        with _workspace_batch(self) as candidate:
            return method(candidate, *args, **kwargs)
    return guarded


@dataclass(frozen=True)
class MorphPreset:
    source: object
    sliders: object

    def matches(self, active):
        """Compare two dicts, never hashes against whole sources or slider rows."""
        if not active or not isinstance(self.source, dict) or self.source.keys() != active.keys():
            return 0, 0
        return (int(self.source["nifSha256"] == active["nifSha256"]),
                int(self.source["triSha256"] == active["triSha256"]))

    def values(self):
        """Validate rows exactly as the original restore path and return a dict."""
        if not isinstance(self.sliders, list):
            raise ValueError(t("workspace.invalid", field="sliders"))
        values = {}
        for row in self.sliders:
            if (not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], str)
                    or row[0] in values or type(row[1]) not in (int, float)):
                raise ValueError(t("workspace.invalid", field="sliders"))
            values[row[0]] = row[1]
        return values


class WorkspaceMixin:
    def edit_session(self, *, editors=False):
        """Stage facade operations without exposing private owners to presenters."""
        return SessionEdit(self, editors=editors)

    def workspace_source(self):
        """Lexical source path and loaded-byte identity; never a fresh disk guess."""
        return None if self.rig is None else {"skeleton": str(self.rig.path), "sha256": self.rig.source_sha256}

    def workspace_actions(self, recipe, *, require_source=False):
        return recipe_actions(recipe, self.workspace_source(), require_source=require_source)

    def morph_source(self):
        """Loaded file identities, independent of the installation path."""
        nif = self.model.source_sha256 if self.model is not None else None
        tri = self.morph_set.source_sha256 if self.morph_set is not None else None
        return {"nifSha256": nif, "triSha256": tri} if nif and tri else None

    def morph_restore(self, source, sliders):
        """Replace the preview's complete coefficient vector on the same NIF/TRI."""
        preset = MorphPreset(source, sliders)
        nif, tri = preset.matches(self.morph_source())
        if not (nif and tri):
            raise ValueError(t("workspace.morphSource"))
        return self._restore_preset(preset.values(), nif, tri)

    def _workspace_recipe_size(self):
        """Count recovery actions without taking expensive public document snapshots."""
        count = 4 + (len(self.rig.edit_actions) + 2 if self.rig is not None else 0)
        for name in ("_fsmp_workspace", "_cbpc_workspace", "_ppb_workspace"):
            owner = getattr(self, name, None)
            if owner is not None:
                count += owner.recipe_size()
        count += bool(getattr(self, "_ppb_binding", None))
        return count

    def _workspace_check_recipe(self, delta=0):
        """Match the browser's final recipe budget, rather than just its input batch."""
        if self._workspace_recipe_size() + delta > int(self.cfg["workspaceActionLimit"]):
            raise ValueError(t("workspace.invalid", field="actions"))

    def workspace_modes(self):
        """Supported mode keys. The browser groups colliders and physics under Physics."""
        return list(WORKSPACE_ENABLED_MODES)

    def workspace_mode(self, mode="morphs"):
        mode = "morphs" if mode == "mesh" else mode
        if not isinstance(mode, str) or mode not in WORKSPACE_TABS:
            raise ValueError(t("workspace.invalid", field="mode"))
        self._workspace_mode = mode
        self.slots_mode("slots" if mode == "slots" else "mesh")
        self.show_colliders(mode == "colliders", False)
        return self.workspace_state()

    def workspace_tab(self, tab):
        mode = self.workspace_state()["mode"]
        # PPB controls now belong to the common editor; retained links and recipes
        # still reach it without losing their document or geometry edits.
        if mode == "colliders" and tab == "ppb":
            tab = "edit"
        if tab not in WORKSPACE_TABS[mode]:
            raise ValueError(t("workspace.invalid", field="tab"))
        if not hasattr(self, "_workspace_tabs"):
            self._workspace_tabs = {}
        self._workspace_tabs[mode] = tab
        return self.workspace_state()

    def workspace_state(self):
        mode = getattr(self, "_workspace_mode", "slots" if self._placements.mode == "slots" else "morphs")
        tabs = WORKSPACE_TABS[mode]
        tab = getattr(self, "_workspace_tabs", {}).get(mode, tabs[0])
        if mode == "colliders" and tab == "ppb":
            tab = "edit"
        return {"mode": mode, "tab": tab,
                "tabs": list(tabs)}

    def workspace_replay(self, actions):
        """Bounded allowlist; numerical calls only, never arbitrary attribute access."""
        if not isinstance(actions, list) or len(actions) > int(self.cfg["workspaceActionLimit"]):
            raise ValueError(t("workspace.invalid", field="actions"))
        calls = [_workspace_call(action) for action in actions]
        with _workspace_batch(self) as candidate:
            try:
                for name, args in calls:
                    # Both numeric owners are already isolated. A recipe never reads
                    # the intermediate snapshots returned by single-field calls.
                    if name == "physics_set":
                        candidate._physics_owner()._edit(*args)
                    elif name == "ppb_set":
                        candidate._ppb_edit(*args)
                    else:
                        getattr(candidate, name)(*args)
            except CapsuleIndexError as exc:
                raise ValueError(str(exc)) from None
        return self.workspace_state()
