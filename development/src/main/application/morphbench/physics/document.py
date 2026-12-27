"""Bounded, lossless format adapters for existing FSMP XML and CBPC TXT.

Only a decimal token's source span is editable. XML is validated without DTD/entity support,
then lexed to retain exact character positions; no serializer ever touches the input. Unknown
blocks, names, conditions and comments survive. Generic normalized records describe configured
limits; their arithmetic and static geometry belong to PhysicsWorkspace, below the facade.
"""
from __future__ import annotations

import bisect
import math
import re

from ..common.i18n import t
from ..common.numbers import NUMBER
from .common import new_document, validate_source_name


def parse_document(kind, text, *, max_chars=2_000_000, max_fields=20_000, source_name=None):
    """Normalize existing source without altering a character; reject oversized/unsafe input.

    Limits are parser resource ceilings, configurable by the caller. IDs are source-order IDs,
    stable for the lifetime of this imported document, not names (which need not be unique).
    An optional source basename is display metadata, separate from the original text.
    """
    if isinstance(kind, str) and kind.lower() == "ppb":
        from .havok.ppb import parse_document as parse_ppb
        return parse_ppb(text, max_chars=max_chars, max_fields=max_fields)
    aliases = {"xml": "fsmp", "smp": "fsmp", "fsmp": "fsmp", "txt": "cbpc", "cbpc": "cbpc"}
    if not isinstance(kind, str) or kind.lower() not in aliases:
        raise ValueError(t("physicsw.kind"))
    result = new_document(aliases[kind.lower()], text, max_chars, max_fields)
    if source_name is not None:
        result["sourceName"] = validate_source_name(source_name)
    newlines = [-1] + [match.start() for match in re.finditer("\n", text)]

    def group(label, **extra):
        ident = "g%d" % len(result["groups"])
        result["groups"].append({"id": ident, "label": label, **extra})
        return ident

    def field(start, end, owner, label, **extra):
        token = text[start:end]
        if NUMBER.fullmatch(token):
            value = float(token)
        elif re.fullmatch(r"[+-]?(?:nan|inf|infinity)", token.lower()):
            value = math.nan
        else:
            return None
        if not math.isfinite(value):
            result["warnings"].append({"code": "nonfinite", "message": t("physicsw.nonfinite"),
                                       "group": owner, "line": bisect.bisect_left(newlines, start)})
            return None
        if len(result["fields"]) >= max_fields:
            raise ValueError(t("physicsw.size"))
        ident = "f%d" % len(result["fields"])
        result["fields"].append({"id": ident, "group": owner, "label": label, "value": value,
                                  "start": start, "end": end,
                                  "line": bisect.bisect_left(newlines, start), **extra})
        return ident

    if result["kind"] == "fsmp":
        from .fsmp import _xml as parse
    else:
        from .cbpc import _cbpc as parse
    parse(text, result, group, field)
    return result
