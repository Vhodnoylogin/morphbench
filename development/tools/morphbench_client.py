"""Optional NumPy client for external scripts. No import from the application."""
from base64 import b64decode
import json
import subprocess
from types import SimpleNamespace

import numpy as np


def _indices(row, key):
    dtype = {"u16":"<u2", "u32":"<u4"}[row["indexType"]]
    return np.frombuffer(b64decode(row[key], validate=True), dtype)


def _field(row):
    if not row:
        return SimpleNamespace(indices=np.empty(0, np.uint32), offsets=np.empty((0, 3), np.float32))
    indices = _indices(row, "indices")
    if "exactOffsets" in row:
        xyz = np.frombuffer(b64decode(row["exactOffsets"], validate=True), "<f4")
    else:
        packed = np.frombuffer(b64decode(row["offsets"], validate=True), "<i2")
        xyz = (packed.astype(float) * row["scale"]).astype("<f4")
    return SimpleNamespace(indices=indices, offsets=xyz.reshape(len(indices), 3))


def read_body(exe, nif, tri=None):
    """Return (model, morphs or None) for a built NIF and optional XYZ TRIP."""
    def read(command, *options):
        return json.loads(subprocess.check_output([exe, command, nif, *options], timeout=120))

    scene = read("scene", "--weights")
    data = read("payload", *(("--tri", tri) if tri else ()))
    if scene["nifSha256"] != data["morphSource"]["nifSha256"]:
        raise ValueError("NIF changed between reads")
    if data.get("unmatchedShapes"):
        raise ValueError("TRIP refers to unknown NIF shapes")
    bindings = tuple(s["value"] for obj in scene["nodes"] + scene["shapes"]
                     for s in obj["strings"] if s["key"] == "BODYTRI")
    shapes = {}
    rig = {s["name"]:s for s in scene["shapes"]}
    for row in data["shapes"]:
        name = row["name"]
        bones = rig[name]["bones"]
        shapes[name] = SimpleNamespace(
            block=rig[name]["block"],
            verts=np.frombuffer(b64decode(row["vertices"], validate=True), "<f4").reshape(row["vertexCount"], 3),
            tris=_indices(row, "triangles").reshape(-1, 3),
            bones={b["name"]: SimpleNamespace(weights=dict(b["weights"])) for b in bones},
            skin_to_bone={b["name"]: np.asarray(b["skinToBone"]) for b in bones if "skinToBone" in b})
    model = SimpleNamespace(shapes=shapes, body_tri_bindings=bindings, duplicate_shape_names=(),
                            source_sha256=scene["nifSha256"], scene=scene)
    if not tri:
        return model, None
    fields = {name:{key:_field(data["deltas"].get(key, {}).get(name)) for key in keys}
              for name, keys in data["fieldSource"]["fields"].items() if keys}
    return model, SimpleNamespace(kind="TRIP", source_sha256=data["morphSource"]["triSha256"], by_shape=fields)
