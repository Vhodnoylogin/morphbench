"""Skeleton, rigid bodies, fitting, NIF writes and PPB capsule edits."""
from __future__ import annotations

import copy

import numpy as np

from . import CapsuleIndexError, ColliderSet
from ...common.i18n import t
from .ragdoll import RagdollMap
from ...workspace import workspace_edit
from .ppb import PpbDocument, ppb_value


class HavokSession:
    # ---- colliders --------------------------------------------------------------------
    def open_skeleton(self, path) -> dict:
        """Open a skeleton and read the physical bodies in it.

        The skeleton is a file apart from the mesh, and it opens apart from it: the capsules
        can be looked at with no body at all. The body is needed only by the fitting, and that
        takes it itself. Opening a mesh picks up the skeleton beside it on its own
        (`skeletonFile` of the settings, in the same folder); this method is for when it lies
        somewhere else.
        """
        candidate = ColliderSet.from_nif(path, self.cfg)
        summary = candidate.summary()
        self.rig = candidate
        self._explicit_skeleton = True
        self._ppb_binding = None
        return summary

    def skeleton_pose(self, edits=()):
        """Preview a standalone NIF copy from its file pose, without moving any HKX body."""
        from ...common.skeleton import SkeletonPose
        self._require_rig()
        if self.rig.changed_bodies():
            raise ValueError(t("nodes.pending"))
        return SkeletonPose(self.rig, edits)

    def skeleton_plan(self, recipe):
        """Bind a batch of node edits to the exact NIF used to select its block IDs."""
        self._require_rig()
        if (not isinstance(recipe, dict) or recipe.keys() != {"sourceSha256", "edits"}
                or recipe["sourceSha256"] != self.rig.source_sha256):
            raise ValueError(t("workspace.stale"))
        return self.skeleton_pose(recipe["edits"])

    def explicit_skeleton(self) -> str | None:
        """The skeleton path requested by the caller, excluding automatic model matches."""
        return str(self.rig.path) if self._explicit_skeleton and self.rig is not None else None

    def open_ragdoll(self, path) -> dict:
        """Take the ragdoll of the open skeleton from a skeleton.hkx named outright.

        A body stands where the game stands it - on a bone of the ragdoll, written in
        skeleton.hkx - and opening a skeleton reads the .hkx of the same name beside it on its
        own. This is for when it lies elsewhere: a skeleton.nif of one mod whose skeleton.hkx
        comes from another. A file named outright and not readable is a refusal, not a note:
        it was asked for.
        """
        self._require_rig()
        state = self.rig.set_ragdoll(RagdollMap.from_hkx(path, self.cfg))
        self.rig.hkx_override = str(path)
        return state

    def ragdoll(self) -> dict | None:
        """Where the bodies were stood: on the ragdoll of which skeleton.hkx, or on their
        nodes and why (`ColliderSet.ragdoll_state`). None with no skeleton open."""
        return dict(self.rig.ragdoll_state) if self.rig is not None else None

    def has_skeleton(self) -> bool:
        return self.rig is not None

    def _require_rig(self) -> None:
        if self.rig is None:
            raise RuntimeError(t("core.noSkeletonOpen"))

    def _segments(self, segments: int | None) -> int:
        return int(self.cfg["colliderSegments"] if segments is None else segments)

    def collider_bones(self, needle: str | None = None) -> list[str]:
        """The bones carrying a physical body; with a substring, only the matching ones."""
        self._require_rig()
        return self.rig.find(needle) if needle else self.rig.bone_names()

    def colliders(self, needle: str | None = None) -> list[dict]:
        """The capsules as numbers: where they stand in world coordinates, of what kind, what
        they are to the engine, and how far the game stands the body from its node
        (`ragdoll`: the turn and the shift; None when no ragdoll bone is known)."""
        self._require_rig()
        out = []
        for bone in self.collider_bones(needle):
            body = self.rig.body(bone)
            frame = self.rig.projection_frame(bone)
            caps = [] if frame is None else [c.transformed(frame) for c in body.capsules]
            out.append({"bone": bone, "kind": body.kind, "physics": body.physics,
                        "ragdoll": self.rig.departure(bone),
                        "capsules": [c.as_dict() for c in caps]})
            if frame is None:
                out[-1]["frame"] = "unavailable"
        return out

    def collider_local(self, needle: str | None = None) -> list[dict]:
        """The same capsules in their own body's frame - the way they lie in the file. That is
        the form the settings files of other programs expect; folding such rows into a file is
        a presenter's job."""
        self._require_rig()
        return self.rig.local_capsules(self.collider_bones(needle))

    def visible_collider_bones(self, needle: str | None = None) -> list[str]:
        """Bones with a body whose vertices are in at least one visible shape of the mesh.

        A capsule hangs on a bone, not on a shape, but it is looked at together with the skin:
        hide the head and the head's capsule is not wanted, hide everything and none of them
        are. With no mesh open, or with `collidersFollowParts` off, every bone is returned.
        """
        bones = self.collider_bones(needle)
        if (self.model is None or not self.model.vertex_count
                or not bool(self.cfg["collidersFollowParts"])):
            return bones
        held: set[str] = set()
        for name in self.visible_shapes():
            held.update(self.held_bones(name))
        return [b for b in bones if b in held]

    def held_bones(self, shape_name: str) -> list[str]:
        """Bones for which this shape is the dominant one on `boneMinVertices` vertices at
        least."""
        self._require()
        return self.model.shape(shape_name).held_bones(int(self.cfg["boneMinVertices"]))

    def collider_meshes(self, needle: str | None = None, segments: int | None = None) -> list[dict]:
        """Capsule triangles bone by bone: the name of the bone, its vertices, its triangles -
        for a layer that hides and shows them along with the shapes of the mesh, without
        asking the core all over again."""
        self._require_rig()
        seg = self._segments(segments)
        return [{"bone": bone, "verts": verts, "tris": tris}
                for bone in self.collider_bones(needle)
                for verts, tris in [self.rig.mesh([bone], seg)] if tris.shape[0]]

    def collider_mesh(self, needle: str | None = None, segments: int | None = None):
        """Triangles of the bodies' capsules for the presenter - in the same coordinates as
        the body; only the bones whose vertices are visible (`visible_collider_bones`)."""
        self._require_rig()
        return self.rig.mesh(self.visible_collider_bones(needle), self._segments(segments))

    def bumper_mesh(self, segments: int | None = None):
        """Triangles of the movement cylinder - on their own: a presenter puts it in only when
        asked, because it is four times the size of any part of the body."""
        self._require_rig()
        return self.rig.bumper_mesh(self._segments(segments))

    def show_colliders(self, on: bool = True, bumper: bool | None = None) -> dict:
        """Turn the layer of capsules on over the body. The state is numbers; the drawing is
        the presenter's."""
        return self.view.show_colliders(on, bumper)

    def skin_points(self, bone: str, min_weight: float | None = None,
                    shapes=None, dominant: bool = True) -> np.ndarray:
        """The skin vertices this bone holds - with the sliders applied.

        Only the shapes of the mesh that are visible right now are taken: a capsule has to be
        fitted to what is on show. Hide the fur and you fit to the skin; show it and you fit
        to the silhouette it makes. Who owns a vertex is decided by the shape
        (`Shape.owned_vertices`): by default it goes to the bone holding it hardest, or else
        chains - a tail, fingers - bleed onto the neighbouring links.
        """
        return self._skin_points([bone], min_weight, shapes, dominant)

    def _skin_points(self, bones, min_weight, shapes, dominant):
        """Evaluate each shape once per query, preserving bone then shape order."""
        self._require()
        thr = float(self.cfg["colliderMinWeight"] if min_weight is None else min_weight)
        names = list(shapes) if shapes else self.visible_shapes()
        vertices, chunks = {}, []
        for bone in bones:
            for name in names:
                idx = self.model.shape(name).owned_vertices(bone, thr, dominant)
                if idx.size:
                    if name not in vertices:
                        vertices[name] = self.skin_vertices(name)
                    chunks.append(vertices[name][idx])
        return np.vstack(chunks) if chunks else np.zeros((0, 3), dtype=np.float32)

    def covered_skin_points(self, bone: str, min_weight: float | None = None,
                            shapes=None) -> np.ndarray:
        """The skin this bone's body answers for - together with the bones that have no body
        of their own.

        There are fewer bodies than bones: fingers, twist bones and the pelvis have none, and
        their skin has to be covered by the nearest body up the tree. Asking about one bone is
        not enough - the foot would then be fitted without the toes, and the pelvis without
        the buttocks.
        """
        self._require_rig()
        return self._skin_points(self.rig.covered_bones(bone), min_weight, shapes, True)

    def collider_clearance(self, needle: str | None = None,
                           min_weight: float | None = None) -> list[dict]:
        """How far the capsules and the skin part company at the current slider values.

        `worst` is the furthest point of skin outside the capsule: a hand goes through there
        touching nothing. `outside` is the share of the skin left outside.
        """
        self._require()
        self._require_rig()
        out = []
        for bone in self.collider_bones(needle):
            pts = self.covered_skin_points(bone, min_weight)
            if pts.shape[0]:
                out.append(self.rig.clearance(bone, pts))
        return out

    def collider_fit(self, needle: str | None = None, percentile: float | None = None,
                     min_weight: float | None = None, apply: bool = True,
                     bundle: int = 1, split: str | None = None) -> list[dict]:
        """Fit the capsules to the skin at the current slider values.

        This is why the workbench touches colliders at all: we deform the body ourselves and
        know every vertex, so the fit can be worked out exactly and in advance instead of
        being guessed at in the game. `apply=False` only shows "was - now" and changes
        nothing.
        """
        self._require()
        self._require_rig()
        pct = float(self.cfg["colliderFitPercentile"] if percentile is None else percentile)
        count = max(1, int(bundle))
        method = str(split or self.cfg["bundleSplit"])
        min_points = int(self.cfg["bundleMinPoints"])
        # A later body's fit can fail after earlier bodies have been accepted.
        # Keep the live rig and its PPB binding together until the entire fit succeeds.
        rig = copy.deepcopy(self.rig) if apply else self.rig
        out = []
        for bone in self.collider_bones(needle):
            pts = self.covered_skin_points(bone, min_weight)
            if count == 1:
                one = rig.fit(bone, pts, pct)
                fitted = [] if one is None else [one]
            else:
                fitted = rig.fit_bundle(bone, pts, count, method, pct, min_points)
            row = {"bone": bone, "points": int(pts.shape[0]), "fitted": bool(fitted),
                   "requestedCount": count, "count": len(fitted), "clearance": None}
            if fitted:
                before = rig.body(bone).capsules
                row.update(was=before[0].as_dict(), wasCount=len(before),
                           now=fitted[0].as_dict(), capsules=[c.as_dict() for c in fitted],
                           clearance=rig.clearance(bone, pts, capsules=fitted))
                if apply:
                    rig.apply_fit(bone, fitted)
            out.append(row)
        if apply:
            candidate = copy.copy(self)
            candidate.rig, candidate._ppb_binding = rig, None
            candidate._workspace_check_recipe()
            self.rig = rig
            self._ppb_binding = None
        return out

    def collider_edit_state(self) -> dict:
        """Manual editor state in body-local coordinates and game units, with full precision."""
        if self.rig is None:
            return {"available": False, "source": None, "frame": "body-local", "units": "game",
                    "selected": None, "capsules": [], "bodies": [], "changed": []}
        return self.rig.edit_state()

    def collider_editor_payload(self) -> dict:
        """The editable capsules plus distinct body and node world matrices for consumers."""
        if self.rig is None:
            return {**self.collider_edit_state(), "bodyMatrices": {}, "nodeMatrices": {}}
        return self.rig.editor_payload()

    def collider_select(self, bone: str | None, index: int = 0) -> dict:
        self._require_rig()
        return self.rig.select(bone, index)

    @workspace_edit
    def collider_set(self, bone: str, index: int = 0, changes: dict | None = None,
                     p1=None, p2=None, radius: float | None = None) -> dict:
        """Atomically edit endpoints/radius in the body's frame; keyword fields remain valid."""
        self._require_rig()
        if changes is not None and type(changes) is not dict:
            raise ValueError(t("colliderEditor.changes"))
        values = dict(changes or {})
        if p1 is not None:
            values["p1"] = p1
        if p2 is not None:
            values["p2"] = p2
        if radius is not None:
            values["radius"] = radius
        if self._ppb_target(bone, index):
            return self._ppb_edit_collider(bone, index, changes=values)
        return self.rig.set_capsule(bone, index, values)

    @workspace_edit
    def collider_translate(self, bone: str, index: int, delta) -> dict:
        """Translate both endpoints by one body-local displacement."""
        self._require_rig()
        if self._ppb_target(bone, index):
            return self._ppb_edit_collider(bone, index, delta=delta)
        return self.rig.translate(bone, index, delta)

    @workspace_edit
    def collider_add(self, bone: str, p1, p2, radius: float) -> dict:
        """Add a capsule to an existing supported body, with explicit local geometry."""
        self._require_rig()
        result = self.rig.add_capsule(bone, p1, p2, radius)
        self._ppb_binding = None
        return result

    @workspace_edit
    def collider_remove(self, bone: str, index: int = 0) -> dict:
        """Remove a bundle member while retaining at least one shape on the body."""
        self._require_rig()
        result = self.rig.remove_capsule(bone, index)
        self._ppb_binding = None
        return result

    @workspace_edit
    def collider_reset(self) -> dict:
        """Discard edits and fitting since this skeleton was loaded."""
        self._require_rig()
        result = self.rig.reset()
        self._ppb_binding = None
        return result

    def collider_save(self, path) -> str:
        """Write the capsules as they stand into a new skeleton file.

        Always a NEW file: the skeleton we read belongs to someone else's mod, and editing it
        in place is not allowed. Edits travel as an add-on mod of their own.
        """
        self._require_rig()
        return str(self.rig.save_as(path, self.cfg))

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

    def ppb_plan(self, *, bone, index, files=None, context=None, scope=None, activate=False,
                 tilt=0, discover=False, observations=None, actor=None):
        """Preview one PPB 3 target, or prepare replacement files without writing them."""
        from .ppb_workbench import workbench

        return workbench(self, bone=bone, index=index, files=files, context=context, scope=scope,
                         activate=activate, tilt=tilt, discover=discover, observations=observations,
                         actor=actor)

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
