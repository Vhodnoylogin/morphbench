"""Named morphs: vertex offsets kept under the name of a slider.

There are two formats, and PyNifly's own modules read both: TRIP (`PIRT`), which is what
body morphs live in, and FRTRI, the face one. Nothing is parsed here. This layer only turns
what PyNifly hands back into `Morph` objects and files them by shape and by slider name.

Which of the two a file holds is decided by its first bytes, not by its name: both arrive
as `.tri`, and a file that is neither is refused by its header instead of being mis-read.

The two formats do not store the same thing, and that difference is levelled out here.
TRIP already holds offsets - a vertex number and the shift applied to it. FRTRI holds whole
vertex clouds, one per morph, and keeps the unmoved one under the name `Basis`; the offset
is the difference against that cloud, and a shift shorter than `frtriEpsilon` is the file's
own rounding rather than a movement, or every vertex of the mesh would count as moved.

Two things here look like mistakes and are not. A morph that moves no vertex at all is kept
rather than dropped: it is in the file, it takes a value and it reads back, so only a tool
that shows it can tell its owner that the slider does nothing. And a vertex number past the
end of the shape is clipped rather than raised on: it means the morph file was built against
a different mesh, and falling over in the middle of a report is worse than a short answer.
"""
from __future__ import annotations

import importlib.util
import math
from hashlib import file_digest
from pathlib import Path
from struct import error as StructError

import numpy as np

from ..common.bounds import vector_lengths, vertex_rows
from ..config import Config
from ..common.environment import file_exists
from ..common.i18n import t


def select_preset_state(nif, tri, valid, prior, candidate):
    """Publish the candidate only when every gate passes, else roll back to prior."""
    return candidate if nif == tri == valid == 1 else prior


class SliderState:
    """Detached staging of the complete coefficient vector."""

    @staticmethod
    def stage(session, values, replace):
        staged = {} if replace else session.sliders()
        if not values:
            return staged
        session._require_morphs()
        names = _unordered_names(session.morph_set, values)
        for name, value in values.items():
            if name not in names:
                raise KeyError(t("core.noSlider", name=name))
            try:
                amount = float(value)
            except (TypeError, ValueError, OverflowError):
                raise ValueError(t("core.invalidSliderValue", name=name)) from None
            if not math.isfinite(amount):
                raise ValueError(t("core.invalidSliderValue", name=name))
            with np.errstate(over="ignore"):
                if not np.isfinite(np.float32(amount)):
                    raise ValueError(t("core.sliderFloat", name=name))
            if amount == 0:
                staged.pop(name, None)
            else:
                staged[name] = amount
        if staged and list(staged.items()) != list(session._sliders.items()):
            try:
                with np.errstate(over="raise", invalid="raise"):
                    if any(not np.isfinite(session._deformed(shape, staged)).all()
                           for shape in session.model.shape_names()):
                        raise ValueError(t("core.sliderGeometry"))
            except FloatingPointError:
                raise ValueError(t("core.sliderGeometry")) from None
        return staged

    @staticmethod
    def restore(session, values, nif, tri):
        candidate = SliderState.stage(session, values, True)
        return select_preset_state(nif, tri, 1, session._sliders, candidate)


