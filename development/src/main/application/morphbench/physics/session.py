"""Chains and lossless CBPC and FSMP workspace operations."""
from __future__ import annotations

from hashlib import sha256

import numpy as np

from .common.chains import find_chains
from .fsmp.reference import mesh_attachment, reference_source
from ..common.environment import _canonical
from ..common.frames import node_matrix
from ..common.numbers import finite_number as _finite
from ..common.i18n import t
from .workspace import PhysicsWorkspace
from ..workspace import workspace_edit


class PhysicsSession:
    # ---- chains for the swinging physics ----------------------------------------------
    def bone_counts(self, shapes=None) -> dict[str, dict[str, int]]:
        """How many vertices of which shapes each bone really holds - holds as the dominant
        one."""
        self._require()
        out: dict[str, dict[str, int]] = {}
        for name in (list(shapes) if shapes else self.model.shape_names()):
            shape = self.model.shape(name)
            dom = shape.dominant_bone()
            bones = list(shape.bones)
            counts = np.bincount(dom[dom >= 0], minlength=len(bones))
            for i, bone in enumerate(bones):
                n = int(counts[i])
                out.setdefault(bone, {})
                if n:
                    out[bone][name] = n
        if self.rig is not None:
            for bone in self.rig.matrices:
                out.setdefault(bone, {})
        return out

    def chains(self, engine: str | None = None, shapes=None) -> list[dict]:
        """Numbered chains of bones: per link, how many vertices of which shapes, where the
        chain breaks, whether it is fit to be swung at all, and which engine it is given to
        (`chainEngines`). `engine` keeps only the chains of that engine."""
        self._require()
        parents = self.rig.parents if self.rig is not None else None
        engines = dict(self.cfg.get("chainEngines") or {})
        min_vertices = int(self.cfg["boneMinVertices"])
        rows = [c.as_dict(min_vertices) for c in find_chains(self.bone_counts(shapes), parents, engines)]
        if engine:
            rows = [r for r in rows if r["engine"] == str(engine).lower()]
        return rows

    def skeleton_bones(self) -> list[str]:
        """The bones the skeleton has, when one is open, otherwise those the mesh is weighted
        to."""
        if self.rig is not None:
            return sorted(self.rig.matrices)
        self._require()
        return self.model.bone_names()

    def assign_chains(self, engines: dict | None = None) -> dict:
        """Which engine a chain is given to - for this run, on top of `chainEngines` from the
        settings: a substring of the root bone -> "smp" or "cbpc". What is named here is
        matched first, and the settings file is not touched. Returns the assignment in
        force."""
        if engines:
            merged = {}
            for needle, engine in engines.items():
                eng = str(engine).strip().lower()
                if eng not in ("smp", "cbpc"):
                    raise ValueError(t("core.badEngine", chain=needle, engine=engine))
                merged[str(needle)] = eng
            for needle, eng in (self.cfg.get("chainEngines") or {}).items():
                merged.setdefault(str(needle), eng)
            self.cfg.set("chainEngines", merged)
        return dict(self.cfg.get("chainEngines") or {})

    def chain_capsules(self, engine: str | None = None, percentile: float | None = None,
                       min_weight: float | None = None, shapes=None) -> list[dict]:
        """The chains (`chains`) with their anchor in the bone tree and a capsule over the
        skin of every link - in that bone's own frame, the way the settings of the swinging
        physics want them.

        A link of a chain usually has no body of its own in the skeleton, so its capsule is
        fitted to the link's `skin_points` the same way `fit` does it, and is applied nowhere:
        this is a measurement, not an edit of the skeleton. A link with no skin on it gets no
        capsule.
        """
        self._require()
        self._require_rig()
        pct = float(self.cfg["colliderFitPercentile"] if percentile is None else percentile)
        # The same shapes both for counting vertices and for the points: what a capsule is
        # fitted to is decided by which shapes are visible, exactly as in `fit`.
        shapes = list(shapes) if shapes else self.visible_shapes()
        out = []
        for row in self.chains(engine, shapes):
            links = []
            for link in row["links"]:
                pts = self.skin_points(link["bone"], min_weight, shapes)
                # On the node, not where a ragdoll body would stand: the swinging physics
                # hang their capsules on the bone itself.
                cap = self.rig.fit(link["bone"], pts, pct, self.rig.matrix(link["bone"]))
                links.append({**link, "points": int(pts.shape[0]),
                              "capsule": None if cap is None else cap.as_dict()})
            first = links[0]["bone"] if links else None
            out.append({**row, "parent": self.rig.parents.get(first) if first else None,
                        "links": links})
        return out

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

    def fsmp_mesh_source(self, reference=None):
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
                mount = mesh_attachment(node, model, names, self.rig, reference)
                if mount:
                    result[node.name]["attachment"] = mount
        return {"frames": result, "bindings": bindings, "sha256": model.source_sha256,
                "identity": self._physics_nif_identity()}

    def fsmp_reference_source(self):
        """Animation reference applied on a separate copy of the NIF hierarchy."""
        return reference_source(self.rig)

    def physics_envelopes(self, kind=None):
        kind = self.physics_kind() if kind is None else kind
        reference = self.fsmp_reference_source() if kind == "fsmp" else None
        return self._physics_owner(kind).envelopes(
            self.slots_anchors(), mesh_source=self.fsmp_mesh_source(reference) if kind == "fsmp" else None,
            reference=reference,
            weight=getattr(self, "_physics_weight", 0.0))

    def physics_evidence(self, *, runtime_evidence=None, runtime_stage=None, runtime_animation=None):
        """Export authoring inputs and optionally cite a separately captured runtime trace."""
        from .evidence import report
        state = self.physics_state()
        return report(self.model, self.morph_set, self.rig, self.sliders(),
                      set(self.visible_shapes()) if self.model is not None else set(), state,
                      self.physics_export() if state["document"] is not None else None,
                      self.physics_envelopes(), runtime_evidence=runtime_evidence,
                      runtime_stage=runtime_stage, runtime_animation=runtime_animation)
