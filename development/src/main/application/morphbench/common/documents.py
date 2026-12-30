"""Strict JSON documents and preflight checks shared by the local editors."""


import json
from pathlib import Path

from .environment import file_exists, same_file, write_new_file
from .i18n import t


MAX_BYTES = 1024 * 1024


class DuplicateKey(ValueError):
    """An object member appeared twice, including in a nested object."""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result


def decode_json(data, *, error="workspace.invalid"):
    """Use one parser for recipes, CLI actions and local requests."""
    def refuse(field):
        raise ValueError(t(error, field=field))
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        return json.loads(text, object_pairs_hook=unique_keys, parse_constant=refuse)
    except DuplicateKey:
        refuse("duplicate JSON field")
    except (UnicodeError, json.JSONDecodeError, RecursionError):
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
