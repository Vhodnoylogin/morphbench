"""BodySlide version 1 OSD data. Only referenced XYZ records enter the editor."""
from __future__ import annotations

from struct import Struct
import numpy as np

from ..common.i18n import t
from . import Morph
from .fields import sparse

_HEADER = Struct("<4sII")
_COUNT = Struct("<H")
_ROW = np.dtype([("index", "<u2"), ("xyz", "<f4", (3,))])


def build_offsets(delta):
    """BodySlide 6.2 DiffData clamps each OSD component on load. Keep the source intact."""
    values = np.asarray(delta, dtype=np.float32)
    return np.where(np.abs(values) < np.float32(.0001), np.float32(0), values)


def trip_offsets(values):
    """Predict the shared TRIP field after deleting zaps and truncating to int16."""
    step = np.abs(values).max(initial=0) / np.float32(32767)
    return np.trunc(values / step) * step if step else values


def records(blob):
    if len(blob) < _HEADER.size:
        raise ValueError(t("fields.osdShort"))
    sig, version, count = _HEADER.unpack_from(blob)
    if sig != b"\0DSO" or version != 1:
        raise ValueError(t("fields.osdFormat"))
    fields, pos = {}, _HEADER.size
    for _ in range(count):
        if pos >= len(blob):
            raise ValueError(t("fields.osdPartial"))
        size = blob[pos]
        pos += 1
        if not size or pos + size + 2 > len(blob):
            raise ValueError(t("fields.osdName"))
        key = blob[pos:pos + size]
        pos += size
        length, = _COUNT.unpack_from(blob, pos)
        pos += _COUNT.size
        end = pos + length * _ROW.itemsize
        if key in fields or b"\0" in key or end > len(blob):
            raise ValueError(t("fields.osdData"))
        fields[key] = np.frombuffer(blob, _ROW, length, pos)
        pos = end
    if pos != len(blob):
        raise ValueError(t("fields.osdTrailing"))
    return fields


def read_field(table, key, shape, morph, count):
    rows = table.get(key.encode("utf-8"))
    if rows is None:
        raise ValueError(t("fields.osdMissing", shape=shape, morph=morph))
    ids = rows["index"]
    if (count > 65536 or (len(ids) and ids.max() >= count) or len(np.unique(ids)) != len(ids)
            or not np.isfinite(rows["xyz"]).all()):
        raise ValueError(t("fields.osdMismatch", shape=shape, morph=morph))
    keep = rows["xyz"].any(axis=1)
    return Morph(morph, shape, ids[keep], rows["xyz"][keep])


def encode(fields):
    """Write only the replacement records in a new archive."""
    result = bytearray(_HEADER.pack(b"\0DSO", 1, len(fields)))
    for key, delta in fields.items():
        raw = key.encode("utf-8")
        if not 1 <= len(raw) <= 255 or b"\0" in raw or len(delta) > 65536:
            raise ValueError(t("fields.osdSize"))
        idx, xyz = sparse(delta)
        if len(idx) > 65535:
            raise ValueError(t("fields.osdRows", item=key))
        rows = np.empty(len(idx), dtype=_ROW)
        rows["index"], rows["xyz"] = idx, xyz
        result.extend(bytes([len(raw)]) + raw + _COUNT.pack(len(idx)) + rows.tobytes())
    return bytes(result)
