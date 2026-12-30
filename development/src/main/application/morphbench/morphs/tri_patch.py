"""Patch selected TRI records without round-tripping their neighbours or UV data."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from struct import pack, unpack_from

import numpy as np

from ..common.i18n import t
from . import trip


def _face(data, editor):
    # Only complete FRTRI003 difference morphs have a fixed int16 grid. Leave
    # stat morphs and their auxiliary vertex table untouched.
    invalid = ValueError(t("fields.faceLayout"))
    if len(data) < 64:
        raise invalid
    n, faces, quads, labels, points, uv, flags, count, _, extra, *rest = unpack_from("<14I", data, 8)
    names = [shape for shape, fields in editor.base.items() if fields]
    if (len(names) != 1 or any((quads, labels, points, *rest)) or flags != 1
            or n != len(editor.meshes[names[0]].points) or uv != n):
        raise invalid
    pos = 64 + 12 * (n + extra) + 24 * faces + 8 * uv
    fields = {}
    for _ in range(count):
        if pos + 4 > len(data):
            raise invalid
        size, = unpack_from("<I", data, pos)
        pos += 4
        end = pos + size
        if size < 2 or end + 4 + 6 * n > len(data) or data[end - 1]:
            raise invalid
        key = data[pos:end - 1].decode("iso-8859-15")
        if key in fields or "\0" in key:
            raise invalid
        pos = end + 4
        rows = np.frombuffer(data, "<i2", 3 * n, pos).reshape(n, 3)
        fields[key] = (pos, unpack_from("<f", data, end)[0], rows)
        pos += 6 * n
    return {names[0]: fields}


def _patch(editor, shape, name, block, body):
    start, scale, rows = block
    before = editor.delta(shape, name, source=True)
    after = editor.delta(shape, name)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError(t("fields.triScale", item=name))
    # Keep the original order, explicit zero rows and every unedited integer.
    if body:
        indices = rows["index"]
        if len(indices) and (indices.max() >= len(before) or len(np.unique(indices)) != len(indices)):
            raise ValueError(t("fields.offsets", shape=shape, morph=name))
        added = np.flatnonzero(after.any(axis=1))
        added = np.setdiff1d(added, indices, assume_unique=True)
        if len(rows) + len(added) > 65535 or (len(added) and added[-1] > 65535):
            raise ValueError(t("fields.triRows"))
        packed = np.zeros(len(rows) + len(added), trip.ROW)
        packed[:len(rows)] = rows
        packed["index"][len(rows):] = added
        before, after = before[packed["index"]], after[packed["index"]]
        values = packed["xyz"]
    else:
        packed = values = rows.copy()
    changed = before != after
    scaled = np.rint(after[changed] / scale)
    if np.any((scaled < -32768) | (scaled > 32767)):
        raise ValueError(t("fields.triScale", item=name))
    if np.any((scaled == 0) & (after[changed] != 0)):
        raise ValueError(t("fields.triSmall", item=name))
    values[changed] = scaled
    error = float(np.abs(scaled * scale - after[changed]).max(initial=0))
    payload = packed.tobytes()
    if body:
        return start - 2, start + rows.nbytes, pack("<H", len(packed)) + payload, error
    return start, start + rows.nbytes, payload, error


def patch(editor):
    """Return the patched file and its measured encoding error. Never write in place."""
    if not editor.changed:
        raise ValueError(t("fields.editFirst"))
    if not editor._tri_path:
        raise ValueError(t("fields.builtOnly"))
    editor.check_files()
    path = editor._tri_path
    data = path.read_bytes()
    if sha256(data).hexdigest() != editor.identity["sources"]["triSha256"]:
        raise ValueError(t("fields.changed", file=path.name))
    body = data[:4] in (b"PIRT", b"\0IRT")
    if body:
        records = trip.xyz(BytesIO(data), path, raw=True)
    elif data.startswith(b"FRTRI003"):
        records = _face(data, editor)
    else:
        raise ValueError(t("fields.builtOnly"))
    patches = []
    for shape, name in editor.changed:
        block = records.get(shape, {}).get(name)
        if block is None:
            raise ValueError(t("fields.triExisting", shape=shape, item=name))
        patches.append(_patch(editor, shape, name, block, body))
    result = bytearray()
    cursor = 0
    for start, end, payload, _ in sorted(patches):
        result.extend(data[cursor:start])
        result.extend(payload)
        cursor = end
    result.extend(data[cursor:])
    if result == data:
        raise ValueError(t("fields.triUnchanged"))
    editor.check_files()
    return bytes(result), {"fields": len(patches), "maxEncodingError": max(p[-1] for p in patches),
                           "sha256": sha256(result).hexdigest()}
