"""File-space skeleton collision geometry, projection and NIF editing.

All public lengths use game units. Direct numeric edits preserve reserved
NIF bytes. PyNifly handles structural changes. Runtime contacts still depend
on the active Havok scene and actor state.
"""
from __future__ import annotations

import struct
import hashlib
import copy
from pathlib import Path

import numpy as np

from ...common.mesh import xyz_rows
from .capsule import Capsule, SPLIT_METHODS, _capsule_frame, principal_axis, project_capsules, split_points
from .collision_body import CollisionBody
from ...config import Config
from ...common.environment import file_exists, same_file
from ...common.file_visibility import read_nif_scene_graph
from ...common.frames import HavokBodyFrames, nif_matrix, node_matrix
from ...common.model import load_nifly, open_nif, reading_nif
from ...common.i18n import t
from ...common.nifpatch import NifPatch
from .ragdoll import RagdollMap

#: Havok measures lengths in its own units; the game in its own. This is a property of the
#: NIF format, not a setting: it cannot be changed, it can only be used.
HAVOK_SCALE = 69.99125


class CapsuleIndexError(IndexError):
    """A caller supplied an invalid capsule index."""


class ColliderSet:
    """Every physical body of a skeleton together with where its bones stand.

    This is an object in its own right, not an attachment to a body: the skeleton and the mesh
    are different files and can be looked at one without the other. The body is needed by
    fitting alone, and fitting is handed the points as an argument.

    The bumper - the movement cylinder a character runs into walls and into other characters
    with - is kept apart from the bodies: it knows nothing of the shape of the body, it is
    four times bigger than any part of it, and in the common list it would cover up everything
    we came to look at.

    A body does not stand where its node stands. The game stands it on a bone of the ragdoll,
    and where that bone is relative to the node is written in skeleton.hkx, not in the .nif
    (`ragdoll.RagdollMap`). So there are two frames per bone here: `matrix` - the node, which
    the skin and the swinging physics hang on - and `body_matrix` - where the body stands, in
    which its capsules are fitted, measured and drawn. Without skeleton.hkx the two are the
    same, and `ragdoll_state` says that this is a guess.
    """

    def __init__(self, path, bodies: dict[str, CollisionBody],
                 matrices: dict[str, np.ndarray],
                 bumper: CollisionBody | None = None,
                 parents: dict[str, str] | None = None):
        self.path = Path(path)
        try:
            with open(self.path, "rb") as stream:
                self.source_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError:
            self.source_sha256 = None
        self.bodies = bodies
        self.matrices = matrices
        self.node_graph = None
        # Keep the actual NIF locals of helper nodes. Recovering them by subtracting
        # distant float32 world positions can create a false joint displacement.
        self.node_locals: dict[str, np.ndarray] = {}
        self.bumper = bumper
        # The tree of bones: who is whose parent. Needed to tell whose skin each body is
        # obliged to cover - see covered_bones.
        self.parents = dict(parents or {})
        self.ragdoll: RagdollMap | None = None
        self.hkx_override: str | None = None
        self.body_matrices = HavokBodyFrames()
        self.ragdoll_state: dict = self._state("absent")
        self.selected: tuple[str, int] | None = None
        # Unsupported-only shapes have no capsule geometry, but remain visible to an editor
        # as read-only entries. Mixed lists stay in bodies and are read-only as a whole.
        self.unsupported: list[dict] = []
        self.edit_actions: list[dict] = []

    # ---- reading: PyNifly and nothing else --------------------------------------------
    @classmethod
    def from_nif(cls, path, cfg: Config | None = None, hkx=None) -> "ColliderSet":
        """The bodies of a skeleton file, stood where the game stands them: `hkx` names the
        skeleton.hkx to take the ragdoll from - None looks beside the .nif, "" does not look
        (see `read_ragdoll`)."""
        cfg = cfg or Config()
        pynifly = load_nifly(cfg)
        path = Path(path)
        if not file_exists(path):
            raise FileNotFoundError(t("colliders.noSkeletonFile", path=path))
        with open(path, "rb") as stream:
            loaded_digest = hashlib.file_digest(stream, "sha256").hexdigest()
        nif = open_nif(pynifly, path)
        names = cls._enum_names()
        bodies: dict[str, CollisionBody] = {}
        matrices: dict[str, np.ndarray] = {}
        locals_by_name = {}
        bumper: CollisionBody | None = None
        parents: dict[str, str] = {}
        unsupported = []
        block_sizes = None
        with reading_nif(path):
            for name, node in nif.nodes.items():
                up = getattr(node, "parent", None)
                if up is not None and getattr(up, "name", None):
                    parents[name] = up.name
                try:
                    matrices[name] = nif_matrix(node.global_transform, np.float32)
                    locals_by_name[name] = nif_matrix(node.transform)
                except Exception:                   # a node without a transform is not a bone
                    pass
                body = getattr(getattr(node, "collision_object", None), "body", None)
                if body is None:
                    continue
                shape = getattr(body, "shape", None)
                caps = cls._capsules_of(name, shape)
                shape_kind = type(shape).__name__
                kind = type(body).__name__
                if not caps:
                    if shape is not None:
                        unsupported.append({"bone": name, "kind": kind, "shapeKind": shape_kind,
                                            "editable": False, "changed": False, "count": 0})
                    continue
                shape_children = ([type(child).__name__ for child in shape.children]
                                  if shape_kind == "bhkListShape" else None)
                if block_sizes is None and cls._shape_editable(shape):
                    layout = cls._source_layout(path)
                    block_sizes = dict(enumerate(layout.sizes)) if layout is not None else {}
                editable = block_sizes is not None and cls._shape_editable(shape, block_sizes)
                entry = CollisionBody(name, caps, cls._physics_of(body, names), kind,
                                      shape_kind, editable, shape_children,
                                      fixed_topology=cls._has_nested_list(shape))
                if "Phantom" in kind:
                    bumper = entry
                else:
                    bodies[name] = entry
            # Name dictionaries collapse duplicates. Keep the original block identities
            # for read-only attachment queries, never infer the skeleton from the bodies.
            graph = read_nif_scene_graph(nif, pynifly, getattr(nif, "shapes", ()) or (), cfg["visibilityGraphLimit"])
        rig = cls(path, bodies, matrices, bumper, parents)
        rig.node_graph = graph
        rig.node_locals = locals_by_name
        if rig.source_sha256 != loaded_digest:
            raise ValueError(t("workspace.stale"))
        rig.unsupported = unsupported
        rig.read_ragdoll(hkx, cfg)
        return rig

    # ---- where the bodies stand: the ragdoll ------------------------------------------
    def read_ragdoll(self, hkx=None, cfg: Config | None = None) -> dict:
        """Take the ragdoll from a skeleton.hkx and stand every body where the game does.

        `hkx` names the file; None looks for the .hkx of the same name beside the skeleton,
        and "" does not look. A file that cannot be read does not stop the capsules from being
        looked at: they stay on their nodes, and `ragdoll_state` says why - that the picture
        and the fit may differ from the game is something to say, not a reason to show nothing.
        """
        if hkx is None:
            hkx = RagdollMap.beside(self.path)
            if hkx is None:
                return self.set_ragdoll(None, self._state("absent", self.path.with_suffix(".hkx")))
        if not hkx:
            return self.set_ragdoll(None)
        try:
            ragdoll = RagdollMap.from_hkx(hkx, cfg)
        except (ValueError, OSError) as e:
            return self.set_ragdoll(None, self._state("unreadable", hkx, str(e)))
        except (struct.error, IndexError, KeyError) as e:
            # A packfile cut short or bent out of shape runs the reading past its own fields.
            return self.set_ragdoll(None, self._state(
                "unreadable", hkx, t("ragdoll.unreadable", file=hkx, error=repr(e))))
        return self.set_ragdoll(ragdoll)

    def set_ragdoll(self, ragdoll: RagdollMap | None, state: dict | None = None) -> dict:
        """Stand the bodies on the bones of this ragdoll - None stands them on their nodes.
        The frames are worked out here once, not on every question about a capsule."""
        self.ragdoll = ragdoll
        self.hkx_override = None
        self.body_matrices = HavokBodyFrames()
        if ragdoll is None:
            self.ragdoll_state = state or self._state("absent")
            return self.ragdoll_state
        unmatched = []
        for bone in self.bodies:
            offset = ragdoll.offset(bone)
            if offset is None or self.projection_frame(bone, node_only=True) is None:
                unmatched.append(bone)
                continue
            node = self._rigid_frame(bone, self.matrix(bone)).astype(np.float64)
            self.body_matrices[bone] = (node @ offset).astype(np.float32)
        self.ragdoll_state = self._state("read", ragdoll.path, bones=len(ragdoll),
                                         unmatched=unmatched)
        return self.ragdoll_state

    @staticmethod
    def _state(state: str, path=None, reason: str | None = None, bones: int = 0,
               unmatched: list[str] | None = None) -> dict:
        """Where the bodies were stood, as data: `read` - on the ragdoll of `file`; `absent` -
        on their nodes, there being no skeleton.hkx where `file` says it was looked for (None:
        it was not looked for); `unreadable` - on their nodes, `reason` saying why.
        `unmatched` are bodies the ragdoll has no bone for."""
        return {"state": state, "file": str(path) if path else None, "reason": reason,
                "bones": int(bones), "unmatched": list(unmatched or [])}

    @classmethod
    def _shape_editable(cls, shape, block_sizes=None) -> bool:
        """Check shape support, then exact sizes once the native layout is available."""
        kind = type(shape).__name__
        if kind == "bhkCapsuleShape":
            return block_sizes is None or block_sizes.get(shape.id) == 48
        if kind != "bhkListShape":
            return False
        children = list(shape.children)
        # Count, IDs, material, two 12-byte array descriptions and a filter count.
        # PyNifly omits filter entries. Reject any unrepresented data or empty child list.
        if block_sizes is not None and block_sizes.get(shape.id) != 36 + 4 * len(children):
            return False
        return bool(children) and all(cls._shape_editable(child, block_sizes) for child in children)

    @classmethod
    def _has_nested_list(cls, shape, inside_list: bool = False) -> bool:
        kind = type(shape).__name__
        if kind == "bhkListShape":
            return inside_list or any(cls._has_nested_list(child, True) for child in shape.children)
        if kind == "bhkConvexTransformShape":
            return cls._has_nested_list(shape.child, inside_list)
        return False

    @staticmethod
    def _source_layout(path) -> NifPatch | None:
        try:
            source = NifPatch(path)
            return source if source.consistent() else None
        except (OSError, ValueError, IndexError, struct.error):
            return None

    @classmethod
    def _capsules_of(cls, bone: str, shape, index: int = 0) -> list[Capsule]:
        """The shape of a body as a list of capsules: a bundle is opened out, a sphere is a
        capsule of no length."""
        if shape is None:
            return []
        kind = type(shape).__name__
        pr = getattr(shape, "properties", None)
        block = getattr(shape, "id", -1)
        material = int(getattr(pr, "bhkMaterial", 0) or 0)
        if kind == "bhkCapsuleShape":
            return [Capsule(bone, index,
                            np.asarray(list(pr.point1), np.float32) * HAVOK_SCALE,
                            np.asarray(list(pr.point2), np.float32) * HAVOK_SCALE,
                            float(pr.radius1) * HAVOK_SCALE, block, material,
                            source_radii=tuple(float(r) * HAVOK_SCALE for r in
                                               (pr.bhkRadius, pr.radius1, pr.radius2)))]
        if kind == "bhkSphereShape":
            z = np.zeros(3, dtype=np.float32)
            return [Capsule(bone, index, z, z, float(pr.bhkRadius) * HAVOK_SCALE, block, material)]
        if kind == "bhkListShape":
            out: list[Capsule] = []
            for child in shape.children:
                out.extend(cls._capsules_of(bone, child, index + len(out)))
            return out
        if kind == "bhkConvexTransformShape":
            # A shape moved inside its body. PyNifly calls what it wraps `child`; the transform
            # is Havok's, so its translation is in Havok units like the shape's own numbers.
            inner = cls._capsules_of(bone, getattr(shape, "child", None), index)
            m = np.asarray(shape.transform, dtype=np.float32).reshape(4, 4)
            m[:3, 3] *= HAVOK_SCALE
            return list(project_capsules(inner, m))
        return []

    @staticmethod
    def _enum_names() -> tuple[dict, dict]:
        """Names of layers and responses come from the PyNifly enumerations, so that no copy
        of them is kept here. Without them the numbers stay numbers."""
        try:
            from pyn.nifconstants import SkyrimCollisionLayer, hkResponseType  # noqa: WPS433
        except Exception:  # noqa: BLE001 - an older binding, without the enumerations
            return {}, {}
        return ({int(e): e.name for e in SkyrimCollisionLayer},
                {int(e): e.name for e in hkResponseType})

    @staticmethod
    def _physics_of(body, names: tuple[dict, dict]) -> dict:
        """What this body is to the engine: layer, response, weight.

        The layer decides who the body talks to at all, the response whether a touch pushes.
        A body with response NONE moves nothing: it is a sensor, it only notices the touch.
        """
        pr = getattr(body, "properties", None)
        if pr is None:
            return {}
        layers, responses = names
        out = {}
        lay = getattr(pr, "collisionFilter_layer", None)
        if lay is not None:
            out["layer"] = layers.get(int(lay), str(int(lay)))
        resp = getattr(pr, "collisionResponse", None)
        if resp is not None:
            out["response"] = responses.get(int(resp), str(int(resp)))
        for field in ("mass", "friction", "restitution"):
            val = getattr(pr, field, None)
            if val is not None:
                out[field] = round(float(val), 3)
        return out

    # ---- questions --------------------------------------------------------------------
    def bone_names(self) -> list[str]:
        return list(self.bodies)

    def body(self, bone: str) -> CollisionBody:
        if not isinstance(bone, str):
            raise ValueError(t("workspace.invalid", field="bone"))
        if bone not in self.bodies:
            near = [n for n in self.bodies if bone.lower() in n.lower()]
            raise KeyError(t("colliders.noBodyOnBone", bone=bone,
                             near=t("colliders.similar", names=", ".join(near)) if near else ""))
        return self.bodies[bone]

    def find(self, needle: str) -> list[str]:
        """Bones with a body whose name holds the substring: "Thigh" finds both thighs."""
        low = needle.lower()
        return [n for n in self.bodies if low in n.lower()]

    def covered_bones(self, bone: str) -> list[str]:
        """The bones whose skin the body of this bone is obliged to cover.

        There are fewer bodies than bones: the fingers, the twist bones of the forearm and
        the pelvis have no body of their own at all. For fitting their skin is assigned
        to the nearest body ABOVE it in the tree. Which means that
        body must be fitted to the skin of all of its descendants that have no body of their
        own either. This is a fitting assignment, not observed runtime collision ownership.

        Without this rule fitting misses systematically: a foot is fitted without the toes,
        the pelvis without the buttocks, the shoulder without its own skin, the part of it
        handed over to the twist bones.
        """
        children = {}
        for child, up in self.parents.items():
            if child not in self.bodies and child != bone:
                children.setdefault(up, []).append(child)
        out = [bone]
        stack = [bone]
        while stack:
            group = children.get(stack.pop(), ())
            out.extend(group)
            stack.extend(group)
        return out

    def capsule_count(self) -> int:
        return sum(len(b.capsules) for b in self.bodies.values())

    def _rigid_frame(self, bone, matrix):
        """Keep the rest position and rotation, with the scale of the skeleton root.

        Visual child scales affect skinning. A rigid Havok capsule inherits the
        actor scale only, including on XP32 hands whose NiNode scale is 0.8517.
        """
        root, seen = bone, set()
        while root in self.parents:
            if root in seen:
                return matrix  # No unambiguous root in a malformed hierarchy.
            seen.add(root)
            root = self.parents[root]
        if root == bone or root not in self.matrices:
            return matrix
        base = self.matrices[root]
        if node_matrix(base.tolist()) is None:
            return matrix
        ratio = np.linalg.norm(base[:3, 0]) / np.linalg.norm(matrix[:3, 0])
        if abs(ratio - 1) < 1e-6:
            return matrix
        rigid = matrix.copy()
        rigid[:3, :3] *= ratio
        return rigid

    def projection_frame(self, bone: str, *, node_only=False) -> np.ndarray | None:
        """Keep an unknown or degenerate transform distinct from an actual identity."""
        if not node_only and bone in self.body_matrices:
            matrix = self.body_matrices[bone]
            return matrix if _capsule_frame(matrix) else None
        matrix = self.matrices.get(bone)
        if matrix is None or node_matrix(matrix.tolist()) is None:
            return None
        return matrix if node_only else self._rigid_frame(bone, matrix)

    def matrix(self, bone: str, *, body=False) -> np.ndarray:
        """Require a valid node frame, or the effective rigid frame with body=True."""
        frame = self.projection_frame(bone, node_only=not body)
        if frame is None:
            raise ValueError(t("colliders.invalidFrame", bone=bone))
        return frame

    def body_matrix(self, bone: str) -> np.ndarray:
        """Use the associated HKX body when present, otherwise the rigid node frame."""
        return self.matrix(bone, body=True)

    def departure(self, bone: str) -> dict | None:
        """How far the body of this bone stands from its node: the turn in degrees and the
        shift in game units, with the name of the ragdoll bone. None without a ragdoll bone."""
        return self.ragdoll.departure(bone) if self.ragdoll is not None else None

    def world_capsules(self, bones=None, bumper: bool = False) -> list[Capsule]:
        """The capsules in the same coordinates the mesh vertices lie in."""
        want = None if bones is None else set(bones)
        out = []
        for name, body in self.bodies.items():
            if want is not None and name not in want:
                continue
            m = self.projection_frame(name)
            if m is not None:
                out.extend(project_capsules(body.capsules, m))
        if bumper and self.bumper is not None:
            m = self.projection_frame(self.bumper.bone, node_only=True)
            if m is not None:
                out.extend(project_capsules(self.bumper.capsules, m))
        return out

    def local_capsules(self, bones=None) -> list[dict]:
        """The capsules in the coordinates of their own body - the way they lie in the file
        and the way other programs' settings expect them. The additive shape metadata
        describes the output topology of save_as, including a retained one-child list.
        Unknown original list children remain None; consumers must not infer addresses
        from the flattened capsule indices alone."""
        out = []
        for bone in (bones if bones is not None else self.bone_names()):
            body = self.body(bone)
            shape_kind = body.shape_kind
            children = body.shape_children
            if body.changed and not body.fixed_topology:
                shape_kind = ("bhkListShape" if len(body.capsules) > 1 or
                              body.shape_kind == "bhkListShape" else "bhkCapsuleShape")
                children = (["bhkCapsuleShape"] * len(body.capsules)
                            if shape_kind == "bhkListShape" else None)
            out.append({"bone": bone, "kind": body.kind, "physics": body.physics,
                        "shapeKind": shape_kind,
                        "shapeChildren": list(children) if children is not None else None,
                        "capsuleGeometry": [{"bone": bone, "index": c.index,
                            "p1": c.p1.tolist(), "p2": c.p2.tolist(), "radius": c.radius}
                            for c in body.capsules],
                        "capsules": [c.as_dict() for c in body.capsules]})
        return out

    # ---- manual editing: body-local numeric state -----------------------------------
    @staticmethod
    def _editor_vector(value, field: str) -> np.ndarray:
        try:
            if isinstance(value, (list, tuple)) and any(isinstance(item, (bool, np.bool_))
                                                        for item in value):
                raise ValueError
            values = np.asarray(value)
            if values.shape != (3,) or values.dtype.kind not in "iuf":
                raise ValueError
            values = values.astype(np.float64)
            if (not np.isfinite(values).all()
                    or np.abs(values).max() > np.finfo(np.float32).max):
                raise ValueError
            return values.astype(np.float32)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(t("colliderEditor.vector", field=field)) from None

    @staticmethod
    def _editor_radius(value) -> float:
        if (isinstance(value, (bool, np.bool_))
                or not isinstance(value, (int, float, np.integer, np.floating))):
            raise ValueError(t("colliderEditor.radius"))
        try:
            radius = float(value)
        except (ValueError, OverflowError):
            raise ValueError(t("colliderEditor.radius")) from None
        if not np.isfinite(radius) or radius < 0 or radius > float(np.finfo(np.float32).max):
            raise ValueError(t("colliderEditor.radius"))
        return radius

    def _editor_capsule(self, bone: str, index: int, editable: bool = True) -> Capsule:
        body = self.body(bone)
        if (isinstance(index, (bool, np.bool_))
                or not isinstance(index, (int, np.integer))
                or not 0 <= index < len(body.capsules)):
            raise CapsuleIndexError(t("core.capsuleIndex", bone=bone,
                                      count=len(body.capsules), index=index))
        if editable:
            body.require_editable()
        return body.capsules[int(index)]

    def _editor_row(self, capsule: Capsule, changed=None) -> dict:
        body = self.body(capsule.bone)
        result = {**capsule._row(precise=True), "material": capsule.material, "sourceBlock": capsule.block,
                  **body._editor_fields(body.changed if changed is None else changed)}
        radii = capsule.source_radii
        if radii and len(set(radii)) > 1:
            result["sourceRadii"] = [r if np.isfinite(r) else None for r in radii]
            result["normalizesRadii"] = capsule.radius != radii[1]
        return result

    def capsule_row(self, bone, index):
        """Snapshot one capsule, including read-only bodies, with strict index validation."""
        return self._editor_row(self._editor_capsule(bone, index, editable=False))

    def edit_state(self) -> dict:
        """An independent JSON-ready state in game units, explicitly in each body's frame."""
        if self.selected is not None:
            bone, index = self.selected
            caps = self.body(bone).capsules
            self.selected = (bone, min(index, len(caps) - 1)) if caps else None
        changed = self.changed_bodies()
        dirty = set(changed)
        return {"available": True, "source": str(self.path), "frame": "body-local",
                "units": "game", "selected":
                    ({"bone": self.selected[0], "index": self.selected[1]}
                     if self.selected is not None else None),
                "capsules": [self._editor_row(cap, cap.bone in dirty) for body in self.bodies.values()
                             for cap in body.capsules],
                "bodies": [{"bone": body.bone, **body._editor_fields(name in dirty), "count": len(body.capsules)}
                           for name, body in self.bodies.items()] + [dict(row) for row in self.unsupported],
                "changed": changed}

    def editor_payload(self) -> dict:
        """Local editable geometry and its distinct body/node world transforms."""
        return {**self.edit_state(),
                "editActions": copy.deepcopy(self.edit_actions),
                "originalCapsules": [self._editor_row(cap, False)
                                     for body in self.bodies.values() for cap in body._original_capsules],
                "bodyMatrices": {bone: frame.tolist() for bone in self.bodies
                                 if (frame := self.projection_frame(bone)) is not None},
                "nodeMatrices": {bone: frame.tolist() for bone in self.bodies
                                 if (frame := self.projection_frame(bone, node_only=True)) is not None}}

    def select(self, bone: str | None, index: int = 0) -> dict:
        if bone is None:
            self.selected = None
        else:
            self._editor_capsule(bone, index, editable=False)
            self.selected = (bone, int(index))
        return self.edit_state()

    def set_capsule(self, bone: str, index: int, changes: dict) -> dict:
        """Validate all fields before changing anything, including the selected capsule."""
        cap = self._editor_capsule(bone, index)
        if type(changes) is not dict or not set(changes) <= {"p1", "p2", "radius"}:
            raise ValueError(t("colliderEditor.changes"))
        p1 = self._editor_vector(changes["p1"], "p1") if "p1" in changes else cap.p1.copy()
        p2 = self._editor_vector(changes["p2"], "p2") if "p2" in changes else cap.p2.copy()
        radius = self._editor_radius(changes["radius"]) if "radius" in changes else cap.radius
        cap.p1, cap.p2, cap.radius = p1, p2, radius
        self.selected = (bone, int(index))
        self._record_edit("collider_set", [bone, int(index),
                          {"p1": p1.tolist(), "p2": p2.tolist(), "radius": radius}])
        return self._editor_row(cap)

    def _record_edit(self, method, args):
        """Keep final geometry between topology changes; retain structural provenance.

        Geometry edits on different capsules commute. Add/remove operations on this
        body are barriers: their child identities and inherited materials must survive.
        """
        if method == "collider_set":
            for action in reversed(self.edit_actions):
                previous = action["args"]
                if previous[0] != args[0]:
                    continue
                if action["method"] in ("collider_add", "collider_remove"):
                    break
                if action["method"] == method and previous[1] == args[1]:
                    previous[2].update(args[2])
                    return
        # Callers supply new lists/dicts made from validated capsule numbers;
        # the public payload copies this private history before returning it.
        self.edit_actions.append({"method": method, "args": args})

    def translate(self, bone: str, index: int, delta) -> dict:
        """Move both ends rigidly by a body-local displacement."""
        cap = self._editor_capsule(bone, index)
        offset = self._editor_vector(delta, "delta").astype(np.float64)
        return self.set_capsule(bone, index, {"p1": cap.p1 + offset, "p2": cap.p2 + offset})

    def add_capsule(self, bone: str, p1, p2, radius) -> dict:
        """Append a capsule to an existing supported body, inheriting its material."""
        body = self.body(bone)
        body.require_editable(topology=True)
        start = self._editor_vector(p1, "p1")
        end = self._editor_vector(p2, "p2")
        size = self._editor_radius(radius)
        index = len(body.capsules)
        capsule = Capsule(bone, index, start, end, size, material=body.material)
        body.capsules.append(capsule)
        self.selected = (bone, index)
        self.edit_actions.append({"method": "collider_add", "args": [bone, start.tolist(), end.tolist(), size]})
        return self._editor_row(capsule)

    def remove_capsule(self, bone: str, index: int) -> dict:
        """Remove one bundle member; keeping a body with no shape is not a safe export."""
        self._editor_capsule(bone, index)
        body = self.body(bone)
        body.require_editable(topology=True)
        if len(body.capsules) == 1:
            raise ValueError(t("colliderEditor.lastCapsule", bone=bone))
        del body.capsules[int(index)]
        for number, cap in enumerate(body.capsules):
            cap.index = number
        self.selected = (bone, 0)
        self.edit_actions.append({"method": "collider_remove", "args": [bone, int(index)]})
        return self.edit_state()

    def reset(self) -> dict:
        """Restore every body's original loaded capsules; ragdoll placement is independent."""
        for body in self.bodies.values():
            body.reset()
        self.selected = None
        self.edit_actions.clear()
        return self.edit_state()

    @staticmethod
    def _join(capsules: list[Capsule], segments: int) -> tuple[np.ndarray, np.ndarray]:
        verts, tris, base = [], [], 0
        for cap in capsules:
            v, faces = cap.mesh(segments)
            verts.append(v)
            tris.append(faces + base)
            base += v.shape[0]
        if not verts:
            return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32)
        return np.vstack(verts).astype(np.float32), np.vstack(tris).astype(np.int32)

    def mesh(self, bones=None, segments: int = 12) -> tuple[np.ndarray, np.ndarray]:
        """Triangles of the capsules of the bodies in one piece - for the presentation layer.
        The bumper goes separately."""
        return self._join(self.world_capsules(bones), segments)

    def bumper_mesh(self, segments: int = 12) -> tuple[np.ndarray, np.ndarray]:
        """Triangles of the movement cylinder; empty when the skeleton has none."""
        return self._join(self.world_capsules((), bumper=True), segments)

    # ---- fitting ----------------------------------------------------------------------
    def clearance(self, bone: str, points, *, capsules: list[Capsule] | None = None) -> dict:
        """How far the capsules of a bone are from the skin: least, most, and the share outside.

        A negative distance is a point inside the capsules. `outside` is the fraction of
        selected vertices outside (0..1), not surface area. A large positive `worst` is a
        file-space coverage gap, not a prediction of live hand contact. Supply a nonempty
        proposed body-local bundle to measure it without replacing the body's shape.
        """
        pts = xyz_rows(points)
        if pts.shape[0] == 0:
            return {"bone": bone, "points": 0}
        frame = self.body_matrix(bone)
        local = self.body(bone).capsules if capsules is None else capsules
        d = None
        for capsule in project_capsules(local, frame):
            distances = capsule.distance_to(pts)
            d = distances if d is None else np.minimum(d, distances, out=d)
        if d is None:
            raise ValueError(t("colliderEditor.lastCapsule", bone=bone))
        return {
            "bone": bone, "points": int(pts.shape[0]),
            "worst": round(float(d.max()), 3),
            "deepest": round(float(d.min()), 3),
            "mean": round(float(d.mean()), 3),
            "outside": round(float((d > 0.0).mean()), 4),
        }

    def fit(self, bone: str, points, percentile: float = 90.0,
            matrix: np.ndarray | None = None) -> Capsule | None:
        """A capsule fitted to the skin points - in the body's coordinates, not applied yet.

        The points arrive in world space (the deformed body is what gives them), and the
        capsule has to land in the coordinates its body stands in (`body_matrix`): that is how
        its numbers are kept in the skeleton file and read by the game. Applying it is
        `apply_fit`, so that "before and after" can be looked at without replacing anything.
        `matrix` fits in another frame: the swinging physics hang capsules on the node itself.
        """
        pts = xyz_rows(points)
        if pts.shape[0] < 4:
            return None
        frame = self.body_matrix(bone) if matrix is None else matrix
        if matrix is not None and not _capsule_frame(matrix):
            raise ValueError(t("colliders.invalidFrame", bone=bone))
        return Capsule.fit(self._local(pts, frame), bone, 0, percentile)

    @staticmethod
    def _local(points, frame: np.ndarray) -> np.ndarray:
        pts = xyz_rows(points)
        inv = np.linalg.inv(frame)
        return (np.hstack([pts, np.ones((pts.shape[0], 1), np.float32)]) @ inv.T)[:, :3]

    def fit_bundle(self, bone: str, points, count: int, method: str = "kmeans",
                   percentile: float = 90.0, min_points: int = 12) -> list[Capsule]:
        """A bundle: the skin cloud is cut into `count` pieces (`split_points`), and a capsule
        of its own is fitted to each. A head and a paw have no principal direction - one
        capsule does not cover them, pieces do. The borders between the capsules are not
        polished: a blow does not care which capsule exactly it landed in, all that matters is
        that no skin is left outside. Pieces smaller than `min_points` are skipped."""
        pts = xyz_rows(points)
        if pts.shape[0] < 4:
            return []
        local = self._local(pts, self.body_matrix(bone))
        out = []
        for chunk in split_points(local, count, method):
            if chunk.size < max(4, int(min_points)):
                continue
            cap = Capsule.fit(local[chunk], bone, len(out), percentile)
            if cap is not None:
                out.append(cap)
        return out

    def apply_fit(self, bone: str, capsules) -> list[Capsule]:
        """Replace the shape of a bone with one fitted capsule or with a bundle of several."""
        body = self.body(bone)
        count = len(body.capsules)
        fitted = body.refit(capsules)
        # Keep the first child temporarily so every proposed child inherits its material.
        # Then remove it too: a numeric change would keep that old native block's fields.
        for index in range(count - 1, 0, -1):
            self._record_edit("collider_remove", [bone, index])
        for cap in fitted:
            self._record_edit("collider_add", [bone, cap.p1.tolist(), cap.p2.tolist(), cap.radius])
        self._record_edit("collider_remove", [bone, 0])
        return fitted

    # ---- writing ----------------------------------------------------------------------
    def changed_bodies(self) -> list[str]:
        return [name for name, body in self.bodies.items() if body.changed]

    def save_as(self, path, cfg: Config | None = None) -> Path:
        """Write the capsules into a new skeleton file.

        Always into a new one: the skeleton that was read belongs to somebody else's mod and
        must not be touched; edits travel as a separate mod on top of it. The skeleton is
        opened again. Direct edits preserve the source blocks, including opaque data.
        For other shapes the native writer replaces the shape of every changed body: one
        capsule by a capsule, several by a `bhkListShape` bundle with a capsule for each.
        An original list remains a list even with one child. Numeric edits preserve the
        child addresses and list properties of a supported nested tree. The
        body, its constraints and its controllers stay the same blocks, and the previous shape
        leaves the file. Unchanged bodies are not touched at all.
        """
        path = Path(path)
        if same_file(path, self.path):
            raise ValueError(t("colliders.noOverwriteSkeleton"))
        import os
        import tempfile
        from ...common.environment import file_exists, write_new_file
        if file_exists(path) or os.path.lexists(path):
            raise FileExistsError(t("model.outputExists", path=path))
        changed = self.changed_bodies()
        if not changed:
            raise ValueError(t("colliders.nothingChanged"))
        source_layout = self._source_layout(self.path)
        if self.source_sha256 is not None and (
                source_layout is None or hashlib.sha256(source_layout.raw).hexdigest() != self.source_sha256):
            raise ValueError(t("workspace.stale"))
        if source_layout is None:
            raise ValueError(t("colliderEditor.unsupported", bone=changed[0], kind=self.bodies[changed[0]].shape_kind))
        pynifly = load_nifly(cfg or Config())
        nif = open_nif(pynifly, self.path)
        targets = []
        for bone in changed:
            body = self.bodies[bone]
            body.require_editable()
            # Direct core callers can hold Capsule objects: never pass invalid geometry to
            # the native file writer even if they bypassed the validated editor methods.
            for cap in body.capsules:
                self._editor_vector(cap.p1, "p1")
                self._editor_vector(cap.p2, "p2")
                self._editor_radius(cap.radius)
            if not body.capsules:
                raise ValueError(t("colliderEditor.lastCapsule", bone=bone))
            target = nif.nodes[bone].collision_object.body
            targets.append((body, target, target.shape))
        # Plan the whole transaction before mutating any bytes. Numeric edits can
        # share a save across direct shapes and flat lists with unrelated data.
        plan = []
        for body, target, source in targets:
            original = body._original_capsules
            ids = [cap.block for cap in original]
            if not ids or [cap.block for cap in body.capsules] != ids:
                break
            edits = [(a, b) for a, b in zip(original, body.capsules) if not a.matches(b)]
            if body.shape_kind == "bhkCapsuleShape":
                if ids != [source.id] or not source_layout.direct_capsule(source.id, target.id):
                    break
            elif body.shape_kind == "bhkListShape" and not body.fixed_topology:
                if not source_layout.capsule_list(source.id, target.id, ids, [a.block for a, _ in edits]):
                    break
            else:
                break
            plan.extend(edits)
        else:
            for before, after in plan:
                source_layout.write_capsule(before.block, before, after, HAVOK_SCALE)
            return source_layout.save(path)
        for body, target, source in targets:
            caps = body.capsules
            if body.fixed_topology:
                original = body._original_capsules
                if [cap.block for cap in caps] != [cap.block for cap in original]:
                    raise ValueError(t("colliderEditor.fixedTopology", bone=body.bone))
                self._write_nested_shape(target, source, iter(zip(original, caps)), source_layout)
            else:
                self._write_flat_shape(target, source, body, source_layout)
        path.parent.mkdir(parents=True, exist_ok=True)
        # The native writer cannot create exclusively. Let it write only in our private
        # staging folder, then create the requested output exclusively (also against races).
        with tempfile.TemporaryDirectory(prefix=".morphbench-", dir=path.parent) as folder:
            staged = Path(folder) / "skeleton.nif"
            nif.filepath = str(staged)
            nif.save()
            return write_new_file(path, staged.read_bytes())

    @classmethod
    def _write_nested_shape(cls, target, source, capsule_pairs, layout: NifPatch) -> None:
        """Rebuild the original order using native buffers, keeping untouched fields."""
        if type(source).__name__ == "bhkListShape":
            bundle = cls._add_list(target, source)
            for child in source.children:
                cls._write_nested_shape(bundle, child, capsule_pairs, layout)
            return
        before, after = next(capsule_pairs)
        cls._write_existing_capsule(target, source, before, after, layout)

    @classmethod
    def _write_flat_shape(cls, target, source, body: CollisionBody, layout: NifPatch) -> None:
        """Keep each surviving native capsule through both numeric and structural edits."""
        from pyn.nifdefs import bhkCapsuleShapeProps  # noqa: WPS433

        was_list = body.shape_kind == "bhkListShape"
        original_shapes = source.children if was_list else [source]
        native = {child.id: child for child in original_shapes}
        original = {cap.block: cap for cap in body._original_capsules}
        if was_list or len(body.capsules) > 1:
            target = cls._add_list(target, source if was_list else None, body.material)
        for cap in body.capsules:
            if cap.block == -1:
                target.add_shape(cls._capsule_props(bhkCapsuleShapeProps(), cap))
            else:
                cls._write_existing_capsule(target, native[cap.block], original[cap.block], cap, layout)

    @staticmethod
    def _add_list(target, source=None, material: int = 0):
        from pyn.nifdefs import bhkListShapeProps  # noqa: WPS433

        if source is None:
            props = bhkListShapeProps()
            props.bhkMaterial = material
        else:
            props = copy.copy(source.properties)
            props.childCount = 0
        return target.add_shape(props)

    @classmethod
    def _write_existing_capsule(cls, target, source, before: Capsule, after: Capsule,
                                layout: NifPatch) -> None:
        if before.matches(after) and type(target).__name__ == "bhkListShape":
            # Reuse the native block for leaves whose geometry and material did not change.
            target.add_child(source)
            return
        # The wrapper omits eight reserved bytes after the capsule material and base
        # radius. Its writer always zeroes them. Check the source at its known block
        # offset so a replacement cannot discard data the writer does not expose.
        offset = layout.offsets[source.id]
        if any(layout.raw[offset + 8:offset + 16]):
            raise ValueError(t("colliderEditor.capsuleData", bone=after.bone, index=after.index))
        target.add_shape(cls._capsule_props(copy.copy(source.properties), after, before))

    @staticmethod
    def _capsule_props(props, cap: Capsule, before: Capsule | None = None):
        """Write Havok units into a new or copied buffer. Keep untouched native values."""
        props.bhkMaterial = int(cap.material)
        if before is None or before.radius != cap.radius:
            props.bhkRadius = props.radius1 = props.radius2 = float(cap.radius) / HAVOK_SCALE
        if before is None or not np.array_equal(before.p1, cap.p1):
            props.point1 = tuple(float(x) / HAVOK_SCALE for x in cap.p1)
        if before is None or not np.array_equal(before.p2, cap.p2):
            props.point2 = tuple(float(x) / HAVOK_SCALE for x in cap.p2)
        return props

    # ---- output -----------------------------------------------------------------------
    def summary(self) -> dict:
        return {
            "path": str(self.path),
            "bodies": len(self.bodies),
            "capsules": self.capsule_count(),
            "bundles": sum(1 for b in self.bodies.values() if b.is_bundle),
            "bumper": self.bumper.bone if self.bumper else None,
            "bones": self.bone_names(),
            "ragdoll": dict(self.ragdoll_state),
        }

    def as_dict(self) -> dict:
        return {**self.summary(), "detail": [b.as_dict() for b in self.bodies.values()]}

    def __repr__(self) -> str:
        return "ColliderSet(%r, bodies=%d, capsules=%d)" % (
            self.path.name, len(self.bodies), self.capsule_count())
