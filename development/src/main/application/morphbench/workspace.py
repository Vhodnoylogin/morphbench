"""Mode and generic document state shared by the page, CLI and HTTP clients.

Format recognition belongs to presenter adapters. This owner receives normalized
documents and never imports an XML/TXT presenter or runs a physics solver.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from functools import wraps
from hashlib import sha256

from .environment import _canonical
from .i18n import t
from .physics_workspace import PhysicsWorkspace, _PROVIDER_FLOAT_MAX, _finite, _float32, node_matrix


WORKSPACE_TABS = {
    "morphs": ("sliders", "display"),
    "colliders": ("edit", "display"),
    "physics": ("configuration", "ranges"),
    "slots": ("author", "display"),
}

# Release navigation is deliberately narrower than the scripted workspace API.
# Keep experimental owners and old recipes usable without offering their pages.
WORKSPACE_ENABLED_MODES = ("morphs", "colliders", "physics")


def recipe_actions(recipe, source, *, require_source=False):
    """Validate a recipe envelope/loaded identity without reading files or state."""
    if (not isinstance(recipe, dict) or recipe.get("format") != "morphbench-workspace"
            or recipe.get("version") != 1 or not isinstance(recipe.get("actions"), list)):
        raise ValueError(t("workspace.invalid", field="recipe"))
    geometry = any(str(action.get("method", "")).startswith("collider_")
                   or action.get("method") in ("ppb_to_collider", "ppb_from_collider", "ppb_link")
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
        names = ["view", "_placements", "_sliders", "_workspace_tabs"]
        if editors:
            names += ["rig", "_physics_workspace", "_ppb_workspace", "_ppb_binding"]
        owners = {name: getattr(origin, name) for name in names if hasattr(origin, name)}
        # Every editing owner must retain the same authoritative Config. A deep
        # copy of view/placements/rig must not silently fork its nested settings.
        self.candidate.__dict__.update(copy.deepcopy(owners, {id(origin.cfg): origin.cfg}))
        self._committed = False

    def commit(self):
        if self._committed:
            raise ValueError(t("workspace.invalid", field="edit"))
        # Replacing the mapping also preserves removal of optional owners; a plain
        # update would retain stale fields deleted from the candidate.
        state = self.candidate.__dict__
        self.candidate.__dict__ = {}
        self.candidate = None
        self._origin.__dict__ = state
        self._committed = True


def workspace_edit(method):
    """Publish direct edits only when their complete recovery recipe remains usable.

    A replay already snapshots all owners and checks its final state once. Direct
    facade calls stage the same editable owners, including linked PPB geometry.
    """
    @wraps(method)
    def guarded(self, *args, **kwargs):
        if getattr(self, "_workspace_editing", False):
            return method(self, *args, **kwargs)
        # Existing operations already validate atomically. Away from the recipe
        # boundary, at most seven source-number edits and one geometry action can
        # be added by a single call. Fitting stages its own arbitrary-size bundle.
        # Avoid copying whole rigs/source documents merely to check that count.
        if self._workspace_recipe_size() + 8 <= int(self.cfg["workspaceActionLimit"]):
            return method(self, *args, **kwargs)
        edit = self.edit_session(editors=True)
        candidate = edit.candidate
        candidate._workspace_editing = True
        result = method(candidate, *args, **kwargs)
        candidate._workspace_editing = False
        candidate._workspace_check_recipe()
        candidate.__dict__.pop("_workspace_editing", None)
        edit.commit()
        return result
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


def _ppb_value(value):
    value = _finite(value)
    if abs(value) > _PROVIDER_FLOAT_MAX or value != 0 and _float32(value) == 0:
        raise ValueError(t("ppbw.float"))
    return value


class _PpbDocument(PhysicsWorkspace):
    """Bind source IDs once. Staged edits share only the unchanged source and indices."""

    def _validate(self, document):
        source, fields, radii = super()._validate(document)
        for field in fields.values():
            _ppb_value(field["value"])
        capsules = source.get("capsules")
        if not isinstance(capsules, list):
            raise ValueError(t("physicsw.document"))
        groups = {group["id"] for group in source["groups"]}
        bindings = {}
        for cap in capsules:
            if (not isinstance(cap, dict) or not isinstance(cap.get("id"), str)
                    or cap["id"] in bindings or cap["id"] not in groups
                    or type(cap.get("geometry_supported")) is not bool
                    or not isinstance(cap.get("fields"), dict) or not isinstance(cap.get("geometry"), dict)):
                raise ValueError(t("physicsw.document"))
            active = cap["fields"].values()
            if any(not isinstance(key, str) or key not in fields
                   or fields[key].get("group") != cap["id"] or fields[key].get("active") is not True
                   for key in active):
                raise ValueError(t("physicsw.document"))
            geometry = cap["geometry"]
            if any(not isinstance(geometry.get(key), list) or len(geometry[key]) != 3 for key in ("p1", "p2")):
                raise ValueError(t("physicsw.document"))
            bindings[cap["id"]] = None
            if cap["geometry_supported"]:
                ids = (*geometry["p1"], *geometry["p2"], geometry.get("radius"), geometry.get("enabled"))
                if any(not isinstance(key, str) or key not in active for key in ids) or len(set(ids)) != 8:
                    raise ValueError(t("physicsw.document"))
                if cap.get("frame") == "body-local" and all(fields[key].get("editable") is not False for key in ids[:-1]):
                    bindings[cap["id"]] = ids[:-1]
        self._bindings = bindings
        return source, fields, radii

    def stage(self, edits):
        candidate = copy.copy(self)
        candidate._edits = self._edits.copy()
        for key, value in edits:
            candidate._edit(key, value)
        return candidate

    def state(self):
        result = super().state()
        for cap in result.get("capsules", ()):
            cap["transfer_supported"] = cap["geometry_supported"] and self._value(cap["geometry"]["radius"]) > 0
        return result

    def geometry(self, capsule_id):
        """Use only active, editable fields in the requested body-local frame."""
        ids = self._bindings.get(capsule_id) if self._document and isinstance(capsule_id, str) else None
        if ids is None:
            raise ValueError(t("ppbw.transfer"))
        values = [self._value(key) for key in ids]
        if values[-1] <= 0:
            raise ValueError(t("ppbw.transfer"))
        return ids, {"p1": values[:3], "p2": values[3:6], "radius": values[6]}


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
        for name in ("_physics_workspace", "_ppb_workspace"):
            owner = getattr(self, name, None)
            if owner is not None:
                count += owner.recipe_size()
        count += bool(getattr(self, "_ppb_binding", None))
        return count

    def _workspace_check_recipe(self):
        """Match the browser's final recipe budget, rather than just its input batch."""
        if self._workspace_recipe_size() > int(self.cfg["workspaceActionLimit"]):
            raise ValueError(t("workspace.invalid", field="actions"))

    def workspace_modes(self):
        """Modes offered by this release's browser navigation, in display order."""
        return list(WORKSPACE_ENABLED_MODES)

    def workspace_mode(self, mode="morphs"):
        mode = "morphs" if mode == "mesh" else mode
        if mode not in WORKSPACE_TABS:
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

    def _physics_owner(self):
        if not hasattr(self, "_physics_workspace"):
            self._physics_workspace = self._new_document(PhysicsWorkspace)
        return self._physics_workspace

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
        return self._physics_owner().replace(document)

    @workspace_edit
    def physics_set(self, field_id, value):
        return self._physics_owner().set(field_id, value)

    def physics_state(self):
        bindings = None if self.model is None else self.model.fsmp_bindings
        return dict(self._physics_owner().state(), previewWeight=getattr(self, "_physics_weight", 0.0),
                    nifFsmpBindings=None if bindings is None else list(bindings),
                    nifIdentity=self._physics_nif_identity())

    def physics_collision_meshes(self):
        """Find static file matches for explicit FSMP declarations in the current model."""
        state = self._physics_owner().state()
        if state["kind"] != "fsmp":
            return []
        result = []
        for group in state["groups"]:
            if "fsmpMesh" not in group:
                continue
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

    def physics_export(self):
        return self._physics_owner().export_text()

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

    def physics_envelopes(self):
        return self._physics_owner().envelopes(self.slots_anchors(), mesh_source=self.fsmp_mesh_source(),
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
            self._ppb_workspace = self._new_document(_PpbDocument)
        return self._ppb_workspace

    @workspace_edit
    def ppb_replace(self, document):
        if not isinstance(document, dict) or document.get("kind") != "ppb":
            raise ValueError(t("physicsw.document"))
        candidate = self._new_document(_PpbDocument)
        state = candidate.replace(document)
        self._ppb_workspace, self._ppb_binding = candidate, None
        return dict(state, binding=None)

    @workspace_edit
    def ppb_set(self, field_id, value):
        candidate = self._ppb_owner().stage([(field_id, _ppb_value(value))])
        return self._ppb_commit_source(candidate, {field_id})

    def _ppb_commit_source(self, candidate, changed_ids):
        """Publish source edits and their bound geometry together, after validation."""
        binding = getattr(self, "_ppb_binding", None)
        if binding:
            ids, _ = self._ppb_owner().geometry(binding["capsule"])
            if changed_ids.intersection(ids):
                _, changes = candidate.geometry(binding["capsule"])
                self._require_rig()
                rig = copy.deepcopy(self.rig)
                rig.set_capsule(binding["bone"], binding["index"], changes)
                self.rig = rig
        self._ppb_workspace = candidate
        return self.ppb_state()

    def ppb_state(self):
        return dict(self._ppb_owner().state(), binding=copy.deepcopy(getattr(self, "_ppb_binding", None)))

    def ppb_export(self):
        return self._ppb_owner().export_text()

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
                        _ppb_value(float(value))
            touched = set(changes)
        else:
            result = rig.translate(bone, index, delta)
            # Check before float32 rounding too: an underflow must not silently become zero.
            for value in delta:
                _ppb_value(float(value))
            previous = self.rig._editor_capsule(bone, index)
            offset = rig._editor_vector(delta, "delta")
            for endpoint in (previous.p1, previous.p2):
                for value, displacement in zip(endpoint, offset):
                    _ppb_value(float(value) + float(displacement))
            touched = {"p1", "p2"}
        values = [_ppb_value(value) for value in result["p1"] + result["p2"] + [result["radius"]]]
        if values[-1] <= 0:
            raise ValueError(t("ppbw.transfer"))
        parts = ("p1",) * 3 + ("p2",) * 3 + ("radius",)
        edits = ((key, value) for key, value, part in zip(ids, values, parts) if part in touched)
        owner = self._ppb_owner().stage(edits)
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
        state = self.collider_edit_state()
        matches = [cap for cap in state["capsules"] if cap["bone"] == bone and cap["index"] == index]
        if len(matches) != 1:
            raise ValueError(t("ppbw.transfer"))
        cap = matches[0]
        if cap["radius"] <= 0:
            raise ValueError(t("ppbw.transfer"))
        values = [_ppb_value(value) for value in cap["p1"] + cap["p2"] + [cap["radius"]]]
        owner = self._ppb_owner().stage(zip(ids, values))
        return self._ppb_commit_source(owner, set(ids))

    def workspace_replay(self, actions):
        """Bounded allowlist; numerical calls only, never arbitrary attribute access."""
        allowed = {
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
        if not isinstance(actions, list) or len(actions) > int(self.cfg["workspaceActionLimit"]):
            raise ValueError(t("workspace.invalid", field="actions"))
        for action in actions:
            if not isinstance(action, dict) or set(action) != {"method", "args"}:
                raise ValueError(t("workspace.invalid", field="action"))
            name, args = action["method"], action["args"]
            if not isinstance(name, str) or name not in allowed or not isinstance(args, list):
                raise ValueError(t("workspace.invalid", field="method"))
            lo, hi = allowed[name]
            if not lo <= len(args) <= hi:
                raise ValueError(t("workspace.invalid", field="arguments"))
        # Validate on the facade's isolated owners, then publish once. Owner
        # registration is shared with selection/export instead of a rollback tuple.
        edit = self.edit_session(editors=True)
        candidate = edit.candidate
        editing = getattr(self, "_workspace_editing", False)
        candidate._workspace_editing = True
        for action in actions:
            getattr(candidate, action["method"])(*action["args"])
        candidate._workspace_check_recipe()
        if editing:
            candidate._workspace_editing = editing
        else:
            candidate.__dict__.pop("_workspace_editing", None)
        edit.commit()
        return self.workspace_state()
