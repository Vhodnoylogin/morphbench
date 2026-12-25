"""Session state, bounded workspace edits and the versioned add-on facade.

Format adapters supply normalized documents. PhysicsWorkspace and PpbDocument
own their validated fields. AddonRegistry owns package and filesystem effects.
"""
from __future__ import annotations

import copy
import math
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
from hashlib import sha256
from pathlib import Path

import numpy as np

from .addons import AddonRegistry, decode_state, state_limits, validate_state
from .colliders import CapsuleIndexError
from .environment import _canonical
from .i18n import t
from .physics_workspace import PhysicsWorkspace, PpbDocument, _finite, node_matrix, ppb_value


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

    def _new_document(self, cls):
        return cls(max_chars=int(self.cfg["physicsMaxChars"]), max_fields=int(self.cfg["physicsMaxFields"]))

    def physics_kind(self):
        """The target of unqualified edits. Each format retains its own overrides."""
        return getattr(self, "_physics_kind", "fsmp")

    def _physics_owner(self, kind=None):
        if kind is None:
            kind = self.physics_kind()
        if kind not in ("fsmp", "cbpc"):
            raise ValueError(t("physicsw.document"))
        key = f"_{kind}_workspace"
        if not hasattr(self, key):
            setattr(self, key, self._new_document(PhysicsWorkspace))
        return getattr(self, key)

    def _physics_nif_identity(self):
        """Identify the selected NIF by its lexical path without opening it."""
        if self.model is None:
            return None
        path = self.model.path
        return {"id": sha256(_canonical(path).encode("utf-8")).hexdigest(), "name": path.name}

    @workspace_edit
    def physics_replace(self, document):
        if not isinstance(document, dict) or document.get("kind") not in ("fsmp", "cbpc"):
            raise ValueError(t("physicsw.document"))
        if document["kind"] == "fsmp" and "sourceMesh" not in document and self.model is not None:
            document = dict(document, sourceMesh=self._physics_nif_identity())
            if self.model.source_sha256:
                document["sourceMeshSha256"] = self.model.source_sha256
        state = self._physics_owner(document["kind"]).replace(document)
        self._physics_kind = document["kind"]
        return state

    @workspace_edit
    def physics_set(self, field_id, value):
        return self._physics_owner().set(field_id, value)

    def physics_update(self, values):
        """Apply a mapping of field IDs to numbers atomically, returning one detached state."""
        if not isinstance(values, dict):
            raise ValueError(t("workspace.invalid", field="values"))
        current = self._physics_owner()
        candidate = current._stage(values.items())
        self._workspace_check_recipe(candidate.recipe_size() - current.recipe_size())
        setattr(self, f"_{self.physics_kind()}_workspace", candidate)
        return candidate.state()

    def physics_edits(self, kind=None):
        """Return just the current numeric overrides, keyed by field ID."""
        return self._physics_owner(kind).edits()

    def physics_background(self):
        """Inactive document and overrides for a combined viewer."""
        return self._physics_owner("cbpc" if self.physics_kind() == "fsmp" else "fsmp").source()

    def physics_state(self, kind=None):
        bindings = None if self.model is None else self.model.fsmp_bindings
        return dict(self._physics_owner(kind).state(), previewWeight=getattr(self, "_physics_weight", 0.0),
                    nifFsmpBindings=None if bindings is None else list(bindings),
                    nifIdentity=self._physics_nif_identity())

    def physics_collision_meshes(self):
        """Find static file matches for explicit FSMP declarations in the current model."""
        result = []
        for group in self._physics_owner("fsmp").mesh_groups():
            name = group["name"]
            row = {"group": group["id"], "type": group["tag"], "shape": name, "sourceSettings": group["fsmpMesh"]}
            if not name:
                row["status"] = "unnamed"
            elif self.model is None:
                row["status"] = "no-model"
            elif name in self.model.duplicate_shape_names:
                row["status"] = "ambiguous"
            elif name not in self.model.shapes:
                row["status"] = "missing"
            else:
                shape = self.model.shape(name)
                row.update(status="file-match", vertices=shape.vertex_count, triangles=shape.triangle_count,
                           fileVisibility=shape.file_visibility["state"])
            result.append(row)
        return result

    @workspace_edit
    def physics_weight(self, value):
        """Select a static contact-preview weight; never mutate a mesh or provider config."""
        value = _finite(value)
        if not 0 <= value <= 100:
            raise ValueError(t("physicsw.contactWeight"))
        self._physics_weight = value
        return value

    def physics_export(self, kind=None, *, if_loaded=False):
        return self._physics_owner(kind).export_text(if_loaded=if_loaded)

    def fsmp_mesh_source(self):
        """Unique mesh-only rest nodes. Shapes and ragdoll offsets cannot supply driver frames."""
        from collections import Counter

        model = self.model
        if model is None or not model.source_sha256 or not model.fsmp_bindings or model.scene_graph_issues:
            return None
        declarations = {}
        for path in model.fsmp_bindings:
            normalized = path.replace("\\", "/").lower()
            name = normalized.rsplit("/", 1)[-1]
            declarations.setdefault(name, {})[normalized] = path
        bindings = {name: next(iter(paths.values())) for name, paths in declarations.items()
                    if name and len(paths) == 1}
        names = Counter(node.name.casefold() for node in model.rest_nodes.values())
        reserved = {name.casefold() for name in model.shapes}
        if self.rig is not None:
            reserved.update(name.casefold() for name in self.rig.matrices)
            reserved.update(name.casefold() for name in self.rig.bodies)
        result = {}
        for block, node in model.rest_nodes.items():
            key = node.name.casefold()
            if not key or key in reserved or names[key] != 1 or node.world is None:
                continue
            matrix = node_matrix(node.world.tolist())
            if matrix is not None:
                result[node.name] = {"source": "mesh", "block": block, "matrix": matrix}
        return {"frames": result, "bindings": bindings, "sha256": model.source_sha256,
                "identity": self._physics_nif_identity()}

    def physics_envelopes(self, kind=None):
        return self._physics_owner(kind).envelopes(
            self.slots_anchors(), mesh_source=self.fsmp_mesh_source(),
            weight=getattr(self, "_physics_weight", 0.0))

    def physics_evidence(self, *, runtime_evidence=None, runtime_stage=None, runtime_animation=None):
        """Export authoring inputs and optionally cite a separately captured runtime trace."""
        from .physics_evidence import report
        state = self.physics_state()
        return report(self.model, self.morph_set, self.rig, self.sliders(),
                      set(self.visible_shapes()) if self.model is not None else set(), state,
                      self.physics_export() if state["document"] is not None else None,
                      self.physics_envelopes(), runtime_evidence=runtime_evidence,
                      runtime_stage=runtime_stage, runtime_animation=runtime_animation)

    def _ppb_owner(self):
        if not hasattr(self, "_ppb_workspace"):
            self._ppb_workspace = self._new_document(PpbDocument)
        return self._ppb_workspace

    @workspace_edit
    def ppb_replace(self, document):
        if not isinstance(document, dict) or document.get("kind") != "ppb":
            raise ValueError(t("physicsw.document"))
        candidate = self._new_document(PpbDocument)
        state = candidate.replace(document)
        self._ppb_workspace, self._ppb_binding = candidate, None
        return dict(state, binding=None)

    @workspace_edit
    def ppb_set(self, field_id, value):
        self._ppb_edit(field_id, value)
        return self.ppb_state()

    def _ppb_edit(self, field_id, value):
        owner = self._ppb_owner()
        candidate = owner if getattr(self, "_workspace_editing", False) else owner._stage()
        candidate._edit(field_id, ppb_value(value))
        self._ppb_commit_source(candidate, {field_id})

    def _ppb_commit_source(self, candidate, changed_ids):
        """Publish source edits and their bound geometry together, after validation."""
        binding = getattr(self, "_ppb_binding", None)
        if binding:
            ids, _ = self._ppb_owner().geometry(binding["capsule"])
            if changed_ids.intersection(ids):
                _, changes = candidate.geometry(binding["capsule"])
                self._require_rig()
                rig = self.rig if getattr(self, "_workspace_editing", False) else copy.deepcopy(self.rig)
                rig.set_capsule(binding["bone"], binding["index"], changes)
                self.rig = rig
        self._ppb_workspace = candidate

    def ppb_state(self):
        return dict(self._ppb_owner().state(), binding=copy.deepcopy(getattr(self, "_ppb_binding", None)))

    def ppb_export(self, *, if_loaded=False):
        return self._ppb_owner().export_text(if_loaded=if_loaded)

    @workspace_edit
    def ppb_link(self, capsule_id, bone, index):
        """Explicitly bind one current source record to an existing editable NIF capsule."""
        _, changes = self._ppb_owner().geometry(capsule_id)
        self._require_rig()
        candidate = copy.deepcopy(self.rig)
        candidate.set_capsule(bone, index, changes)
        self.rig = candidate
        self._ppb_binding = {"capsule": capsule_id, "bone": bone, "index": int(index)}
        return self.ppb_state()

    @workspace_edit
    def ppb_unlink(self):
        """Detach the live binding while retaining both owners' current edits."""
        self._ppb_binding = None
        return self.ppb_state()

    def _ppb_target(self, bone, index):
        binding = getattr(self, "_ppb_binding", None)
        return bool(binding and binding["bone"] == bone and binding["index"] == index)

    def _ppb_edit_collider(self, bone, index, changes=None, delta=None):
        """Stage both owners; only the explicitly edited geometry spans are written back."""
        binding = self._ppb_binding
        ids, _ = self._ppb_owner().geometry(binding["capsule"])
        rig = copy.deepcopy(self.rig)
        if delta is None:
            result = rig.set_capsule(bone, index, changes)
            for key in ("p1", "p2", "radius"):
                if key in changes:
                    raw = [changes[key]] if key == "radius" else changes[key]
                    for value in raw:
                        ppb_value(float(value))
            touched = set(changes)
        else:
            result = rig.translate(bone, index, delta)
            # Check before float32 rounding too: an underflow must not silently become zero.
            for value in delta:
                ppb_value(float(value))
            previous = self.rig._editor_capsule(bone, index)
            offset = rig._editor_vector(delta, "delta")
            for endpoint in (previous.p1, previous.p2):
                for value, displacement in zip(endpoint, offset):
                    ppb_value(float(value) + float(displacement))
            touched = {"p1", "p2"}
        values = [ppb_value(value) for value in result["p1"] + result["p2"] + [result["radius"]]]
        if values[-1] <= 0:
            raise ValueError(t("ppbw.transfer"))
        parts = ("p1",) * 3 + ("p2",) * 3 + ("radius",)
        edits = ((key, value) for key, value, part in zip(ids, values, parts) if part in touched)
        owner = self._ppb_owner()._stage(edits)
        self.rig, self._ppb_workspace = rig, owner
        return result

    @workspace_edit
    def ppb_to_collider(self, capsule_id, bone, index):
        """Copy explicit source geometry to one user-selected existing NIF capsule."""
        _, changes = self._ppb_owner().geometry(capsule_id)
        return self.collider_set(bone, index, changes)

    @workspace_edit
    def ppb_from_collider(self, capsule_id, bone, index):
        """Copy selected NIF geometry to existing source spans, preserving every other byte."""
        ids, _ = self._ppb_owner().geometry(capsule_id)
        self._require_rig()
        try:
            cap = self.rig.capsule_row(bone, index)
        except (KeyError, CapsuleIndexError):
            raise ValueError(t("ppbw.transfer")) from None
        if cap["radius"] <= 0:
            raise ValueError(t("ppbw.transfer"))
        values = [ppb_value(value) for value in cap["p1"] + cap["p2"] + [cap["radius"]]]
        owner = self._ppb_owner()._stage(zip(ids, values))
        self._ppb_commit_source(owner, set(ids))
        return self.ppb_state()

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


