"""Compare every PPB global source bank with the previous Python exporter."""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench.physics.havok import ColliderSet, ppb

exe,mo=map(lambda p:Path(p).resolve(),sys.argv[1:])
paths=sorted((mo/"mo2 vr test/mods/Precision Physic Bodies 3.0/meshes").rglob("skeleton*.nif"))
assert len(paths)==14
seen=set()
count=0
with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
    out=Path(tmp)/"caps.txt"
    for nif in paths:
        old=ColliderSet.from_nif(nif,hkx="")
        for bone in [*ppb.NODES.values(),*ppb.LEFT.values(),"NPC COM [COM]"]:
            expected=[]
            if bone in old.bodies and bone in ppb.NODES.values():
                try:
                    expected=ppb.lines(old.local_capsules([bone]))
                except ValueError:
                    pass
            cmd=[exe,"export-ppb",nif,"--bone",bone,"--out",out]
            result=subprocess.run(cmd,capture_output=True,timeout=15)
            if not expected:
                assert result.returncode and not out.exists(),(bone,nif)
                continue
            assert not result.returncode,(bone,nif,result.stderr)
            actual=out.read_text().splitlines()
            assert actual==expected,(bone,nif,[(a,b) for a,b in zip(actual,expected) if a!=b][:3])
            if not count:
                assert subprocess.run(cmd,capture_output=True,timeout=15).returncode
                assert out.read_text().splitlines()==expected
            seen.add(bone)
            count+=len(actual)//8
            out.unlink()
assert set(ppb.NODES.values())==seen,seen
print(len(paths),"skeletons",len(seen),"banks",count,"capsules")
