"""Read NIF models, indexed shapes, skin palettes and file bindings through PyNifly."""
from __future__ import annotations

import sys
from copy import deepcopy
from contextlib import contextmanager
from hashlib import file_digest
from pathlib import Path

import numpy as np

from .bounds import Sphere
from .bone import Bone
from .mesh import sphere_of, vertex_normals
from .rest_node import MeshRestNode, _mesh_rest_nodes
from .shape import Shape
from ..config import Config
from .environment import file_exists
from .file_visibility import (NifSceneGraph, read_file_visibility, read_nif_scene_graph,
                              unknown_visibility)
from .frames import nif_matrix
from .i18n import t


BODY_TRI_KEY = b"BODYTRI"


def load_nifly(cfg: Config):
    """The PyNifly wrapper is loaded once in the life of the process: it drags NiflyDLL in
    behind it."""
    root = cfg.pynifly_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from pyn import pynifly  # noqa: WPS433 - imported here on purpose, the library is external
    if getattr(pynifly.NifFile, "nifly", None) is None:
        pynifly.NifFile.Load(str(root / "NiflyDLL.dll"))
    return pynifly


def open_nif(pynifly, path):
    """PyNifly's own refusal, turned into one of ours.

    A file that is not a mesh - truncated, renamed by hand, still downloading, or simply a
    text file someone called `.nif` - makes PyNifly raise the bare `Exception` class. Nobody
    can catch that by type without catching everything, so it travelled all the way up and
    reached the user as a traceback. Every entry point answers a refusal with one line and
    code 2, and "this file is not a mesh" is a refusal like any other: the only thing wrong
    is the file the user named.
    """
    try:
        return pynifly.NifFile(str(path))
    except Exception as e:                  # noqa: BLE001 - PyNifly raises the base class
        # The library's own words first, and the header line beside them: nifly refuses a
        # file of the wrong generation with an empty message, and empty brackets help nobody.
        # PyNifly's refusal of a foreign generation is the two characters `''` - a quoted
        # empty string, not an empty one - so the quotes come off before it is judged empty.
        said = [part for part in (str(e).strip().strip("'\"").strip(), header_line(path))
                if part]
        raise ValueError(t("model.notAMesh", path=path,
                           error="; ".join(said) or type(e).__name__)) from e


@contextmanager
def reading_nif(path):
    """The same refusal, for the part of the reading that happens after the file is open.

    Opening is not the only place the library can give up. One mesh of the build opens, lists
    its shapes, and then fails inside the native reader on the texture coordinates of one of
    them - and the file itself is sound: its block table adds up to the byte. Why that file
    and not its neighbours is not known and does not have to be: 120 meshes of the same older
    generation read cleanly, and so did 150 carrying the same kind of particle system, so
    neither explains it. The guard is built not to need the explanation - whatever the
    library stumbles on, the user named a file and the file cannot be read: one line, code 2,
    with the library's own words kept in brackets.

    What this cannot do is save a hard fault: if the native library ever walks off its memory
    instead of returning an error, the process dies and no handler in Python sees it. Here it
    returns an error, and that is why the guard works.
    """
    try:
        yield
    except (ValueError, KeyError, FileNotFoundError):
        raise                               # already one of ours, already a line
    except Exception as e:                  # noqa: BLE001 - PyNifly raises the base class
        raise ValueError(t("model.unreadable", path=path, error=e)) from e


