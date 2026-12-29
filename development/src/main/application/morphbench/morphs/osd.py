"""BodySlide version 1 OSD data. Only referenced XYZ records enter the editor."""
from __future__ import annotations

from struct import Struct
import numpy as np

from . import Morph
from .fields import sparse

_HEADER = Struct("<4sII")
_COUNT = Struct("<H")
_ROW = np.dtype([("index", "<u2"), ("xyz", "<f4", (3,))])


def records(blob):
    if len(blob) < _HEADER.size:
        raise ValueError("Truncated OSD")
    sig, version, count = _HEADER.unpack_from(blob)
    if sig != b"\0DSO" or version != 1:
        raise ValueError("Expected a BodySlide OSD v1 file")
    fields, pos = {}, _HEADER.size
    for _ in range(count):
        if pos >= len(blob):
            raise ValueError("Truncated OSD record")
        size = blob[pos]
        pos += 1
        if not size or pos + size + 2 > len(blob):
            raise ValueError("Invalid OSD name")
        key = blob[pos:pos + size]
        pos += size
        length, = _COUNT.unpack_from(blob, pos)
        pos += _COUNT.size
        end = pos + length * _ROW.itemsize
        if key in fields or b"\0" in key or end > len(blob):
            raise ValueError("Ambiguous or truncated OSD data")
        fields[key] = np.frombuffer(blob, _ROW, length, pos)
        pos = end
    if pos != len(blob):
        raise ValueError("Unexpected OSD trailer")
    return fields


def read_field(table, key, shape, morph, count):
    rows = table.get(key.encode("utf-8"))
    if rows is None:
        raise ValueError(f"Missing OSD data for {shape} / {morph}")
    ids = rows["index"]
    if (count > 65536 or (len(ids) and ids.max() >= count) or len(np.unique(ids)) != len(ids)
            or not np.isfinite(rows["xyz"]).all()):
        raise ValueError(f"OSD and NIF do not match for {shape} / {morph}")
    keep = rows["xyz"].any(axis=1)
    return Morph(morph, shape, ids[keep], rows["xyz"][keep])


def encode(fields):
    """Write only the replacement records in a new archive."""
    result = bytearray(_HEADER.pack(b"\0DSO", 1, len(fields)))
    for key, delta in fields.items():
        raw = key.encode("utf-8")
        if not 1 <= len(raw) <= 255 or b"\0" in raw or len(delta) > 65536:
            raise ValueError("Invalid OSD name or mesh size")
        idx, xyz = sparse(delta)
        if len(idx) > 65535:
            raise ValueError(f"Too many nonzero rows for OSD v1: {key}")
        rows = np.empty(len(idx), dtype=_ROW)
        rows["index"], rows["xyz"] = idx, xyz
        result.extend(bytes([len(raw)]) + raw + _COUNT.pack(len(idx)) + rows.tobytes())
    return bytes(result)
