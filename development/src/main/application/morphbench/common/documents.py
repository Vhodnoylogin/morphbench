"""Strict JSON object handling shared by local document readers."""


class DuplicateKey(ValueError):
    """An object member appeared twice, including in a nested object."""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result