def header_line(path) -> str:
    """The first line of a NIF: plain text naming the format and its version.

    It is there to be read without a library - that is what it is for - and it says what no
    refusal from nifly says. A skeleton of BodySlide's own resources is refused with an empty
    message, and the empty brackets tell the user nothing; the line says
    `Gamebryo File Format, Version 20.0.0.5` - an Oblivion-era file, four years older than
    anything nifly reads. An empty answer here means the file does not begin like a NIF at
    all, which is an answer as well.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.readline(120)
    except OSError:
        return ""
    text = head.decode("ascii", "replace").strip()
    return text if text.startswith(("Gamebryo", "NetImmerse")) else ""


def texture_coordinates(shape):
    """The texture coordinates of a shape - or none, when it has none.

    Geometry that is never drawn carries no texture coordinates, and the format allows their
    absence: `BS Vector Flags` simply has the bit clear. The mesh a particle system emits
    from is such geometry - positions and triangles and nothing else. nifly hands back a null
    pointer for the missing array and the wrapper walks into it, so asking a perfectly sound
    file for coordinates it never had ended in an access violation out of a DLL.

    The workbench keeps the coordinates and looks at nothing else in them, so nothing is lost
    by answering "it has none". The catch is around one optional field, not around the
    reading: anything else that goes wrong still travels up to `reading_nif`.
    """
    try:
        uvs = shape.uvs
    except Exception:                       # noqa: BLE001 - nifly walks off a null pointer
        return None
    return np.asarray(uvs, dtype=np.float32).reshape(-1, 2) if uvs else None


def _read_string_bindings(nif, pynifly, graph: NifSceneGraph,
                          limit: int, key: bytes) -> tuple[str, ...] | None:
    """Read exact typed extra data attached to the reachable scene objects."""
    blocks = graph.reachable_blocks()
    if blocks is None:
        return None
    bindings: list[str] = []
    try:
        get_extra = pynifly.nifly.getExtraData
        string_type = pynifly.NiStringExtraData
        for block in blocks:
            entry = 0
            while True:
                # Use PyNifly's declared lookup directly. Its convenience iterator
                # skips unread records and has no bound on the number of lookups.
                extra = get_extra(nif._handle, block, b"NiStringExtraData", key, entry)
                if extra == 0xFFFFFFFF:     # Native absence sentinel (uint32).
                    break
                if len(bindings) >= limit or not 0 <= extra <= 0x7FFFFFFF:
                    return None
                record = nif.read_node(id=extra)
                if not isinstance(record, string_type) or record.id != extra:
                    return None
                value = record.string_data
                if not isinstance(value, str):
                    return None
                bindings.append(value)
                entry += 1
    except Exception:                       # The optional PyNifly read can fail independently.
        return None
    return tuple(bindings)


def _read_fsmp_bindings(nif, pynifly, graph: NifSceneGraph,
                        limit: int) -> tuple[str, ...] | None:
    return _read_string_bindings(nif, pynifly, graph, limit, b"HDT Skinned Mesh Physics Object")


def read_body_tri_bindings(path: Path, cfg: Config) -> tuple[str, ...] | None:
    """Read only the scene graph and its BODYTRI declarations for a catalogue entry."""
    try:
        pynifly = load_nifly(cfg)
        nif = open_nif(pynifly, path)
        with reading_nif(path):
            limit = cfg["visibilityGraphLimit"]
            graph = read_nif_scene_graph(nif, pynifly, nif.shapes, limit)
            return _read_string_bindings(nif, pynifly, graph, limit, BODY_TRI_KEY)
    except (ImportError, OSError, ValueError, KeyError):
        return None


def _skin_bones(shape, graph: NifSceneGraph) -> dict[int, Bone]:
    """Keep palette identity even when PyNifly's combined list of labels loses characters."""
    blocks = getattr(shape, "bone_ids", ())
    get_weights = getattr(shape, "_bone_weights", None)
    if (not blocks or get_weights is None
            or any(not 0 <= block <= 0x7FFFFFFF for block in blocks)):
        return {}
    try:
        labels = shape.bone_names
    except (AttributeError, UnicodeDecodeError):
        labels = ()
    # The wrapper filters empty labels. A shorter list cannot establish the label at any slot.
    aligned_labels = len(labels) == len(blocks)
    bones: dict[int, Bone] = {}
    for slot, block in enumerate(blocks):
        label = labels[slot] if aligned_labels else ""
        if block not in bones:
            node_name = graph.nodes.get(block, {}).get("name") or None
            bones[block] = Bone(node_name or label, {}, block=block, node_name=node_name)
        bone = bones[block]
        if label and label not in bone.wrapper_labels:
            bone.wrapper_labels += (label,)
        # PyNifly reads weights by palette position. One node can appear in multiple partitions.
        bone.add_weights(get_weights(slot))
    return bones


def _skin_bones_by_name(skin_bones: dict[int, Bone]) -> dict[str, Bone]:
    """Preserve the complete name view even when distinct block IDs share one name."""
    result: dict[str, Bone] = {}
    for bone in skin_bones.values():
        if not bone.name:
            continue
        prior = result.get(bone.name)
        if prior is None:
            result[bone.name] = bone
            continue
        if prior.block is not None:
            prior = result[bone.name] = Bone(bone.name, prior.weights.copy())
        prior.add_weights(bone.weights.items())
    return result


def _skin_palette(shape, bones):
    # PyNifly's index getter is for BSGeometry, where buffer units differ.
    # Only the unambiguous, named SSE skin transform is in NIF units.
    # Raw shape vertices already live in skin space. Applying global_to_skin here
    # would offset meshes whose bind space differs from the skeleton's root.
    getter = getattr(shape, "get_shape_skin_to_bone", None)
    if not getter or not bones or len({b.name for b in bones.values()}) != len(bones):
        return {}
    palette = {}
    for bone in bones.values():
        if not bone.weights:
            continue
        if not bone.node_name or bone.wrapper_labels != (bone.name,):
            return {}
        try:
            buf = getter(bone.name)
            if buf is None or not buf.scale > 0:
                return {}
            transform = nif_matrix(buf)
        except (AttributeError, TypeError, ValueError, OSError):
            return {}
        if not np.isfinite(transform).all():
            return {}
        palette[bone.name] = transform
    return palette


