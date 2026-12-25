"""Number grammar, finite values and precision shared by importers and geometry."""
import math
import re
import struct

from .i18n import t

DECIMAL = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NUMBER = re.compile(DECIMAL + r"\Z", re.ASCII)
NUMBERS = re.compile(DECIMAL, re.ASCII)
FLOAT_MAX = float.fromhex("0x1.fffffep+127")
_PROVIDER_FLOAT = struct.Struct("<f")


def finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(t("physicsw.finite"))
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ValueError(t("physicsw.finite")) from None
    if not math.isfinite(result):
        raise ValueError(t("physicsw.finite"))
    return result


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
            sign = "-" if mantissa.startswith("-") else ""
            mantissa = mantissa.lstrip("-")
            digits = mantissa.replace(".", "")
            point = (mantissa.index(".") if "." in mantissa else len(mantissa)) + exponent
            if point <= 0:
                return sign + "0." + "0" * -point + digits
            if point >= len(digits):
                return sign + digits + "0" * (point - len(digits))
            return sign + digits[:point] + "." + digits[point:]
        return mantissa + "e" + ("+" if exponent >= 0 else "-") + str(abs(exponent))
    return result[:-2] if result.endswith(".0") else result
