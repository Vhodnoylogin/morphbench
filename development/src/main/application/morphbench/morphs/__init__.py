"""Load named displacements from TRIP XYZ or FRTRI face files.

The file header determines the format. Empty sliders remain addressable.
Reports clip larger meshes while editors require complete, unique rows.
"""
from __future__ import annotations

from hashlib import file_digest
from pathlib import Path

import numpy as np

from . import trip
from .tri import _face_shape_name, _module, _read_tri, _triangle_key, _TriStream
from .morph import Morph, _offset_rows
from .slider_state import SliderState, select_preset_state
from ..config import Config
from ..common.environment import file_exists, verify_source
from ..common.i18n import t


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
        with open(path, "rb") as f:
            head = f.read(8)
            f.seek(0)
            digest = file_digest(f, "sha256").hexdigest()
            if head[:4] in (b"PIRT", b"\0IRT"):
                kind = "TRIP"
                by_shape = trip.xyz(f, path)
            elif head == b"FRTRI003":
                kind = "FRTRI"
                reader = _module("_mb_trifile", cfg.pynifly_root() / "tri/trifile.py").TriFile
                tri = _read_tri(reader, f, path)
            else:
                raise ValueError(t("model.notTriFile", path=path, head=head))

        if kind == "FRTRI":
            by_shape = {}
            # TriFile hands the morphs back as ABSOLUTE vertex positions and keeps the base
            # under the name Basis. The offset is the difference against that base; Basis
            # is not a slider.
            base = np.asarray(tri.morphs.get("Basis", tri.vertices),
                              dtype=np.float64).reshape(-1, 3)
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
                    arr = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
                    n = min(arr.shape[0], base.shape[0])
                    # Subtract first. Rounding two absolute coordinates to float32
                    # can erase a small face movement on a large base coordinate.
                    delta = (arr[:n] - base[:n]).astype(np.float32)
                    keep = np.linalg.norm(delta, axis=1) > epsilon
                    idx = np.nonzero(keep)[0].astype(np.int32)
                    slot[morph_name] = Morph(morph_name, shape_name, idx, delta[keep])
        verify_source(path, digest)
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
