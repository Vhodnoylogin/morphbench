"""XP32 anchor and placement parity against the previous application."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench import MorphBench

exe, mo = map(Path, sys.argv[1:])
assets = Path("meshes/actors/character/character assets")
body = mo/"mo2 se test/mods/BodySlide Output - NeverNude"/assets/"malebody_1.nif"
for edition in ("se", "vr"):
    skeleton = mo/f"mo2 {edition} test/mods/XP32 Maximum Skeleton Special Extended"/assets/"skeleton.nif"
    bench = MorphBench()
    bench.open(body, skeleton=skeleton)
    ref = bench.addon_skeleton()
    row = dict(name="waist", anchor="NPC Pelvis [Pelv]", position=[-12.5, 14, 0],
               center=[2, 0, 0], rotation=[[0,-1,0],[1,0,0],[0,0,1]], radius=8, enabled=True, attributes={})
    placements = [row, dict(row, name="missing", anchor="unknown")]
    bench.slots_replace({}, placements)
    with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
        project, out = Path(tmp)/"slots.json", Path(tmp)/"view.json"
        cmd = [exe, "payload", body, "--skeleton", skeleton, "--slots", project, "--out", out]
        project.write_text(json.dumps(dict(metadata={}, placements=placements)))
        subprocess.run(cmd, check=True)
        data = json.loads(out.read_bytes())
        out.unlink()
        nodes = data["skeletonNodes"]
        for key in ("sourceSha256","parents","nodes","ambiguousNames","unresolved","reflectedNames"):
            assert nodes[key] == ref[key], key
        anchors = data["slots"]["anchors"]
        assert anchors == nodes["nodeMatrices"] and anchors.keys() == ref["nodeMatrices"].keys()
        for key in anchors:
            np.testing.assert_allclose(anchors[key], ref["nodeMatrices"][key], atol=2e-4, rtol=0)
        assert len(data["slots"]["preview"]) == 2
        for a, b in zip(data["slots"]["preview"], bench.slots_preview()):
            assert a["available"] == b["available"] == (a["name"] == "waist")
            if a["available"]:
                for key in ("center","origin","axes","radius"):
                    np.testing.assert_allclose(a[key], b[key], atol=2e-4, rtol=0)
        for bad in ([row,row], [dict(row, radius=0)], [dict(row, rotation=np.diag([-1,1,1]).tolist())]):
            project.write_text(json.dumps(dict(metadata={}, placements=bad)))
            assert subprocess.run(cmd, capture_output=True).returncode and not out.exists()
        print(edition, len(anchors), "anchors, rotated offset and unavailable anchor passed")
