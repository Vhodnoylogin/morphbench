"""Compare local, unmodified NeverNude fixtures to v0.14.0. No assets are stored."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / "main/application"
FIXTURE = HERE / "reference-014.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inputs(mods):
    for name, output, stem in [
        ("HIMBO", "NeverNude", "malebody"),
        ("CBBE", "NeverNude", "femalebody"),
        ("3BA", "CLAW NeverNude HIMBO and 3BA", "femalebody"),
    ]:
        yield name, mods / ("BodySlide Output - " + output) / "meshes/actors/character/character assets" / stem


def field_bytes(path):
    # Compare every retained index and every float bit, including tiny nonzero deltas.
    sys.path.insert(0, str(APP))
    from morphbench.morphs.trip import xyz
    import numpy as np
    with path.open("rb") as stream:
        shapes = xyz(stream, path)
    for shape, fields in shapes.items():
        for name, field in fields.items():
            for label in (shape, name):
                encoded = label.encode()
                yield struct.pack("<I", len(encoded)) + encoded
            yield struct.pack("<I", len(field.indices))
            rows = np.empty(len(field.indices), dtype=[("index", "<u2"), ("xyz", "<f4", 3)])
            rows["index"], rows["xyz"] = field.indices, field.offsets
            yield rows.tobytes()


def cli(command, *args):
    result = subprocess.run([*command, "--json", *args], capture_output=True, timeout=60,
                            env=dict(os.environ, MORPHBENCH_LANG="en", PYTHONIOENCODING="utf-8"))
    return dict(code=result.returncode, out=json.loads(result.stdout) if result.stdout else None,
                error=result.stderr.decode().strip())


def capture(mods, command, reader):
    result = {}
    for name, stem in inputs(mods):
        path = stem.with_suffix(".tri")
        data = (subprocess.check_output([reader, path], timeout=30) if reader
                else b"".join(field_bytes(path)))
        entry = result[name] = dict(tri=digest(path.read_bytes()), xyz=digest(data))
        if command:
            for weight in (0, 1):
                nif = stem.with_name(f"{stem.name}_{weight}.nif")
                output = cli(command, "shapes", nif)
                if output["code"] or not output["out"]:
                    raise RuntimeError(output)
                entry[str(weight)] = dict(nif=digest(nif.read_bytes()), shapes=output)
    if command:
        error = cli(command, "shapes")
        if not error["code"]:
            raise RuntimeError("Missing input accepted")
        result["missingInput"] = error
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mods", type=Path)
    parser.add_argument("--reader", type=Path, help="Compare only decoded XYZ via native test adapter")
    parser.add_argument("--exe", type=Path, help="Compare CLI via native executable")
    args = parser.parse_args()
    command = [args.exe] if args.exe else None if args.reader else [sys.executable, "-B", APP / "mb.py"]
    actual = capture(args.mods, command, args.reader)
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if not command:
        expected = {k: {s: v[s] for s in ("tri", "xyz")} for k, v in expected.items() if k != "missingInput"}
    if expected != actual:
        raise SystemExit("Mismatch: " + ", ".join(k for k in expected if expected[k] != actual.get(k)))
    print("All requested v0.14.0 comparisons passed")
