"""Offline scene parity against the v0.14.0 Python adapter on installed test assets."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main/application"))
from morphbench.common.model import BodyModel


def compare(exe, path):
    old = BodyModel.from_nif(path)
    scene = json.loads(subprocess.check_output([exe, "scene", path, "--weights"], timeout=30))
    assert scene["nifSha256"] == old.source_sha256 and scene["insideMo2"] is False
    objects = scene["nodes"] + scene["shapes"]
    assert set(old.rest_nodes) == {obj["block"] for obj in objects}, path
    for node in objects:
        ref = old.rest_nodes[node["block"]]
        assert node["name"] == ref.name and ref.parents == (() if node["parent"] is None else (node["parent"],))
        np.testing.assert_allclose(node["local"], ref.local, rtol=0, atol=1e-6)
    assert len(old.shapes) == len(scene["shapes"])
    weights = 0
    for shape in scene["shapes"]:
        ref = old.shapes[shape["name"]]
        assert (shape["block"], shape["vertices"], shape["triangles"]) == (ref.block, len(ref.verts), len(ref.tris))
        assert shape["effectiveHidden"] == ref.file_visibility["effectiveHidden"]
        for edge, fn in (("min", np.min), ("max", np.max)):
            np.testing.assert_array_equal(shape["bounds"][edge], fn(ref.verts, axis=0))
        assert set(ref.bones) == {bone["name"] for bone in shape["bones"]}
        for bone in shape["bones"]:
            assert dict(bone["weights"]) == ref.bones[bone["name"]].weights, bone["name"]
            weights += len(bone["weights"])
            if bone["name"] in ref.skin_to_bone:
                np.testing.assert_allclose(bone["skinToBone"], ref.skin_to_bone[bone["name"]], rtol=0, atol=1e-6)
    for key, bindings in (("BODYTRI", old.body_tri_bindings), ("HDT Skinned Mesh Physics Object", old.fsmp_bindings)):
        assert sorted(bindings) == sorted(entry["value"] for kind in ("nodes", "shapes")
                                          for item in scene[kind] for entry in item["strings"] if entry["key"] == key)
    print(path.name, len(old.rest_nodes), "nodes", len(old.shapes), "shapes", weights, "weights")


def run(exe, mo2):
    mods = mo2 / "mo2 se test/mods"
    assets = Path("meshes/actors/character/character assets")
    for output, name in [("NeverNude", "malebody"), ("NeverNude", "femalebody"),
                         ("CLAW NeverNude HIMBO and 3BA", "femalebody")]:
        for weight in (0, 1):
            path = mods / ("BodySlide Output - " + output) / assets / f"{name}_{weight}.nif"
            compare(exe, path)
    with tempfile.TemporaryDirectory(dir=exe.parent) as work:
        copy = Path(work) / "тело 日本語.nif"
        shutil.copyfile(path, copy)
        for src, status in ((copy, 0), (copy.with_suffix(".missing"), 1)):
            result = subprocess.run([exe, "scene", src], capture_output=True, timeout=30)
            assert result.returncode == status
            if status == 0:
                assert result.stdout == subprocess.check_output([exe, "scene", path], timeout=30)
        output = Path(work) / "сцена.json"
        command = [exe, "scene", copy, "--out", output]
        subprocess.run(command, check=True, timeout=30)
        original = output.read_bytes()
        assert json.loads(original) == json.loads(subprocess.check_output([exe, "scene", copy]))
        assert subprocess.run(command, capture_output=True, timeout=30).returncode == 1
        assert output.read_bytes() == original
    for edition in ("se", "vr"):
        folder = mo2 / f"mo2 {edition} test/mods/XP32 Maximum Skeleton Special Extended" / assets.parent
        for tail in ("character assets/skeleton.nif", "character assets female/skeleton_female.nif"):
            compare(exe, folder / tail)


if __name__ == "__main__":
    run(*[Path(arg).resolve() for arg in sys.argv[1:]])
