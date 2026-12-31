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
# Check every joint against an independent XML parser, including empty frameInB.
from xml.etree import ElementTree as ET
samples = list((mo/"mo2 se test/mods/CLAW Physics - FSMP Motion").rglob("*.xml"))
assert len(samples)==2
for path in samples:
    records=ET.parse(path).getroot().findall("generic-constraint")
    observed=run("fsmp-frames",nif,hkx,path)
    for node,row in zip(records,observed["requests"],strict=True):
        assert (row["a"],row["b"])==(node.get("bodyA"),node.get("bodyB"))
        assert node.find(row["source"]) is not None
        for tag in ("linearLowerLimit","linearUpperLimit","angularLowerLimit","angularUpperLimit"):
            assert row[tag]==[float(node.find(tag).get(k)) for k in "xyz"]
    print(path.name,len(records),"joint declarations")
with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
    tmp=Path(tmp)
    cfg=json.loads((Path(__file__).resolve().parents[2]/"main/application/morphbench.json").read_bytes())
    rows=[dict(fit=True,chain="NPC Spine",parent="NPC Pelvis [Pelv]",
               links=[dict(bone="NPC Spine [Spn0]",shapes=["Test & Example"],
                           capsule=dict(p1=[1,2,3],p2=[4,5,6],radius=2.25))])]
    job=tmp/"chains.json"
    job.write_text(json.dumps(dict(rows=rows,config=cfg)))
    xml=tmp/"joints.xml"
    files=tmp/"files.json"
    subprocess.run([exe,"export-fsmp",job,"--out",xml],check=True)
    value=run("fsmp-frames",nif,hkx,xml)
    assert len(value["joints"])==1 and value["joints"][0]["status"]=="ready"
    assert value["requests"][0]["linearLowerLimit"]==cfg["smpLinearLowerLimit"]
    envelope=value["joints"][0]["envelope"]
    lines=envelope["lines"]
    assert sum(l["kind"]=="linear_box" for l in lines)==12
    assert sum(l["kind"]=="angular_glyph" for l in lines)==72
    parent=rest["NPC Pelvis [Pelv]"]
    for i,line in enumerate(lines[:3]):
        for key,v in (("a","smpLinearLowerLimit"),("b","smpLinearUpperLimit")):
            point=np.array([0.,0.,0.,1.])
            point[i]=np.float32(cfg[v][i])
            np.testing.assert_allclose(line[key],(parent@point)[:3],atol=1e-10,rtol=0)
    subprocess.run([exe,"export-cbpc",job,"--out",files],check=True)
    contacts=tmp/"contacts.txt"
    contacts.write_text(json.loads(files.read_bytes())["CBPCollisionConfig.txt"])
    sample,=run("cbpc",nif,contacts,"50")["contacts"]
    assert sample["status"]=="resolved" and sample["local"]==[[1,2,3,2.25],[4,5,6,2.25]]
    for bad in ("<system>", "<!DOCTYPE system><system/>", "<system><generic-constraint/></system>"):
        xml.write_text(bad)
        p=subprocess.run([exe,"fsmp-frames",nif,hkx,xml],capture_output=True)
        assert p.returncode==1 and not p.stdout
    print("Saved XML and TXT reloaded and projected")

# Conditional attachment requires the real mesh binding and a direct root-parent-child path.

from morphbench import MorphBench
fixture=mo/"mo2 se test/mods/test_CLAW_0130_RC4_Stock_FSMP_NoAVX"
wolf=mods/"XP32 Maximum Skeleton Special Extended/meshes/actors/werewolfbeast/character assets"
nif=wolf/"skeleton.nif"
hkx=wolf/"skeleton.hkx"
for sex,file,expected in (("female","CLAWAnatomyFemale.xml",4),("male","CLAWAbdomenTrial.xml",1)):
    path=next(fixture.rglob(file))
    mesh=next(fixture.rglob(sex+"bodywerewolf_1.nif"))
    result=run("fsmp-frames",nif,hkx,path,"--mesh",mesh)
    baseline=run("fsmp-frames",nif,hkx,path)
    assert result["frames"]==baseline["frames"]
    bench=MorphBench()
    bench.open(mesh,skeleton=nif)
    model=bench.model
    payload=run("payload",mesh,"--skeleton",nif)
    guide=payload["fsmpMeshSource"]
    reference=bench.fsmp_mesh_source(bench.fsmp_reference_source())
    for k in ("bindings","identity","sha256"):
        assert guide[k]==reference[k], (k,guide[k],reference[k])
    assert guide["frames"].keys()==reference["frames"].keys()
    for bone,ref_frame in reference["frames"].items():
        actual=guide["frames"][bone]
        assert actual.keys()==ref_frame.keys()
        np.testing.assert_allclose(actual["matrix"],ref_frame["matrix"],rtol=0,atol=2e-4)
        if "attachment" in actual:
            mount=actual["attachment"]
            parent=ref_frame["attachment"]
            assert mount["parent"]==parent["parent"]
            np.testing.assert_allclose(mount["rest"],parent["rest"],rtol=0,atol=2e-4)
            np.testing.assert_allclose(mount["setup"]["matrix"],parent["setup"]["matrix"],rtol=0,atol=2e-4)
    total=0
    for row,base,req in zip(result["joints"],baseline["joints"],result["requests"],strict=True):
        attachment=row.pop("attachment_setup",None)
        assert row==base
        if not attachment:
            continue
        assert row["status"]=="missing_frame"
        total+=1
        frames=dict(result["frames"])
        for node,source in attachment["parents"].items():
            rest_node=model.rest_nodes[source["block"]]
            parent=model.rest_nodes[rest_node.parents[0]]
            assert rest_node.name==node and parent.name==source["parent"]=="NPC Spine [Spn0]"
            frames[node]={"matrix":np.asarray(frames[parent.name]["matrix"])@rest_node.local}
        anchor=req[req["source"][-1].lower()]
        common=np.asarray(frames[anchor]["matrix"])@req["local"]
        for side in ("a","b"):
            relative=np.linalg.solve(frames[req[side]]["matrix"],common)
            relative[:3,:3]/=np.linalg.norm(relative[:3,:3],axis=0)
            np.testing.assert_allclose(relative,attachment["setup"][side],atol=1e-6,rtol=0)
    assert total==expected,(sex,total)
    bad=next(fixture.rglob("CLAWMotionFemale.xml"))
    assert subprocess.run([exe,"fsmp-frames",nif,hkx,bad,"--mesh",mesh],capture_output=True).returncode==1
    print(sex,total,"conditional attachment joints")
