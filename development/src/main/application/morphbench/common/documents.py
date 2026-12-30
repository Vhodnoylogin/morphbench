"""Strict JSON documents and preflight checks shared by the local editors."""


import json
from pathlib import Path

from .environment import file_exists, same_file, write_new_file
from .i18n import t
from .numbers import is_number


MAX_BYTES = 1024 * 1024


class DuplicateKey(ValueError):
    """An object member appeared twice, including in a nested object."""


def copy_json(value, *, max_depth=None, plain_containers=True):
    """Detach a JSON tree in one pass. Reject cycles but copy repeated siblings independently."""
    parents = set()

    def text(s):
        if type(s) is not str:
            raise ValueError("JSON key")
        s.encode("utf-8")
        return s

    def visit(item, depth):
        if max_depth is not None and depth > max_depth:
            raise OverflowError("JSON depth")
        if item is None or type(item) is bool:
            return item
        if type(item) is str:
            return text(item)
        if type(item) in (int, float) and is_number(item):
            return item
        container = type(item) in (list, dict) if plain_containers else isinstance(item, (list, dict))
        if not container or id(item) in parents:
            raise ValueError("JSON value")
        parents.add(id(item))
        if isinstance(item, dict):
            result = {text(k): visit(v, depth + 1) for k, v in item.items()}
        else:
            result = [visit(v, depth + 1) for v in item]
        parents.remove(id(item))
        return result

    return visit(value, 0)


def same_json(a, b):
    """Compare decoded JSON trees without equating true, 1 and 1.0."""
    kind = type(a)
    if kind is not type(b):
        return False
    if kind is dict:
        return a.keys() == b.keys() and all(same_json(v, b[k]) for k, v in a.items())
    if kind is list:
        return len(a) == len(b) and all(map(same_json, a, b))
    return a == b


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result


def strict_json(data):
    """Reject repeated names and the non-JSON numeric literals accepted by Python."""
    def refuse(value):
        raise ValueError(value)
    return json.loads(data, object_pairs_hook=unique_keys, parse_constant=refuse)


def decode_json(data, *, error="workspace.invalid"):
    """Use one parser for recipes, CLI actions and local requests."""
    def refuse(field):
        raise ValueError(t(error, field=field))
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        return strict_json(text)
    except DuplicateKey:
        refuse("duplicate JSON field")
    except (ValueError, RecursionError):
        refuse("JSON")


def read_project(path, *, error="workspace.invalid"):
    with open(path, "rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(t(error, field="file size"))
    return decode_json(data, error=error)


def _check_source(path, inputs):
    if any(same_file(path, item) for item in inputs if item):
        raise ValueError(t("slots.overwrite", path=path))


def preflight(outputs, inputs=(), *, existing_parents=False):
    """Detect collisions within an export before writing the first file."""
    destinations = set()
    for item in filter(None, outputs):
        path = Path(item)
        _check_source(path, inputs)
        if path.is_symlink() or path.exists() or file_exists(path):
            raise ValueError(t("slots.exists", path=path))
        if existing_parents and not path.parent.is_dir():
            raise ValueError(t("cli.err.fieldsOutputs"))
        parent = next((folder for folder in path.parents if folder.exists() or folder.is_symlink()), None)
        if parent is None or not parent.is_dir():
            raise ValueError(t("workspace.invalid", field="outputs"))
        target = path.resolve()
        if target in destinations or any(target in other.parents or other in target.parents
                                         for other in destinations):
            raise ValueError(t("workspace.invalid", field="outputs"))
        destinations.add(target)


def write_new(path, data, inputs=()):
    _check_source(path, inputs)
    try:
        return str(write_new_file(path, data))
    except FileExistsError:
        raise ValueError(t("slots.exists", path=path)) from None
