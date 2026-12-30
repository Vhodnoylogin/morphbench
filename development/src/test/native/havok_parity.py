"""Compare rigid body placement and byte-selected capsule edits on real skeletons."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench.physics.havok import ColliderSet, HAVOK_SCALE


def inspect(nif, hkx):
    command = [exe,"havok",nif]
    if hkx:
        command.extend(["--hkx",hkx])
    return json.loads(subprocess.check_output(command,timeout=30))


def compare(nif,hkx):
    old = ColliderSet.from_nif(nif,hkx=hkx or "")
    data = inspect(nif,hkx)
    actual = {(b["node"],c["leaf"]):c for b in data["bodies"] for c in b["shapes"] if "world" in c}
    ref = {(c.bone,c.block):c for c in old.world_capsules()}
    # 0.14 loses the parent edge at an unnamed helper. Use its independent
    # PyNifly block graph to restore only ancestry for rigid scale selection.
    graph=old.node_graph
    for b in data["bodies"]:
        block=b["nodeBlock"]
        name=b["node"]
        if name in old.parents or block==graph.root or name not in old.bodies:
            continue
        assert graph.nodes[block]["name"]==name and not hkx
        parent,=graph.parents[block]
        assert not graph.nodes[parent]["name"]
        while parent!=graph.root:
            parent,=graph.parents[parent]
        root=graph.nodes[parent]["name"]
        assert root and root in old.matrices
        before=old.body_matrix(name).copy()
        old.parents[name]=root
        print("anonymous helper",name,"visual",np.linalg.norm(before[:3,0]),"rigid",np.linalg.norm(old.body_matrix(name)[:3,0]))
        for c in old.world_capsules([name]):
            key=(name,c.block)
            assert np.allclose(old.matrix(name)[:3,3],old.body_matrix(name)[:3,3])
            ref[key]=c
    assert actual and set(actual)==set(ref),(nif,set(ref)-set(actual),set(actual)-set(ref))
    error=0
    for key,c in ref.items():
        cap=actual[key]
        assert cap["material"]==c.material
        w=cap["world"]
        diff=np.asarray([*w["a"],*w["b"],w["radius"]])-np.asarray([*c.p1,*c.p2,c.radius])
        error=max(error,max(abs(diff)))
    print(nif.parent.parent.name,nif.name,bool(hkx),len(ref),error)
    assert error<0.0002
    return data


exe,mo=[Path(x).resolve() for x in sys.argv[1:]]
mods=mo/"mo2 vr test/mods"
xp=mods/"XP32 Maximum Skeleton Special Extended/meshes/actors/character"
hkx=xp/"character assets/skeleton.hkx"
for nif in [xp/"character assets/skeleton.nif",xp/"character assets female/skeleton_female.nif"]:
    compare(nif,None)
    compare(nif,hkx)
paths=sorted((mods/"Precision Physic Bodies 3.0/meshes").rglob("skeleton*.nif"))
assert len(paths)==14
for nif in paths:
    data=compare(nif,None)
    body=next(b for b in data["bodies"] if b["children"] and all(c["kind"]=="capsule" for c in b["shapes"]))
    leaf=body["shapes"][0]
    edit=dict(body=body["body"],children=body["children"],leaf=leaf["leaf"],radius=3.25,a=[None,1.5,None])
    with tempfile.TemporaryDirectory(dir=exe.parent) as temp:
        target=Path(temp)/nif.name
        request=Path(temp)/"edit.json"
        request.write_text(json.dumps(dict(sourceSha256=data["nifSha256"],unitsPerHavok=HAVOK_SCALE,capsules=[edit])))
        subprocess.run([exe,"edit-nif",nif,request,"--out",target],check=True,timeout=30)
        updated=compare(target,None)
        row=next(b for b in updated["bodies"] if b["body"]==body["body"])
        assert row["shapes"][1:]==body["shapes"][1:]
        c=row["shapes"][0]
        assert abs(c["a"][1]-1.5)<1e-6 and all(abs(x-3.25)<1e-6 for x in c["radii"])
