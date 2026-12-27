"""Pack the facade's scene into one payload for disk or loopback viewing.

The rasteriser and browser share view state, targets, lights and collision
geometry. Pack typed arrays little-endian, retain exact offsets when int16
loses precision, and store strain sparsely. PageAssets links or inlines the
same scripts. Only the server can offer another mesh under the browse root.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

from ..config import DEFAULTS
from ..common.i18n import language, section, t

from .assets import PageAssets


class WebPage:
    """The page on top of the facade: the numbers of the core packed into one file.

    Without a server the page is self-contained and opens from disk. From a server
    (`server=True`) it gets the list of meshes `catalog` as well (as `bench.catalog` gives
    it), the environment `environment`, the browse root `root`, the "meshes without morphs
    too" flag and the text of the last request's refusal: that is enough for the panel to
    offer a choice of model as a link to the same server. The mesh need not even be open -
    then the page shows an empty canvas and the list.
    """

    def __init__(self, bench, server: bool = False, catalog=None, environment=None,
                 root=None, with_morphs: bool = True, error: str | None = None):
        self.bench = bench
        self.cfg = bench.cfg
        self.server = bool(server)
        self.catalog = list(catalog or [])
        self.environment = dict(environment or {})
        self.root = None if root is None else str(root)
        self.with_morphs = bool(with_morphs)
        self.error = None if error is None else str(error)
        self.assets = PageAssets()

    # ---- packing the arrays -----------------------------------------------------------
    @staticmethod
    def _b64(arr, dtype) -> str:
        """The bytes of an array in base64; byte order little-endian, as JS reads them."""
        return base64.b64encode(np.ascontiguousarray(arr, dtype=dtype)).decode("ascii")

    @classmethod
    def _indices(cls, indices, vertex_count: int, key: str = "indices") -> dict:
        """Choose the index width and its wire label together, even for sparse subsets."""
        kind, dtype = ("u16", "<u2") if vertex_count < 65536 else ("u32", "<u4")
        return {"indexType": kind, key: cls._b64(indices, dtype)}

    # ---- parts of the mesh ------------------------------------------------------------
    def _shape(self, name: str) -> dict:
        """One part: vertices, triangles, the key of the leading bone and the bone names."""
        shape = self.bench.model.shape(name)
        count = shape.vertex_count
        pose = shape.pose_map(self.bench.rig.matrices) if self.bench.rig is not None else None
        return {
            **({"restPose": self._b64(pose, "<f4")} if pose is not None else {}),
            "name": name,
            "vertexCount": count,
            "addonFrame": self.bench.addon_geometry_frame(name),
            "vertices": self._b64(shape.verts, "<f4"),
            **self._indices(shape.tris, count, "triangles"),
            "boneKey": self._b64(self.bench.bone_key(name), "<i2"),
            "boneNames": self.bench.shape_bone_names(name),
            # Bones with weights that are not empty - the core decides by them whose capsule
            # is shown together with the part (visible_collider_bones); boneNames may carry
            # empty ones as well.
            "heldBones": self.bench.held_bones(name),
        }

    # ---- collision capsules -----------------------------------------------------------
    @classmethod
    def _chunk(cls, verts, tris) -> dict | None:
        """A piece of geometry without bones or morphs - in the same shape as a part of the
        mesh: `<f4` vertices, the type of the number and the triangles. An empty piece is
        None: there is nothing to draw."""
        tris = np.asarray(tris)
        if tris.shape[0] == 0:
            return None
        verts = np.asarray(verts, dtype=np.float32).reshape(-1, 3)
        count = int(verts.shape[0])
        return {"vertexCount": count,
                "vertices": cls._b64(verts, "<f4"),
                **cls._indices(tris, count, "triangles")}

    def _colliders(self) -> dict | None:
        """The capsules of the bodies in pieces by bone (the facade's `collider_meshes`) and
        the bumper apart, in world coordinates. By bone - so that the page hides a capsule
        together with a part of the mesh without asking the core. Without a skeleton - None:
        the section on the panel is not built at all."""
        bench = self.bench
        if not bench.has_skeleton():
            return None
        bodies = []
        for piece in bench.collider_meshes():
            chunk = self._chunk(piece["verts"], piece["tris"])
            if chunk is not None:
                bodies.append({"bone": piece["bone"], **chunk})
        return {"bodies": bodies, "bumper": self._chunk(*bench.bumper_mesh())}

    # ---- morphs -----------------------------------------------------------------------
    def _deltas(self, shape_name: str, morph: str, vertex_count: int) -> dict | None:
        """Keep compact integer offsets when their browser round trip is exact."""
        raw = self.bench.morph_deltas(shape_name, morph)
        if raw is None:
            return None
        keep = raw["indices"] < vertex_count
        idx = raw["indices"][keep]
        off = np.asarray(raw["offsets"][keep], dtype=np.float32).reshape(-1, 3)
        if idx.size == 0:
            return None
        top = float(np.abs(off).max())
        if top <= 0.0:
            return None
        ideal_scale = top / 32767.0
        scale = float(np.float32(ideal_scale)) or ideal_scale
        q = np.clip(np.rint(off.astype(np.float64) / scale), -32767, 32767).astype(np.int16)
        packed = {"count": int(idx.size), "scale": scale,
                  **self._indices(idx, vertex_count),
                  "offsets": self._b64(q, "<i2")}
        # JavaScript multiplies the quantized component in binary64 and then calls fround.
        with np.errstate(over="ignore"):
            reconstructed = (q.astype(np.float64) * scale).astype(np.float32)
        if not np.array_equal(reconstructed, off):
            packed["exactOffsets"] = self._b64(off, "<f4")
        return packed

    def _strain(self, shape_name: str, morph: str, vertex_count: int) -> dict | None:
        """Strain at the vertices - sparsely: the vertices that are not zero, uint8 of the
        maximum, and the maximum itself."""
        key = np.asarray(self.bench.strain_key(shape_name, morph), dtype=np.float32)
        top = float(key.max()) if key.size else 0.0
        if top <= 1e-6:
            return None
        idx = np.nonzero(key > 0.0)[0]
        values = np.clip(np.rint(255.0 * key[idx] / top), 0, 255).astype(np.uint8)
        return {"count": int(idx.size), "max": top,
                **self._indices(idx, vertex_count),
                "values": self._b64(values, "u1")}

    # ---- the settings the page needs --------------------------------------------------
    def _settings(self) -> dict:
        """The only source of numbers for the page: not one of them is fixed in the script."""
        cfg = self.cfg
        page_size = cfg["sliderPageSize"]
        if type(page_size) is not int or not 0 < page_size < 2**53:  # positive JS safe integer
            page_size = DEFAULTS["sliderPageSize"]
        return {
            **{key: cfg[key] for key in (
                "addonStateMaxBytes", "addonStateMaxDepth", "addonExportMaxBytes",
                "addonExportAuthorizeTimeoutMs", "addonExportPendingTtlMs", "addonExportUrlTtlMs",
                "addonMaxPreviews", "addonPreviewLoadTimeoutMs", "addonFrameLoadTimeoutMs")},
            "background": [float(x) for x in cfg["background"]],
            "lightFollowCamera": bool(cfg["lightFollowCamera"]),
            "lightCameraDirection": [float(x) for x in cfg["lightCameraDirection"]],
            "lightDirection": [float(x) for x in cfg["lightDirection"]],
            "ambient": float(cfg["ambient"]),
            "diffuse": float(cfg["diffuse"]),
            "fill": float(cfg["fill"]),
            "shading": str(cfg["shading"]),
            "imageWidth": int(cfg["imageWidth"]),
            "imageHeight": int(cfg["imageHeight"]),
            "frameFill": float(cfg["frameFill"]),
            "focusPadding": float(cfg["focusPadding"]),
            "baseShape": str(cfg["baseShape"]),
            "sliderRange": [float(x) for x in cfg["sliderRange"]],
            "sliderStep": float(cfg["sliderStep"]),
            "sliderPageSize": page_size,
            "orbitSensitivity": float(cfg["orbitSensitivity"]),
            "wheelZoomRate": float(cfg["wheelZoomRate"]),
            # The capsule layer: colour 0..255 and opacity 0..1 - the same keys as the
            # rasteriser's.
            "colliderColour": [float(x) for x in cfg["colliderColour"]],
            "colliderOpacity": float(cfg["colliderOpacity"]),
            "collidersFollowParts": bool(cfg["collidersFollowParts"]),
            **{key: cfg[key] for key in (
                "placementLimit", "placementVariantLimit", "placementRecipeLimit",
                "placementRadius", "placementCoordinateLimit", "placementRotationTolerance",
                "placementStep", "placementColour", "placementOpacity", "placementMarkerFraction",
                "placementAxisColours", "colliderSegments", "workspaceActionLimit",
                "physicsMaxChars", "physicsMaxFields", "workspaceRequestLimit", "editorStep", "editorPickPixels")},
        }

    # ---- the server: what the page knows about it -------------------------------------
    def _server(self) -> dict | None:
        """The list of meshes, the environment and the root - only when a server hands the
        page out. In a file on disk this is None, and the panel does not offer what it
        cannot do."""
        if not self.server:
            return None
        return {"root": self.root, "withMorphs": self.with_morphs,
                "catalog": self.catalog, "environment": self.environment,
                "error": self.error, "skeletonOverride": self.bench.explicit_skeleton(),
                "hkxOverride": self.bench.rig.hkx_override if self.bench.explicit_skeleton() else None}

    # ---- the body: geometry, morphs, targets ------------------------------------------
    def _body(self) -> dict:
        """Everything about the open mesh. There is not one computation here - only
        questions to the facade and the packing of its answers."""
        bench = self.bench
        summary = bench.summary()
        names = bench.model.shape_names()
        shapes = [self._shape(n) for n in names]
        counts = {s["name"]: s["vertexCount"] for s in shapes}
        morphs = bench.morphs() if summary["tri"] else []

        deltas: dict[str, dict] = {}
        strain: dict[str, dict] = {}
        for morph in morphs:
            for n in names:
                d = self._deltas(n, morph, counts[n])
                if d is not None:
                    deltas.setdefault(morph, {})[n] = d
                s = self._strain(n, morph, counts[n])
                if s is not None:
                    strain.setdefault(morph, {})[n] = s

        # The aim targets go without rounding, so that the frame of the page matches the PNG.
        # An aim set from the command line by a substring ("Finger") is not among the targets
        # - the core has already worked out its sphere, and it is added to the targets under
        # its own name.
        targets = bench.focus_targets(precise=True)
        view = bench.view
        if view.has_focus and view.focus_name and ":" in view.focus_name:
            kind, _, name = view.focus_name.partition(":")
            group = targets.get(kind + "s")
            if group is not None and not any(aim["name"] == name for aim in group):
                group.append({"name": name, "centre": [float(x) for x in view.focus_centre],
                              "radius": float(view.focus_radius)})

        return {
            "summary": summary,
            "names": {"nif": Path(summary["nif"]).name,
                      "tri": Path(summary["tri"]).name if summary["tri"] else None,
                      "skeleton": Path(summary["skeleton"]).name if summary["skeleton"] else None,
                      "ragdoll": self._file_name(summary["ragdoll"])},
            "shapes": shapes,
            "morphs": morphs,
            "deltas": deltas,
            "strain": strain,
            "targets": targets,
            "colliders": self._colliders(),
        }

    @staticmethod
    def _file_name(ragdoll: dict | None) -> str | None:
        """The name of the skeleton.hkx the bodies stand on, or of the one looked for."""
        return Path(ragdoll["file"]).name if ragdoll and ragdoll.get("file") else None

    @staticmethod
    def _no_body() -> dict:
        """The mesh is not open: an empty canvas, but the same shape of data, so that the
        script does not have to branch."""
        return {"summary": None, "names": {"nif": None, "tri": None, "skeleton": None,
                                           "ragdoll": None},
                "shapes": [], "morphs": [], "deltas": {}, "strain": {},
                "targets": {"bones": [], "morphs": [], "shapes": []},
                "colliders": None}

    # ---- all of it together -----------------------------------------------------------
    def payload(self) -> dict:
        """Everything the page knows about the mesh, the settings and - if there is one -
        the server, in one dictionary."""
        bench = self.bench
        opened = bench.is_open()
        data = self._body() if opened else self._no_body()
        if not opened and bench.has_skeleton():
            ragdoll = bench.ragdoll()
            data["colliders"] = self._colliders()
            data["names"]["skeleton"] = bench.rig.path.name
            data["names"]["ragdoll"] = self._file_name(ragdoll)
            data["summary"] = {"nif": None, "tri": None, "triKind": None,
                               "shapes": 0, "vertices": 0, "bones": len(bench.slots_anchors()),
                               "morphs": 0, "skeleton": str(bench.rig.path),
                               "ragdoll": ragdoll, "colliders": bench.rig.capsule_count()}
        reference = bench.fsmp_reference_source()
        data.update({
            "settings": self._settings(),
            "presets": bench.presets(),
            "view": bench.view_state(precise=True),
            "sliders": bench.sliders(),
            "morphSource": bench.morph_source(),
            "morphBinding": bench.morph_binding() if opened else None,
            "server": self._server(),
            # The page's labels travel ready-made: a script in the browser cannot reach
            # the language catalogue.
            "texts": section("page."),
            "slots": bench.slots_state(),
            "workspace": bench.workspace_state(),
            "workspaceModes": bench.workspace_modes(),
            "colliderEditor": bench.collider_editor_payload(),
            "skeletonNodes": bench.addon_skeleton(),
            "physics": bench.physics_state(),
            "otherPhysics": bench.physics_background(),
            "fsmpMeshSource": bench.fsmp_mesh_source(reference),
            "fsmpReference": reference,
            "ppb": bench.ppb_state(),
            "fileVisibility": bench.file_visibility(),
            "physicsTexts": {"physicsw." + key: value for key, value in section("physicsw.").items()},
            "source": self.source_identity(bench),
        })
        return data

    @staticmethod
    def source_identity(bench):
        """Bind exported edit recipes to the original skeleton bytes, not a display name."""
        return bench.workspace_source()

    def html(self, linked: bool = False) -> str:
        """The finished page as a string.

        `linked` decides where the page takes its files from: a server hands them out one by
        one, and a file on disk has to carry them inside. Everything else is the same in
        both cases.

        The data sits in a <script type="application/json"> block; the sequence `</` inside
        the strings is escaped, so that the name of a part cannot close the block.
        """
        payload = self.payload()
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        data = data.replace("</", "<\\/")
        name = payload["names"]["nif"]
        return self.assets.page({
            "__MB_LANG__": _escape(language()),
            "__MB_TITLE__": _escape("morphbench — %s" % (name if name is not None else t("page.noMesh"))),
            # Two labels stand in the markup itself, before the script runs: the hint about
            # the mouse and the word for a browser without WebGL2 - which is read exactly
            # when the script did not go.
            "__MB_HINT__": _escape(t("page.hint")),
            "__MB_NOGL__": _escape(t("page.noWebGL")),
            "__MB_DATA_ERROR__": _escape(t("page.startupDataError")),
            "__MB_DATA__": data,
        }, linked=linked)

    def save(self, path) -> Path:
        """The page as one file: everything inside, opens from disk and lives without a
        server."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.html(), encoding="utf-8")
        return path


def _escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))
