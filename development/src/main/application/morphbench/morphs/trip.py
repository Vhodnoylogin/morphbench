"""Skyrim body morph records. The UV section after XYZ is independent."""
from __future__ import annotations

import math
from struct import error as StructError, unpack

import numpy as np

from ..common.i18n import t

ROW = np.dtype([("index", "<u2"), ("xyz", "<i2", (3,))])


def _name(file, owner):
    size = file.read(1)[0]
    raw = file.read(size)
    # BodySlide 6 writes UTF-8. Older tools also wrote single-byte names.
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError:
        value = raw.decode("iso-8859-15")
    if len(raw) != size or not value or "\0" in value or value in owner:
        raise ValueError
    return value


def xyz(file, path, *, raw=False):
    """Read decoded fields or locate original integer rows for selective editing."""
    from . import Morph

    result = {}
    try:
        file.seek(0)
        if file.read(4) not in (b"PIRT", b"\0IRT"):
            raise ValueError
        for _ in range(unpack("<H", file.read(2))[0]):
            shape = _name(file, result)
            result[shape] = fields = {}
            for _ in range(unpack("<H", file.read(2))[0]):
                name = _name(file, fields)
                scale, size = unpack("<fH", file.read(6))
                start = file.tell()
                rows = np.frombuffer(file.read(size * ROW.itemsize), ROW, size)
                if not math.isfinite(scale):
                    raise ValueError
                if raw:
                    fields[name] = (start, scale, rows)
                    continue
                with np.errstate(over="raise", invalid="raise", under="ignore"):
                    delta = rows["xyz"].astype(np.float32) * np.float32(scale)
                if not np.isfinite(delta).all():
                    raise ValueError
                keep = delta.any(axis=1)
                fields[name] = Morph(name, shape, rows["index"][keep].astype(np.int32), delta[keep])
    except (ValueError, IndexError, StructError, FloatingPointError) as error:
        raise ValueError(t("model.unreadableTri", path=path)) from error
    return result
