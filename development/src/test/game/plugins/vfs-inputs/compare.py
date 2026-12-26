"""Compare two MorphBenchVFS samples against a client inside MO2 and pinned input hashes."""
import argparse
import json
import re
from pathlib import Path

from client import PATHS


def require(test, detail):
    if not test:
        raise ValueError(detail)


def index(rows):
    result = {}
    for row in rows:
        path = row["path"].replace("\\", "/").lower()
        require(path and path not in result, f"Empty or duplicate path: {path}")
        result[path] = row
    return result


def content(row, path):
    require(row["status"] == "ok" and type(row["bytes"]) is int and 0 < row["bytes"] <= 2 * 1024**2
            and re.fullmatch("[0-9a-f]{64}", row["sha256"]), f"Invalid read: {path}")
    return row["bytes"], row["sha256"]


def missing_file(row):
    if row["status"] != "open_failed":
        return False
    if row.get("win32") is not None:
        return row["win32"] in (2, 3)
    return row.get("missing") is True and row.get("errno") == 2


def compare(before, after, client, loose, archived=(), missing=()):
    """An expected archive-only member requires two missing loose reads and a verified engine read."""
    for sample in (before, after):
        process = sample["process"]
        require(sample["provider"] == "morphbench_vfs" and sample["available"] and sample["ok"]
                and sample["readOnly"] and process["identityAvailable"] and process["createdFileTime100ns"] > 0
                and process["pid"] == sample["gamePid"] > 0 and sample["playerCell"] > 0
                and sample["lifecycleEpoch"] == sample["sample"]["lifecycleEpoch"] > 0, "Invalid game sample")
    for key in ("process", "playerCell", "lifecycleEpoch", "providerVersion"):
        require(before[key] == after[key], f"Changed game identity: {key}")
    for key in ("sequence", "producerMonotonicNs"):
        require(0 < before["sample"][key] < after["sample"][key], f"Invalid sample order: {key}")

    first, second, app = (index(r["files"]) for r in (before, after, client))
    pins, members = index(loose), index(archived)
    absent = index({"path": name} for name in missing)
    paths = {p.as_posix().lower() for p in PATHS}
    require(len(pins) + len(members) + len(absent) == len(paths)
            and first.keys() == second.keys() == app.keys() == paths == (pins | members | absent).keys(),
            "Input set differs or has ambiguous pins")
    summary = []
    for path, row in first.items():
        require(row == second[path], f"Game input changed: {path}")
        game = row["loose"]
        asset = path.endswith((".nif", ".hkx"))
        if path in pins:
            size, digest = content(game, path)
            identity = game["identity"]
            require(isinstance(identity, list) and len(identity) == 3
                    and all(type(n) is int and 0 <= n < 2**32 for n in identity)
                    and (size, digest) == content(app[path], path) and digest == pins[path]["sha256"],
                    f"Loose file mismatch: {path}")
        else:
            require(game.get("win32") in (2, 3) and missing_file(game) and missing_file(app[path]),
                    f"Expected an unmapped file: {path}")
            if path in absent:
                require(not asset, f"Missing asset needs a resource-stream check: {path}")
                summary.append(dict(path=row["path"].replace("\\", "/"), loose=False, engineStream=False,
                                    status="absent"))
                continue
            require(asset, f"Cannot verify archive settings: {path}")
            size, digest = members[path]["bytes"], members[path]["sha256"]
        if asset:
            require(content(row["resource"], path) == (size, digest), f"Resource stream mismatch: {path}")
        summary.append(dict(path=row["path"].replace("\\", "/"), bytes=size, sha256=digest,
                            loose=path in pins, engineStream=asset))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first_step", "last_step", "client", "pins"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    start, end, observed, expected = (json.loads(p.read_bytes()) for p in vars(args).values())
    result = compare(start["result"], end["result"], observed, expected["files"],
                     expected.get("archiveOnly", []), expected.get("missing", []))
    print(json.dumps(result, indent=2))