def _module(name: str, path: Path):
    """The `tri` package cannot be imported whole: its `__init__` pulls in bpy, which does
    not exist outside Blender. The parsers themselves do not depend on bpy, so they are
    loaded from their files."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _TriStream:
    """Give the SDK exact reads and bound header-supplied sizes to available bytes."""

    def __init__(self, stream):
        self.stream = stream
        self.name = stream.name
        self.length = stream.seek(0, 2)
        stream.seek(0)

    def read(self, count):
        if count < 0 or count > self.length - self.stream.tell():
            raise EOFError
        data = self.stream.read(count)
        if len(data) != count:
            raise EOFError
        return data

    def seek(self, offset, whence=0):
        return self.stream.seek(offset, whence)


def _read_tri(reader, stream, path):
    try:
        tri = reader.from_file(_TriStream(stream))
    except (EOFError, IndexError, StructError, ValueError) as error:
        raise ValueError(t("model.unreadableTri", path=path)) from error
    if tri is None:
        raise ValueError(t("model.unreadableTri", path=path))
    return tri


def _triangle_key(triangles):
    """Indexed topology independent of face ordering and winding."""
    ordered = np.sort(np.asarray(triangles, dtype=np.int64).reshape(-1, 3), axis=1)
    return ordered[np.lexsort(ordered.T[::-1])]


def _face_shape_name(stem, model, vertex_count, faces):
    """FRTRI has one anonymous stream. Pair it by name or unique indexed topology."""
    if model is None:
        return stem
    candidates = [shape for name, shape in model.shapes.items()
                  if shape.vertex_count == vertex_count and name not in model.duplicate_shape_names]
    if faces is None or len(faces) == 0:
        return stem if any(shape.name == stem for shape in candidates) else None
    topology = _triangle_key(faces)
    matches = [shape.name for shape in candidates if shape.triangle_count == len(topology)
               and np.array_equal(_triangle_key(shape.tris), topology)]
    if stem in matches:
        return stem
    return matches[0] if len(matches) == 1 else None


def _offset_rows(indices: np.ndarray, count: int) -> slice | np.ndarray:
    """Select matching index and offset rows. The usual full slice needs no copies."""
    return indices < count if indices.size and indices.max() >= count else slice(None)


class Morph:
    """One slider on one shape of the mesh: which vertices it moves, and by how much."""

    __slots__ = ("name", "shape_name", "indices", "offsets")

    def __init__(self, name: str, shape_name: str,
                 indices: np.ndarray, offsets: np.ndarray):
        self.name = name
        self.shape_name = shape_name
        self.indices = indices
        self.offsets = offsets

    @property
    def vertex_count(self) -> int:
        return int(self.indices.shape[0])

    @property
    def is_empty(self) -> bool:
        """An empty morph is a quiet breakage: it is in the file, it takes a value and
        reads back by the same number - and yet it moves not a single vertex."""
        return self.vertex_count == 0

    def lengths(self, *, mask: np.ndarray | None = None) -> np.ndarray:
        """Return Float64 lengths of all offsets or only those selected by a mask."""
        if self.is_empty:
            return np.zeros(0, dtype=np.float64)
        offsets = self.offsets if mask is None else self.offsets[mask]
        # Square in Float64 to preserve both ends of the Float32 input range.
        return vector_lengths(offsets.astype(np.float64, copy=False))

    @property
    def max_shift(self) -> float:
        lens = self.lengths()
        return float(lens.max()) if lens.size else 0.0

    @property
    def mean_shift(self) -> float:
        lens = self.lengths()
        return float(lens.mean()) if lens.size else 0.0

    def apply(self, verts: np.ndarray, amount: float = 1.0) -> np.ndarray:
        """A new cloud of vertices; the one passed in is left alone."""
        if self.is_empty or amount == 0.0:
            return verts
        out = verts.copy()
        self.accumulate(out, amount)
        return out

    def accumulate(self, out: np.ndarray, amount: float) -> None:
        """Add offsets to a caller-owned buffer, clipping larger source meshes."""
        if self.is_empty or amount == 0.0:
            return
        rows = _offset_rows(self.indices, len(out))
        indices = self.indices[rows]
        # Gather before writing so a repeated index still uses the last offset.
        moved = vertex_rows(out, indices)
        moved += self.offsets[rows] * np.float32(amount)
        out[indices] = moved

    def region(self, shape) -> tuple[np.ndarray, np.ndarray] | None:
        """Whereabouts on the body the vertices this morph moves lie."""
        if self.is_empty:
            return None
        return shape.bounds(self.indices)

    def __repr__(self) -> str:
        return "Morph(%r/%r, vertices=%d, max=%.2f)" % (
            self.shape_name, self.name, self.vertex_count, self.max_shift)


class MorphSet:
    """A whole morph file: its morphs, laid out by shape of the mesh."""

    def __init__(self, path: Path, kind: str, by_shape: dict[str, dict[str, Morph]]):
        self.path = Path(path)
        self.kind = kind
        self.by_shape = by_shape
        self.source_sha256: str | None = None

    @classmethod
    def from_file(cls, path, cfg: Config | None = None, *, model=None) -> "MorphSet":
        cfg = cfg or Config()
        path = Path(path)
        if not file_exists(path):
            raise FileNotFoundError(t("model.noMorphFile", path=path))
        tri_dir = cfg.pynifly_root() / "tri"
        with open(path, "rb") as f:
            head = f.read(8)
            f.seek(0)
            digest = file_digest(f, "sha256").hexdigest()
            if head[:4] in (b"PIRT", b"\0IRT"):
                kind = "TRIP"
                reader = _module("_mb_tripfile", tri_dir / "tripfile.py").TripFile
            elif head == b"FRTRI003":
                kind = "FRTRI"
                reader = _module("_mb_trifile", tri_dir / "trifile.py").TriFile
            else:
                raise ValueError(t("model.notTriFile", path=path, head=head))
            tri = _read_tri(reader, f, path)

        by_shape: dict[str, dict[str, Morph]] = {}
        if kind == "TRIP":
            for shape_name, morphs in tri.shapes.items():
                slot = by_shape.setdefault(shape_name, {})
                for morph_name, pairs in morphs.items():
                    if pairs:
                        idx = np.fromiter((p[0] for p in pairs), dtype=np.int32, count=len(pairs))
                        off = np.array([p[1] for p in pairs], dtype=np.float32)
                    else:
                        idx = np.zeros(0, dtype=np.int32)
                        off = np.zeros((0, 3), dtype=np.float32)
                    slot[morph_name] = Morph(morph_name, shape_name, idx, off)
        else:
            # TriFile hands the morphs back as ABSOLUTE vertex positions and keeps the base
            # under the name Basis. The offset is the difference against that base; Basis
            # is not a slider.
            base = np.asarray(tri.morphs.get("Basis", tri.vertices),
                              dtype=np.float32).reshape(-1, 3)
            shape_name = _face_shape_name(path.stem, model, len(base), getattr(tri, "faces", None))
            if shape_name is not None:
                slot = by_shape.setdefault(shape_name, {})
                morphs = dict(tri.morphs)
                for name, verts in (getattr(tri, "modmorphs", None) or {}).items():
                    # A partial morph with the name of a full one goes beside it, not over it.
                    while name in morphs:
                        name += " (mod)"
                    morphs[name] = verts
                epsilon = float(cfg["frtriEpsilon"])
                for morph_name, verts in morphs.items():
                    if morph_name == "Basis":
                        continue
                    arr = np.asarray(verts, dtype=np.float32).reshape(-1, 3)
                    n = min(arr.shape[0], base.shape[0])
                    delta = arr[:n] - base[:n]
                    keep = np.linalg.norm(delta, axis=1) > epsilon
                    idx = np.nonzero(keep)[0].astype(np.int32)
                    slot[morph_name] = Morph(morph_name, shape_name, idx, delta[keep])
        with open(path, "rb") as f:
            if file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(t("workspace.stale"))
        result = cls(path, kind, by_shape)
        result.source_sha256 = digest
        return result

    def _name_set(self, requested=None) -> set[str]:
        """Snapshot current keys, optionally restricting membership work to a short query."""
        seen = set()
        # Never consume an iterator or invoke a custom key before validation.
        limit = 4 * len(requested) if type(requested) in (dict, list) else None
        plain_names = None
        for shape in self.by_shape.values():
            # Copying the dictionary keys is cheaper when the query approaches their size.
            if limit is not None and type(shape) is dict and len(shape) > limit:
                if plain_names is None:
                    plain_names = all(type(n) is str for n in requested)
                if plain_names:
                    seen.update(shape.keys() & requested)
                    continue
            seen.update(shape)
        return seen

    def names(self) -> list[str]:
        # Preserve sorted runs from the TRI while removing duplicates across shapes.
        ordered = {}
        for shape in self.by_shape.values():
            ordered.update(shape if type(shape) is dict else dict.fromkeys(shape))
        return sorted(ordered)

    def shape_names(self) -> list[str]:
        return sorted(self.by_shape)

    def get(self, shape_name: str, morph_name: str) -> Morph | None:
        return self.by_shape.get(shape_name, {}).get(morph_name)

    def for_morph(self, morph_name: str) -> dict[str, Morph]:
        """Every shape of the mesh this slider touches. It shows whether an outer layer
        follows the skin beneath it, and with what amplitude."""
        return {shape: morphs[morph_name]
                for shape, morphs in self.by_shape.items() if morph_name in morphs}

    def empty(self) -> list[Morph]:
        return [m for morphs in self.by_shape.values()
                for m in morphs.values() if m.is_empty]

    def __repr__(self) -> str:
        return "MorphSet(%r, %s, shapes=%d, sliders=%d)" % (
            self.path.name, self.kind, len(self.by_shape), len(_unordered_names(self)))


_DEFAULT_NAMES = MorphSet.names


def _unordered_names(morphs: MorphSet, requested=None) -> set[str] | list[str]:
    """Check requested names or count all names, including repeats in custom views."""
    names = morphs.names
    if getattr(names, "__func__", None) is _DEFAULT_NAMES and names.__self__ is morphs:
        return morphs._name_set(requested)
    return names() if requested is None else set(names())
