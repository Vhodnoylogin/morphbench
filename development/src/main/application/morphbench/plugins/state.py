"""Plugin JSON state. Only encoded messages have a wire-byte limit."""
from __future__ import annotations

from ..common.documents import copy_json, strict_json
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


def validate_state(value, *, max_bytes: int, max_depth: int):
    """Validate and detach in one traversal. Repeated references become independent."""
    state_limits(max_bytes, max_depth)
    return _copy(value, max_depth)


def _copy(value, max_depth):
    try:
        return copy_json(value, max_depth=max_depth)
    except OverflowError:
        raise AddonError("limitExceeded", t("err.addonParams")) from None
    except (ValueError, RecursionError):
        raise _invalid() from None


def decode_state(data: str, *, max_bytes: int, max_depth: int):
    """Bound the exact UTF-8 text before parsing."""
    if type(data) is not str:
        raise _invalid()
    state_limits(max_bytes, max_depth)
    try:
        _check_bound(len(data.encode("utf-8")), max_bytes)
        value = strict_json(data)
    except AddonError:
        raise
    except (ValueError, RecursionError):
        raise _invalid() from None
    return _copy(value, max_depth)
