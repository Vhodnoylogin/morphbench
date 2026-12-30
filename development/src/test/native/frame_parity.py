"""Check FSMP setup separately from displayed NIF nodes and CBPC projections."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main/application"))
from morphbench.physics.fsmp import reference as ref
from morphbench.physics.havok.ragdoll import RagdollMap

exe, mo = [Path(x).resolve() for x in sys.argv[1:]]
mods = mo / "mo2 vr test/mods"
root = mods / "XP32 Maximum Skeleton Special Extended/meshes/actors/character/character assets"
nif = root / "skeleton.nif"
hkx = root / "skeleton.hkx"


def run(*args):
    return json.loads(subprocess.check_output([exe,*args],timeout=30))


nodes = run("scene",nif)["nodes"]
names = {n["block"]:n["name"] for n in nodes}
local = {n["name"]:np.array(n["local"]) for n in nodes}
parents = {n["name"]:names[n["parent"]] for n in nodes if n["parent"] is not None}
rest = {}


def world(n):
    if n not in rest:
        rest[n] = world(parents[n]) @ local[n] if n in parents else local[n]
    return rest[n]


for name in local:
    world(name)
rig = SimpleNamespace(ragdoll=RagdollMap.from_hkx(hkx), ragdoll_state={"state":"ready"},
                      parents=parents, matrices=rest, node_locals=local)
setup = ref.reference_source(rig)
transform = [[0,-1,0,1.75],[1,0,0,-2.5],[0,0,1,3],[0,0,0,1]]
requests = [dict(a=a,b=b,source=source,local=transform) for b,a in parents.items()
            for source in ("frameInA","frameInB") if a in setup["frames"] and b in setup["frames"]]
with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
    job = Path(tmp) / "суставы.json"
    job.write_text(json.dumps(requests),encoding="utf8")
    native = run("fsmp-frames",nif,hkx,job)
assert native["matched"]==setup["info"]["matched"]>0
assert set(native["frames"])==set(setup["frames"])
for name, frame in native["frames"].items():
    np.testing.assert_allclose(frame["rest"],rest[name],atol=1e-10,rtol=0)
    np.testing.assert_allclose(frame["matrix"],setup["frames"][name]["matrix"],atol=1e-10,rtol=0)
checked = 0
max_error = 0
origin, rotation = np.array(transform)[:3,3],np.array(transform)[:3,:3]
for req,actual in zip(requests,native["joints"],strict=True):
    side = req["source"][-1].lower()
    name = req[side]
    row = dict(body_a=req["a"],body_b=req["b"],frame=dict(body=name,source=req["source"]))
    row["rest_node_joint_frames"] = ref.local_frames(row,rest,*ref.joint_frame(rest[name],origin,rotation))
    ref.project_setup(row,rest,setup,origin,rotation)
    assert ("setup_on_nif" in row)==("setup_on_nif" in actual)
    if "setup_on_nif" in row:
        for k in ("a","b"):
            np.testing.assert_allclose(row["setup_node_joint_frames"][k]["matrix"],actual["setup"][k],atol=1e-9,rtol=0)
        for k in ("shift_gu","turn_deg","origin"):
            diff = np.max(np.abs(np.array(row["setup_on_nif"][k])-actual["setup_on_nif"][k]))
            assert diff<1e-9
            max_error=max(max_error,diff)
        checked+=1
assert checked>0
print(native["matched"],"matched bones",checked,"joint comparisons",max_error)
txt=next((mods/"CBPC - Physics with Collisions").rglob("CBPCollisionConfig.txt"))
count=0
for row in run("cbpc",nif,txt,"33.33")["contacts"]:
    if row["status"]!="resolved":
        assert "world" not in row
        continue
    matrix=rest[row["node"]]
    for v,p in zip(row["local"],row["world"],strict=True):
        np.testing.assert_allclose(p[:3],(matrix@[*v[:3],1])[:3],atol=1e-10,rtol=0)
        assert abs(p[3]-np.linalg.norm(matrix[:3,0])*v[3])<1e-10
        count+=1
assert count
print(count,"CBPC world endpoints")
