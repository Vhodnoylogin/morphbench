"""Read-only comparison to the pinned 0.14.0 adapter, plus invalid inputs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main/application"))
from morphbench.physics.havok.ragdoll import RagdollMap


def compare(reader, path):
    ref = RagdollMap.from_hkx(path)
    native = json.loads(subprocess.check_output([reader, "rig", path], timeout=10))
    for key in ("animation_parents", "ragdoll_bones"):
        if native[key] != getattr(ref, key):
            raise AssertionError((path, key))
    maximum = 0.
    for key in ("animation_pose", "ragdoll_rotations", "offsets"):
        expected = getattr(ref, key)
        assert set(native[key]) == set(expected), (path, key)
        for bone, matrix in expected.items():
            actual = np.asarray(native[key][bone])[:len(matrix), :len(matrix)]
            np.testing.assert_allclose(actual, matrix, atol=1e-10, rtol=0, err_msg=f"{path.name}/{key}/{bone}")
            maximum = max(maximum, float(np.abs(actual-matrix).max()))
    print(path.parent.parent.name, path.name, len(ref.animation_pose), len(ref.offsets), maximum)


def run(reader, mo2):
    resources = mo2 / "mo2 se test/mods/BodySlide and Outfit Studio/CalienteTools/BodySlide/res"
    vr = mo2 / "mo2 vr test/mods/XP32 Maximum Skeleton Special Extended/meshes/actors"
    for sex in ("male", "female"):
        for edition in ("sse", "sk"):
            compare(reader, resources / f"skeleton_{sex}_{edition}.hkx")
    for actor in ("character", "werewolfbeast", "horse", "falmer", "sabrecat"):
        compare(reader, vr / actor / "character assets/skeleton.hkx")
    data = (vr / "character/character assets/skeleton.hkx").read_bytes()
    with tempfile.TemporaryDirectory(dir=reader.parent) as work:
        path = Path(work) / "повреждение.hkx"
        cases = [data[:size] for size in (0, 7, 48, 64, 160, len(data)-1)]
        for offset in (0, 16, 17, 40, 64, 160, 180, 184):
            cases.append(data[:offset] + b"\xff" + data[offset+1:])
        for i, case in enumerate(cases):
            path.write_bytes(case)
            result = subprocess.run([reader, "rig", path], capture_output=True, timeout=5)
            assert result.returncode == 1 and not result.stdout, i
        print(len(cases), "refusals")


if __name__ == "__main__":
    run(*[Path(arg).resolve() for arg in sys.argv[1:]])
