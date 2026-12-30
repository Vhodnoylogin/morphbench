"""Shared facade for the CLI, browser, add-ons and rasteriser.

The browser mirrors public method names. Keep JSON keys stable across locales
and return bulk geometry as NumPy arrays. Presenters turn numeric view state
into pixels and controls. Mesh and skeleton edits always go to new files.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path

import numpy as np

from .common.bounds import box_dict
from .common.catalog import Catalog, resolve_morph_source
from .common.environment import Environment, file_exists
from .common.i18n import t
from .common.model import BodyModel, vertex_normals
from .common.nif_source import NifSource
from .config import Config
from .gui.session import ViewSession
from .gui.view import ViewState
from .morphs import MorphSet, _unordered_names
from .morphs.analysis import Analyzer
from .morphs.session import MorphSession
from .physics.havok import ColliderSet
from .physics.havok.session import HavokSession
from .physics.session import PhysicsSession
from .plugins.session import AddonSessionMixin
from .slots import Placements, SlotSession
from .workspace import WorkspaceMixin


class MorphBench(WorkspaceMixin, MorphSession, PhysicsSession, HavokSession,
                 AddonSessionMixin, SlotSession, ViewSession):
    """The open pair - a mesh and its morphs - and everything that can be done with it."""

    def __init__(self, config: Config | None = None):
        self.cfg = config or Config()
        self.model: BodyModel | None = None
        self.rig: ColliderSet | None = None
        self._explicit_skeleton = False
        self.morph_set: MorphSet | None = None
        self._morph_source: str | None = None
        self.analyzer: Analyzer | None = None
        self.view = ViewState(self.cfg)
        self.env = Environment(self.cfg)
        self._sliders: dict[str, float] = {}
        self._catalogs: dict[tuple[str, bool], Catalog] = {}
        self._placements = Placements(self.cfg)

    # ---- the environment, and browsing for meshes -------------------------------------
    def environment(self) -> dict:
        """Whether we are under MO2, which games are installed, and the default root to
        browse from."""
        return self.env.describe()

    def _catalog_root(self, root) -> Path:
        if root is None:
            root = self.env.data_root()
            if root is None:
                raise ValueError(t("catalog.rootNotSet"))
        root = Path(os.path.normpath(os.path.abspath(str(root))))
        if not self.env.allows(root):
            raise PermissionError(t("core.outsideData", data=self.env.data_root()))
        return root

    @staticmethod
    def _catalog_key(root, with_morphs):
        return os.path.normcase(str(root)), bool(with_morphs)

    def _catalog(self, root, with_morphs, rescan=False) -> Catalog:
        root = self._catalog_root(root)
        key = self._catalog_key(root, with_morphs)
        cat = self._catalogs.get(key)
        if cat is None or rescan:
            cat = Catalog(root, self.cfg["catalogSubdirs"], with_morphs, environment=self.env)
            self._catalogs[key] = cat
        return cat

    def catalog(self, root=None, with_morphs: bool = True, rescan: bool = False) -> list[dict]:
        """Return a detached listing. The default root under MO2 is the game's Data folder."""
        return self._catalog(root, with_morphs, rescan).as_dicts()

    def catalog_count(self, root=None, with_morphs: bool = True, *, rescan: bool = False) -> int:
        """Count the same entries without building a JSON record for each mesh."""
        return len(self._catalog(root, with_morphs, rescan))

    def open_entry(self, key, root=None, with_morphs: bool = True, *, exact: bool = False) -> dict:
        """Open by row number or path. Use exact=True for a previously selected name."""
        entry = self._catalog(root, with_morphs).get(key, exact=exact)
        summary = self.open(entry.nif)
        summary["entry"] = entry.name          # which entry of the listing was opened
        summary["root"] = str(entry.root)
        return summary

    def preview_entry(self, key, root=None, with_morphs: bool = True) -> MorphBench:
        """Read an independent scene. Borrow only a known exact name, never cached mesh data."""
        preview = MorphBench(self.cfg)
        root = preview._catalog_root(root)
        catalog = self._catalogs.get(self._catalog_key(root, with_morphs))
        if isinstance(key, str) and catalog is not None:
            try:
                entry = catalog.get(key, exact=True)
            except KeyError:
                pass
            else:
                if all(preview.env.allows(path) and file_exists(path)
                       for path in (entry.nif, entry.tri) if path is not None):
                    preview.open(entry.nif)
                    return preview
        preview.open_entry(key, root, with_morphs, exact=True)
        return preview

    # ---- opening ----------------------------------------------------------------------
    def open(self, nif, tri=None, skeleton=None) -> dict:
        """Open a mesh and, if there are any, the morph file and the skeleton beside it.

        With no path given, prefer the BODYTRI declared under a meshes tree. A sibling
        file is an inspection fallback when there is no usable layout or no declaration.
        The skeleton is named by `skeletonFile` in the
        settings, taken from that same folder: for character bodies it lies right there, so the
        collision capsules open together with the body. An empty string instead of a path means
        do not look.
        """
        # Read everything before publishing any of it. A malformed TRI or an unreadable
        # skeleton must leave the previous model, edits, sliders and view usable.
        source = NifSource(nif)
        model = BodyModel.from_nif(source, self.cfg)
        path = source.path
        standalone = not model.vertex_count
        morph_source = "explicit" if tri else "none"
        if tri is None and not standalone:
            tri, morph_source = resolve_morph_source(path, model.body_tri_bindings, self.env.allows)
        morph_set = MorphSet.from_file(tri, self.cfg, model=model) if tri else None
        explicit_skeleton = bool(skeleton)
        if skeleton is None:
            # A node/collision-only NIF is itself the selected skeleton. Guessing its
            # sibling skeleton.nif opens the wrong variant (or no rig for female rigs).
            skeleton = path if standalone else self._skeleton_beside(path)
        rig = None
        if skeleton:
            rig = ColliderSet.from_nif(source if Path(skeleton) == path else skeleton, self.cfg)
        if (standalone and rig is not None and skeleton == path
                and not (rig.bodies or rig.bumper or rig.unsupported or len(rig.matrices) > 1)):
            rig = None                       # a valid root-only NIF, without a skeleton
        return self._attach(model, morph_set, rig, morph_source=morph_source,
                            explicit_skeleton=explicit_skeleton, standalone=standalone)

    def _skeleton_beside(self, nif: Path) -> Path | None:
        """The skeleton file in the mesh's folder, matched with no regard to case; None when
        it is not there."""
        want = str(self.cfg["skeletonFile"] or "").lower()
        if not want:
            return None
        try:
            for name in os.listdir(nif.parent):
                if name.lower() == want:
                    return nif.parent / name
        except OSError:
            pass
        return None

    def attach(self, model: BodyModel, morph_set: MorphSet | None = None,
               rig: ColliderSet | None = None) -> dict:
        """Open objects already built instead of files: this is how the tests put a tiny body
        together in memory and ask the facade about it exactly as about a real one."""
        return self._attach(model, morph_set, rig)

    def _attach(self, model: BodyModel, morph_set: MorphSet | None, rig: ColliderSet | None, *,
                morph_source: str | None = None, explicit_skeleton=False, standalone=False) -> dict:
        """Publish a complete model and its initial view in one edit."""
        edit = self.edit_session()
        candidate = edit.candidate
        candidate.model, candidate.rig, candidate.morph_set = model, rig, morph_set
        candidate._morph_source = morph_source
        candidate._explicit_skeleton = explicit_skeleton
        candidate.analyzer = candidate._analyzer() if morph_set is not None else None
        candidate._sliders = {}
        candidate.view.focus_all()
        if standalone:
            candidate.view = ViewState(self.cfg)
            candidate._placements = Placements(self.cfg)
            candidate._workspace_tabs = {}
            candidate.workspace_mode("colliders" if rig is not None else "morphs")
        summary = candidate.summary()
        candidate._ppb_binding = None
        edit.commit()
        return summary

    def _analyzer(self) -> Analyzer:
        """The analyser gets every threshold from the settings: the single place they are
        written down."""
        cfg = self.cfg
        return Analyzer(self.model, self.morph_set,
                        contact_radius=float(cfg["contactRadius"]),
                        min_contact=float(cfg["minContact"]),
                        strain_threshold=float(cfg["strainThreshold"]),
                        bone_share_min=float(cfg["boneShareMin"]),
                        left_behind_min=float(cfg["leftBehindMin"]),
                        bone_min_vertices=int(cfg["boneMinVertices"]))

    def base_shape(self) -> str:
        """Name of the base shape - the skin the outer layers follow - from the settings."""
        return str(self.cfg["baseShape"])

    def is_open(self) -> bool:
        return self.model is not None

    def _require(self) -> None:
        if self.model is None:
            raise RuntimeError(t("core.noMeshOpen"))

    def _require_morphs(self) -> None:
        self._require()
        if self.morph_set is None:
            raise RuntimeError(t("core.noMorphFile"))

    def summary(self) -> dict:
        self._require()
        bounds = self.model.bounds()
        return {
            "nif": str(self.model.path),
            "tri": str(self.morph_set.path) if self.morph_set else None,
            "triKind": self.morph_set.kind if self.morph_set else None,
            "shapes": len(self.model.shapes),
            "vertices": self.model.vertex_count,
            "bones": (len(self.model.bone_names()) if self.model.vertex_count
                      else len(self.rig.matrices) if self.rig else 0),
            "morphs": len(_unordered_names(self.morph_set)) if self.morph_set else 0,
            "skeleton": str(self.rig.path) if self.rig else None,
            "colliders": self.rig.capsule_count() if self.rig else 0,
            "ragdoll": self.ragdoll(),
            "bounds": box_dict(bounds),
        }

    def morph_binding(self) -> dict:
        """Diagnose the loaded TRI association without changing the summary contract."""
        self._require()
        bindings = self.model.body_tri_bindings
        return {"status": self._morph_source, "bodyTri": list(bindings) if bindings is not None else None,
                "nifSha256": self.model.source_sha256,
                "triSha256": self.morph_set.source_sha256 if self.morph_set else None}

    # ---- questions about the mesh -----------------------------------------------------
    def shapes(self) -> list[dict]:
        self._require()
        out = []
        for name in self.model.shape_names():
            s = self.model.shape(name)
            bounds = s.bounds()
            out.append({"name": name, "vertices": s.vertex_count,
                        "triangles": s.triangle_count, "bones": len(s.bones),
                        "morphs": len(self.morph_set.by_shape.get(name, {}))
                        if self.morph_set else 0,
                        "bounds": box_dict(bounds)})
        return out

    def bones(self, shape: str | None = None, needle: str | None = None) -> list[dict]:
        self._require()
        names = [shape] if shape else self.model.shape_names()
        acc: dict[str, int] = {}
        for n in names:
            for b in self.model.shape(n).bones.values():
                if needle and needle.lower() not in b.name.lower():
                    continue
                acc[b.name] = acc.get(b.name, 0) + b.vertex_count
        return [{"bone": k, "vertices": v}
                for k, v in sorted(acc.items(), key=lambda kv: -kv[1])]

    def shape_bone_names(self, shape: str) -> list[str]:
        """Bone names of a shape, in the order the `bone` key numbers them."""
        self._require()
        return self.model.shape(shape).bone_order()

    # ---- geometry for the presenters --------------------------------------------------
    def skin_vertices(self, shape_name: str) -> np.ndarray:
        """Morphed vertices in skeleton rest space for fitting and physics display."""
        vertices = self.deformed(shape_name)
        if self.rig is None:
            return vertices
        return self.model.shape(shape_name).posed(vertices, self.rig.matrices)

    def display_vertices(self, shape_name: str) -> np.ndarray:
        if self.workspace_state()["mode"] in ("colliders", "physics"):
            return self.skin_vertices(shape_name)
        return self.deformed(shape_name)

    def deformed(self, shape_name: str) -> np.ndarray:
        """The vertices of a shape with the slider values applied."""
        self._require()
        return self._deformed(shape_name, self._sliders)

    def _deformed(self, shape_name: str, sliders: dict[str, float]) -> np.ndarray:
        verts = self.model.shape(shape_name).verts
        if not sliders or self.morph_set is None:
            return verts
        out = verts.copy()
        for name, amount in sliders.items():
            m = self.morph_set.get(shape_name, name)
            if m is not None:
                m.accumulate(out, amount)
        return out

    def visible_shapes(self) -> list[str]:
        self._require()
        return [name for name in self.model.shape_names() if self._inspection_exclusion(name) is None]

    def respect_file_visibility(self, on: bool = True, show_hidden: bool = False) -> dict:
        """Filter inspection by complete static NIF visibility; never infer runtime visibility.

        Viewer show/hide selections remain independent. Unknown file ancestry is excluded
        while this policy is enabled, including when known hidden shapes are shown explicitly.
        """
        if type(on) is not bool or type(show_hidden) is not bool:
            raise ValueError(t("visibility.policyInvalid"))
        self.view.respect_file_visibility, self.view.show_file_hidden = on, show_hidden
        return self.view_state()

    def _inspection_exclusion(self, name):
        if not self.view.is_visible(name):
            return "viewer-hidden"
        if not self.view.respect_file_visibility:
            return None
        metadata = self.model.shape(name).file_visibility
        if metadata.get("complete") is not True or metadata.get("state") not in ("visible", "hidden"):
            return "file-unknown"
        if metadata["state"] == "hidden" and not self.view.show_file_hidden:
            return "file-hidden"
        return None

    def file_visibility(self) -> dict:
        """Copied native metadata plus independent viewer selection and inspection inclusion."""
        rows = []
        counts = {"visible": 0, "hidden": 0, "unknown": 0, "viewerVisible": 0, "inspectionVisible": 0}
        for name in self.model.shape_names() if self.model is not None else []:
            row = copy.deepcopy(self.model.shape(name).file_visibility)
            exclusion = self._inspection_exclusion(name)
            row.update({"name": name, "viewerVisible": self.view.is_visible(name),
                        "inspectionVisible": exclusion is None, "exclusion": exclusion})
            counts[row["state"]] += 1
            counts["viewerVisible"] += int(row["viewerVisible"])
            counts["inspectionVisible"] += int(row["inspectionVisible"])
            rows.append(row)
        return {"source": str(self.model.path) if self.model is not None else None,
                "scope": "nif-file", "runtimeEvaluated": False,
                "respectFileVisibility": self.view.respect_file_visibility,
                "showFileHidden": self.view.show_file_hidden,
                "complete": self.model is not None and all(row["complete"] for row in rows),
                "counts": counts, "shapes": rows}

    def vertex_normals(self, shape_name: str) -> np.ndarray:
        """Vertex normals of a shape with the sliders applied - for smooth shading."""
        self._require()
        return vertex_normals(self.display_vertices(shape_name), self.model.shape(shape_name).tris)

    def framing(self) -> tuple[np.ndarray, float]:
        """The centre and half-span of the frame: the extent of the visible shapes with the
        sliders applied, along the axes of the camera, then the aim and the pan. The core
        works it out; the presenters only place the camera by it, and that is how zooming at a
        point knows which frame was on the screen."""
        if self._placements.mode != "slots" and self.rig is None:
            self._require()
        chunks = [] if self.model is None else [self.display_vertices(n) for n in self.visible_shapes()
                  if self.model.shape(n).triangle_count]
        if self._placements.mode == "slots":
            chunks.extend(np.asarray(mesh["vertices"], dtype=np.float32) for mesh in self.slots_meshes())
        if self.rig is not None and (self.view.colliders or not chunks):
            if chunks:
                vertices, _ = self.collider_mesh()
                if len(vertices):
                    chunks.append(vertices)
            else:
                chunks.extend(piece["verts"] for piece in self.collider_meshes()
                              if len(piece["verts"]))
        if (not chunks and self._placements.mode != "slots"
                and self.rig is not None and self.rig.matrices):
            chunks.append(np.asarray([matrix[:3, 3] for matrix in self.rig.matrices.values()],
                                     dtype=np.float32))
        if not chunks:
            raise RuntimeError(t("core.allHidden"))
        verts = np.vstack(chunks)
        basis = self.view.basis()
        whole = 0.5 * (verts.min(axis=0) + verts.max(axis=0))
        half = float(np.abs(((verts - whole) @ basis.T)[:, :2]).max())
        return self.view.framing(whole, half)
