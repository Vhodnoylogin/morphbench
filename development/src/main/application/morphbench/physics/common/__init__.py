"""Source bounds and field storage shared by the three physics readers."""
import re

from ...common.i18n import t


def validate_source_name(name: str) -> str:
    """Accept only a display basename, never a filesystem or virtual path."""
    if (type(name) is not str or name in (".", "..") or not name.strip()
            or not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]{1,255}', name)):
        raise ValueError(t("physicsw.document"))
    return name


def new_document(kind, text, max_chars, max_fields, **extra):
    """Start a bounded source document. Adapters only add format-specific metadata."""
    if (not isinstance(text, str) or type(max_chars) is not int or type(max_fields) is not int
            or max_chars <= 0 or max_fields <= 0 or len(text) > max_chars):
        raise ValueError(t("physicsw.size"))
    return {"kind": kind, "text": text, "fields": [], "groups": [], "records": [],
            "warnings": [], **extra}
