"""Number grammar, finite values and precision shared by importers and geometry."""
from decimal import Decimal
from sys import float_info
import math
import re
import struct

from .i18n import t

DECIMAL = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NUMBER = re.compile(DECIMAL + r"\Z", re.ASCII)
NUMBERS = re.compile(DECIMAL, re.ASCII)
FLOAT_MAX = float.fromhex("0x1.fffffep+127")
_PROVIDER_FLOAT = struct.Struct("<f")


def is_number(value):
    """Check finite numbers without converting arbitrarily large Python integers to float."""
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and -float_info.max <= value <= float_info.max)


def finite_number(value):
    if not is_number(value):
        raise ValueError(t("physicsw.finite"))
    return float(value)


def float32(value):
    try:
        return _PROVIDER_FLOAT.unpack(_PROVIDER_FLOAT.pack(value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def numeric_tokens(text, separators):
    """Return numeric spans only when the source separates adjacent numbers."""
    tokens = list(NUMBERS.finditer(text))
    cursor = 0
    for index, token in enumerate(tokens):
        gap = text[cursor:token.start()]
        if gap.strip(separators) or (index and not gap):
            return []
        cursor = token.end()
    return [] if text[cursor:].strip(separators) else tokens


def number_text(value):
    """Shortest decimal with the browser's fixed/scientific notation thresholds."""
    result = repr(value)
    if "e" in result:
        mantissa, exponent_text = result.split("e")
        exponent = int(exponent_text)
        if -6 <= exponent < 21:
            return format(Decimal(result), "f")
        return mantissa + "e" + ("+" if exponent >= 0 else "-") + str(abs(exponent))
    return result[:-2] if result.endswith(".0") else result
