"""Plugin JSON state. Only encoded messages have a wire-byte limit."""
from __future__ import annotations

import json
import math

from ..common.i18n import t
from .error import AddonError


def state_limits(max_bytes: int, max_depth: int) -> dict:
    limits = {"maxBytes": max_bytes, "maxDepth": max_depth}
    if any(type(value) is not int or value <= 0 for value in limits.values()):
        raise AddonError("invalidLimits", t("err.addonLimits"))
    return limits


def _invalid():
    return AddonError("invalidState", t("err.addonParams"))


def _check_bound(size, maximum):
    if size > maximum:
        raise AddonError("limitExceeded", t("err.addonParams"))


def _text(value):
    if type(value) is not str:
        raise _invalid()
    value.encode("utf-8")
    return value


def validate_state(value, *, max_bytes: int, max_depth: int):
    """Validate and detach in one traversal. Repeated references become independent."""
    state_limits(max_bytes, max_depth)
    ancestors = set()

    def copy(item, depth):
        _check_bound(depth, max_depth)
        if item is None or type(item) is bool:
            return item
        if type(item) is str:
            return _text(item)
        if type(item) in (int, float) and math.isfinite(item):
            return item
        if type(item) not in (list, dict) or id(item) in ancestors:
            raise _invalid()
        ancestors.add(id(item))
        if type(item) is dict:
            result = {_text(k): copy(v, depth + 1) for k, v in item.items()}
        else:
            result = [copy(v, depth + 1) for v in item]
        ancestors.remove(id(item))
        return result

    try:
        return copy(value, 0)
    except (OverflowError, UnicodeError, RecursionError):
        raise _invalid() from None


def decode_state(data: str, *, max_bytes: int, max_depth: int):
    """Bound the exact UTF-8 text before parsing."""
    if type(data) is not str:
        raise _invalid()
    state_limits(max_bytes, max_depth)
    try:
        _check_bound(len(data.encode("utf-8")), max_bytes)
        value = json.loads(data)
    except AddonError:
        raise
    except (ValueError, RecursionError):
        raise _invalid() from None
    return validate_state(value, max_bytes=max_bytes, max_depth=max_depth)