class AddonSessionMixin:
    """Detached reads and validated batch edits for the versioned browser SDK."""

    def addon_state_limits(self) -> dict:
        return state_limits(self.cfg["addonStateMaxBytes"], self.cfg["addonStateMaxDepth"])

    def addon_validate_state(self, value):
        return validate_state(value, max_bytes=self.cfg["addonStateMaxBytes"],
                              max_depth=self.cfg["addonStateMaxDepth"])

    def addon_decode_state(self, data: str):
        return decode_state(data, max_bytes=self.cfg["addonStateMaxBytes"],
                            max_depth=self.cfg["addonStateMaxDepth"])

    def _addon_packages(self):
        if not hasattr(self, "_addon_registry"):
            directory = self.cfg.addon_directory()
            registry = AddonRegistry(Path(directory), self.cfg["addonLimits"])
            errors = registry.discover()
            self._addon_registry = registry
            self._addon_discovery_errors = errors
        return self._addon_registry

    def addons(self, *, rescan=False) -> dict:
        registry = self._addon_packages()
        if rescan:
            self._addon_discovery_errors = registry.discover()
        return {"apiVersion": 1, "addons": registry.list(), "directory": str(registry.folder),
                "discoveryErrors": copy.deepcopy(self._addon_discovery_errors)}

    def addon_load(self, path) -> dict:
        return self._addon_packages().load(path)

    def addon_install(self, path) -> dict:
        return self._addon_packages().install(path)

    def addon_install_bytes(self, data: bytes) -> dict:
        return self._addon_packages().install_bytes(data)

    def addon_update(self, path) -> dict:
        return self._addon_packages().update(path)

    def addon_update_bytes(self, data: bytes) -> dict:
        return self._addon_packages().update_bytes(data)

    def addon_enable(self, identifier: str, enabled: bool) -> dict:
        return self._addon_packages().set_enabled(identifier, enabled)

    def addon_asset(self, identifier: str, name: str, *, generation=None) -> tuple[bytes, str]:
        return self._addon_packages().asset(identifier, name, generation=generation)

    def addon_scene(self) -> dict:
        opened = self.is_open()
        summary = self.summary() if opened else None
        visible = set(self.visible_shapes()) if opened else set()
        ragdoll = self.ragdoll()
        return {"open": opened,
                "names": {"nif": Path(summary["nif"]).name if summary else None,
                          "tri": Path(summary["tri"]).name if summary and summary["tri"] else None,
                          "skeleton": self.rig.path.name if self.rig else None,
                          "ragdoll": Path(ragdoll["file"]).name if ragdoll and ragdoll.get("file") else None},
                "summary": copy.deepcopy(summary),
                "shapes": [{"name": row["name"], "vertices": row["vertices"],
                            "triangles": row["triangles"], "visible": row["name"] in visible}
                           for row in self.shapes()] if opened else [],
                "workspace": self.workspace_state(),
                "colliders": self.collider_editor_payload(),
                "fileVisibility": self.file_visibility()}

    def addon_geometry_frame(self, shape: str) -> dict | None:
        """A rigid shape uses its unique authored ancestry including the file root.

        Skinned input keeps the original pre-skin convention. Applying a rigid node
        transform to it would apply part of the bind pose twice.
        """
        mesh = self.model.shape(shape)
        if shape in self.model.duplicate_shape_names:
            return None
        info = {"nifSha256": self.model.source_sha256, "shapeBlock": mesh.block}
        if mesh.has_skin or mesh.skin_bones or mesh.block < 0:
            return info
        node = self.model.rest_nodes.get(mesh.block)
        if self.model.scene_graph_issues or node is None or node.name != shape or node.world is None:
            return None
        matrix = node_matrix(node.world.tolist())
        if matrix is None:
            return None
        return {**info, "shapeToModel": matrix, "rootPolicy": "include-authored-root"}

    def addon_geometry(self, shape: str) -> dict:
        self._require()
        mesh = self.model.shape(shape)
        frame = self.addon_geometry_frame(shape)
        if frame is None:
            raise ValueError(t("page.addonFrame"))
        base, current = mesh.verts, self.deformed(shape)
        if "shapeToModel" in frame:
            matrix = np.asarray(frame["shapeToModel"])
            base = base @ matrix[:3, :3].T + matrix[:3, 3]
            current = current @ matrix[:3, :3].T + matrix[:3, 3]
        return {"name": shape, "space": "model", **frame, "vertices": current.reshape(-1).tolist(),
                "baseVertices": base.reshape(-1).tolist(),
                "triangles": mesh.tris.reshape(-1).tolist(), "boneNames": self.shape_bone_names(shape)}

    def addon_morphs(self) -> dict:
        return {"names": self.morphs() if self.morph_set else [], "values": self.sliders()}

    def addon_set_morphs(self, values: dict) -> dict:
        self._require()
        # The facade may expose only a subset of the underlying TRI.
        if not isinstance(values, dict):
            raise ValueError(t("err.addonParams"))
        names = self.morphs() if self.morph_set else []
        allowed = set(names) if len(values) > 1 else names
        if any(name not in allowed or isinstance(value, bool) or not isinstance(value, (int, float))
               for name, value in values.items()):
            raise ValueError(t("err.addonParams"))
        try:
            result = self.set_sliders(values)
        except ValueError:
            raise ValueError(t("err.addonParams")) from None
        return {"names": names, "values": result}

    def addon_reset_morphs(self) -> dict:
        self.reset_sliders()
        return self.addon_morphs()

    def addon_view(self) -> dict:
        return {"state": self.view_state(precise=True), "presets": self.presets()}

    def addon_set_view(self, changes: dict) -> dict:
        def numeric(value):
            return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
        if (not isinstance(changes, dict)
                or set(changes) - {"preset", "yaw", "pitch", "zoom", "pan", "visibleShapes"}
                or any(not numeric(changes[key]) for key in ("yaw", "pitch", "zoom") if key in changes)
                or "zoom" in changes and changes["zoom"] <= 0
                or "preset" in changes and (not isinstance(changes["preset"], str)
                    or changes["preset"] not in self.presets())
                or "pan" in changes and (not isinstance(changes["pan"], list)
                    or len(changes["pan"]) != 2 or not all(numeric(value)
                        and abs(value) <= float(np.finfo(np.float32).max) for value in changes["pan"]))
                or "visibleShapes" in changes and (not isinstance(changes["visibleShapes"], list)
                    or any(not isinstance(name, str) or not self.is_open()
                           or name not in self.model.shapes for name in changes["visibleShapes"]))):
            raise ValueError(t("err.addonParams"))
        previous = self.view
        self.view = copy.deepcopy(previous)
        try:
            if "preset" in changes:
                self.preset(changes["preset"])
            if "yaw" in changes or "pitch" in changes:
                state = self.view_state(precise=True)
                self.look(changes.get("yaw", state["yaw"]), changes.get("pitch", state["pitch"]))
            if "zoom" in changes:
                self.zoom(changes["zoom"])
            if "pan" in changes:
                self.pan(*changes["pan"])
            if "visibleShapes" in changes:
                self.only(changes["visibleShapes"])
            return self.addon_view()
        except Exception:
            self.view = previous
            raise