class BodyModel:
    """The whole mesh: the set of shapes read out of one file."""

    def __init__(self, path: Path, shapes: dict[str, Shape]):
        self.path = Path(path)
        self.source_sha256: str | None = None
        self.shapes = shapes
        self.rest_nodes: dict[int, MeshRestNode] = {}
        self.scene_root: int | None = None
        self.scene_graph_issues: tuple[str, ...] = ()
        self.duplicate_shape_names: set[str] = set()
        # None means unread; an empty tuple means that no declaration was found.
        self.fsmp_bindings: tuple[str, ...] | None = None
        self.body_tri_bindings: tuple[str, ...] | None = None

    @classmethod
    def from_nif(cls, path, cfg: Config | None = None) -> "BodyModel":
        cfg = cfg or Config()
        pynifly = load_nifly(cfg)
        path = Path(path)
        if not file_exists(path):
            raise FileNotFoundError(t("model.noMeshFile", path=path))
        with open(path, "rb") as stream:
            loaded_digest = file_digest(stream, "sha256").hexdigest()
        nif = open_nif(pynifly, path)
        shapes: dict[str, Shape] = {}
        duplicate_shape_names: set[str] = set()
        with reading_nif(path):
            graph_limit = cfg["visibilityGraphLimit"]
            graph = read_nif_scene_graph(nif, pynifly, nif.shapes, graph_limit)
            visibility = read_file_visibility(nif, pynifly, graph_limit, graph=graph)
            fsmp_bindings = _read_fsmp_bindings(nif, pynifly, graph, graph_limit)
            body_tri_bindings = _read_string_bindings(nif, pynifly, graph, graph_limit, BODY_TRI_KEY)
            for s in nif.shapes:
                verts = np.asarray(s.verts, dtype=np.float32).reshape(-1, 3)
                tris = np.asarray(s.tris, dtype=np.int32).reshape(-1, 3)
                normals = (np.asarray(s.normals, dtype=np.float32).reshape(-1, 3)
                           if s.normals else None)
                uvs = texture_coordinates(s)
                skin_bones = _skin_bones(s, graph)
                if skin_bones:
                    bones = _skin_bones_by_name(skin_bones)
                else:
                    bones = {name: Bone(name, dict(pairs))
                             for name, pairs in (s.bone_weights or {}).items()}
                textures = [tex for tex in (s.textures.values()
                                            if hasattr(s, "textures") else []) if tex]
                shape = Shape(s.name, verts, tris, normals, uvs, bones, textures)
                shape.skin_bones = skin_bones
                shape.skin_to_bone = _skin_palette(s, skin_bones)
                pr = getattr(s, "properties", None)
                if getattr(pr, "skinInstanceID", 0xFFFFFFFF) not in (-1, 0xFFFFFFFF):
                    shape.has_skin = True
                if pr is not None and hasattr(pr, "boundingSphereRadius"):
                    shape.bound = Sphere(list(pr.boundingSphereCenter),
                                         float(pr.boundingSphereRadius))
                shape.block = int(getattr(s, "id", -1))
                shape.file_visibility = deepcopy(visibility.get(
                    shape.block, unknown_visibility(shape.block, "shape-unresolved")))
                if s.name in shapes:
                    duplicate_shape_names.add(s.name)
                shapes[s.name] = shape
            rest_nodes = _mesh_rest_nodes(nif, pynifly, graph)
            with open(path, "rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != loaded_digest:
                    raise ValueError(t("workspace.stale"))
        model = cls(path, shapes)
        model.source_sha256 = loaded_digest
        model.duplicate_shape_names = duplicate_shape_names
        model.fsmp_bindings = fsmp_bindings
        model.body_tri_bindings = body_tri_bindings
        model.rest_nodes = rest_nodes
        model.scene_root = graph.root
        model.scene_graph_issues = tuple(graph.issues)
        return model

    @property
    def vertex_count(self) -> int:
        return sum(s.vertex_count for s in self.shapes.values())

    def shape(self, name: str) -> Shape:
        if name not in self.shapes:
            raise KeyError(t("model.noShape", name=name,
                             have=", ".join(sorted(self.shapes))))
        return self.shapes[name]

    def shape_names(self) -> list[str]:
        return sorted(self.shapes)

    def bone_names(self) -> list[str]:
        return sorted({name for shape in self.shapes.values() for name in shape.bones})

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        if not self.vertex_count:
            return np.zeros(3, np.float32), np.zeros(3, np.float32)
        lo = np.array([np.inf] * 3, np.float32)
        hi = np.array([-np.inf] * 3, np.float32)
        for s in self.shapes.values():
            if s.vertex_count:
                a, b = s.bounds()
                lo = np.minimum(lo, a)
                hi = np.maximum(hi, b)
        return lo, hi

    def bone_points(self, needle: str, exact: bool = False,
                    shape: str | None = None) -> np.ndarray:
        """The vertices of every shape (or of one) held by bones with such a name."""
        names = [shape] if shape else self.shape_names()
        chunks = []
        for n in names:
            s = self.shape(n)
            idx = s.bone_vertices(needle, exact)
            if idx.size:
                chunks.append(s.verts[idx])
        return np.vstack(chunks) if chunks else np.zeros((0, 3), dtype=np.float32)

    def __repr__(self) -> str:
        return "BodyModel(%r, shapes=%d, vertices=%d)" % (
            self.path.name, len(self.shapes), self.vertex_count)
