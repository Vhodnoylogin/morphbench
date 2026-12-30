"""Byte oracle for in-memory capsule and local transform editing. No game writes."""
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main/application"))
from morphbench.common.nifpatch import NifPatch

exe, mo = map(Path, sys.argv[1:])
vr = mo / "mo2 vr test/mods"
paths = sorted((vr / "Precision Physic Bodies 3.0/meshes").rglob("skeleton*.nif"))
assert paths
for edition in ("se", "vr"):
    root = mo / f"mo2 {edition} test/mods/XP32 Maximum Skeleton Special Extended/meshes/actors/character"
    paths.extend([root / "character assets/skeleton.nif", root / "character assets female/skeleton_female.nif"])

direct = listed = 0
for path in paths:
    p = NifPatch(path)
    lines = []
    for body, kind in enumerate(p.types):
        if kind not in ("bhkRigidBody", "bhkRigidBodyT"):
            continue
        shape, = struct.unpack_from("<I", p.raw, p.offsets[body])
        children = p._list_children(shape)
        if p.direct_capsule(shape, body):
            direct += 1
            children = ()
        elif children and p.capsule_list(shape, body, children, children):
            listed += len(children)
        else:
            continue
        for leaf in children or (shape,):
            lines.append(" ".join(map(str, (body, leaf, len(children), *children))))
            start = p.offsets[leaf]
            struct.pack_into("<f", p.raw, start + 20, -4.25 / 70)
            if leaf % 2:
                for offset in (4, 28, 44):
                    struct.pack_into("<f", p.raw, start + offset, 7.5 / 70)
            else:
                struct.pack_into("<f", p.raw, start + 32, 1.125 / 70)
    assert lines, path
    data = "\n".join(lines).encode()
    result = subprocess.run([exe, path], input=data, capture_output=True)
    assert result.returncode == 0 and result.stdout == p.raw, (path, result.stderr)
    for bad in (data+b"\n"+data, b"99999 0 0", b"0 1 0"):
        r = subprocess.run([exe, path], input=bad, capture_output=True)
        assert r.returncode == 2 and not r.stdout, path
print(len(paths), direct, listed)
for path in paths[-4::2]:
    p = NifPatch(path)
    pos = p.transform_offset(0)
    args = [exe, path, "0", "skeleton.nif"]
    r = subprocess.run(args, input=b"", capture_output=True, check=True)
    matrix = struct.unpack_from("<9f", r.stdout, pos + 12)
    assert max(abs(a-b) for a,b in zip(matrix,(0,-1,0,1,0,0,0,0,1))) < 1e-7
    struct.pack_into("<f",p.raw,pos,3.5)
    struct.pack_into("<9f",p.raw,pos+12,*matrix)
    struct.pack_into("<f",p.raw,pos+48,1.125)
    assert r.stdout == p.raw
    r = subprocess.run(args[:-1]+["wrong"],input=b"",capture_output=True)
    assert r.returncode == 2 and not r.stdout
print("XP32 node rotation, scale, translation and stale name OK")
