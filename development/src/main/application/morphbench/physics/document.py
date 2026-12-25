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
from .cbpc import _cbpc
from .fsmp import _xml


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
    if (not isinstance(text, str) or type(max_chars) is not int or type(max_fields) is not int
            or max_chars <= 0 or max_fields <= 0 or len(text) > max_chars):
        raise ValueError(t("physicsw.size"))
    result = {"kind": aliases[kind.lower()], "text": text, "fields": [], "groups": [],
              "records": [], "warnings": []}
    if source_name is not None:
        from .workspace import validate_source_name
        result["sourceName"] = validate_source_name(source_name)
    newlines = [-1] + [match.start() for match in re.finditer("\n", text)]

    def group(label, **extra):
        ident = "g%d" % len(result["groups"])
        result["groups"].append({"id": ident, "label": label, **extra})
        return ident

    def field(start, end, owner, label, **extra):
        token = text[start:end]
        if token.lower() in ("nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
            result["warnings"].append({"code": "nonfinite", "message": t("physicsw.nonfinite"),
                                       "group": owner, "line": bisect.bisect_left(newlines, start)})
            return None
        if not NUMBER.fullmatch(token):
            return None
        value = float(token)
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
        _xml(text, result, group, field)
    else:
        _cbpc(text, result, group, field)
    return result
