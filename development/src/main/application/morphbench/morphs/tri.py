from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from struct import error as StructError, unpack

import numpy as np

from ..common.i18n import t
from ..common.mesh import triangle_key as _triangle_key
from .morph import Morph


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


def _trip_xyz(file, path):
    """Read exactly the XYZ block. The following UV block is an independent stream."""
    stream = _TriStream(file)
    row = np.dtype([("index", "<u2"), ("xyz", "<i2", (3,))])

    def key(owner):
        raw = stream.read(stream.read(1)[0])
        # BodySlide 6 writes the UTF-8 bytes of the OSP name. Older exporters
        # also produced single-byte names. TRIP has no per-file encoding flag.
        try:
            value = raw.decode("utf-8")
        except UnicodeDecodeError:
            value = raw.decode("iso-8859-15")
        if value in owner or not value or "\0" in value:
            raise ValueError
        return value

    result = {}
    try:
        if stream.read(4) not in (b"PIRT", b"\0IRT"):
            raise ValueError
        for _ in range(int.from_bytes(stream.read(2), "little")):
            shape = key(result)
            result[shape] = fields = {}
            for _ in range(int.from_bytes(stream.read(2), "little")):
                name = key(fields)
                scale, size = unpack("<fH", stream.read(6))
                rows = np.frombuffer(stream.read(size * row.itemsize), row)
                with np.errstate(over="raise", invalid="raise", under="ignore"):
                    delta = rows["xyz"].astype(np.float32) * np.float32(scale)
                if not math.isfinite(scale) or not np.isfinite(delta).all():
                    raise ValueError
                keep = delta.any(axis=1)
                fields[name] = Morph(name, shape, rows["index"][keep].astype(np.int32), delta[keep])
    except (ValueError, EOFError, StructError, FloatingPointError) as error:
        raise ValueError(t("model.unreadableTri", path=path)) from error
    return result
