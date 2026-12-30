"""Round-trip test through the application executable, without changing installed mods."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

exe, mo = [Path(p).resolve() for p in sys.argv[1:]]
mods = mo / "mo2 se test/mods"
assets = "meshes/actors/character/character assets"
nif = mods / "XP32 Maximum Skeleton Special Extended" / assets / "skeleton.nif"
tri = mods / "BodySlide Output - NeverNude" / assets / "femalebody.tri"


def inspect(mode, path):
    return json.loads(subprocess.check_output([exe, mode, path], timeout=30))


def change(source, out, obj, valid=True):
    request = out.parent / "проверка.json"
    request.write_text(json.dumps(obj), encoding="utf8")
    result = subprocess.run([exe, "edit-"+source.suffix[1:], source, request, "--out", out],
                            capture_output=True, timeout=30)
    assert result.returncode == (0 if valid else 1), result.stderr


def field(data):
    shape = next(s for s in data["shapes"] if s["name"] == "CBBE")
    return next(f for f in shape["fields"] if f["name"] == "ForearmSize")["rows"]


with tempfile.TemporaryDirectory(dir=exe.parent) as work:
    target = Path(work) / "скелет.nif"
    scene = inspect("scene", nif)
    original = scene["nifSha256"]
    node = dict(block=0, name="skeleton.nif", translation=[3.5, None, None], scale=1.125)
    for bad in (dict(block=-1), dict(block=0.2), dict(scale=False), dict(rotate=1), dict(name="typo")):
        change(nif, target, dict(sourceSha256=original, nodes=[node | bad]), False)
        assert not target.exists()
    change(nif, target, dict(sourceSha256="obsolete", nodes=[node]), False)
    assert not target.exists()
    job = dict(sourceSha256=original, nodes=[node])
    change(nif, target, job)
    change(nif, target, job, False)
    assert inspect("scene", target)["nodes"][0]["local"][0] == [1.125, 0, 0, 3.5]
    assert sha256(nif.read_bytes()).hexdigest() == original
    data = inspect("tri", tri)
    rows = field(data)
    assert len(rows) == 864
    vertices = next(s["vertices"] for s in inspect("scene", tri.with_name("femalebody_1.nif"))["shapes"]
                    if s["name"] == "CBBE")
    row = next(r for r in rows if r[0] == 2759)
    edit = dict(shape="CBBE", morph="ForearmSize", vertices=vertices, changes=[[row[0], 0, 0, -row[3]]])
    out = Path(work) / "тело.tri"
    for bad in ([row, row], [[vertices,0,0,0]], [[-1,0,0,0]], [[0,0,0,1e100]]):
        change(tri, out, dict(sourceSha256=data["sha256"], edits=[edit | dict(changes=bad)]), False)
        assert not out.exists()
    change(tri, out, dict(sourceSha256=data["sha256"], edits=[edit]))
    updated = inspect("tri", out)
    assert field(updated)[rows.index(row)] == edit["changes"][0]
    restored = Path(work) / "restored.tri"
    change(out, restored, dict(sourceSha256=updated["sha256"], edits=[edit | dict(changes=[row])]))
    assert restored.read_bytes() == tri.read_bytes()
    print("NIF and TRI command checks passed")
