"""Check SDK v1 archives directly, never extracting them into the game or a profile."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

exe, builds = map(Path, sys.argv[1:])
sources = [
    "Earn-Your-Shape-0.4.0/EarnYourShape-MorphBench-0.4.0.zip",
    "VRIF-PlayerSlots/MorphBench-1.2.0-20261230/VRIF-Player-Slots-MorphBench-1.2.0.zip",
    "CLAW-MorphBench-0.4.0-dev.17-20261226/claw-human-link-dev-001.zip"
]
for source in sources:
    path = builds/source
    with ZipFile(path) as package:
        expected = json.loads(package.read("addon.json"))
    meta = json.loads(subprocess.check_output([exe, "addon", path]))
    assert meta == dict(expected, enabled=True, compatible=True,
                        generation=hashlib.sha256(path.read_bytes()).hexdigest()[:32])
    print(meta["id"], meta["generation"])

with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
    path = Path(tmp)/"addon.zip"
    for name in ("../outside.js", "native.dll", "/abs.css", "x\\y.js", "project/bad.exe", "INDEX.HTML"):
        with ZipFile(path,"w") as z:
            z.writestr("addon.json",json.dumps(expected))
            z.writestr("index.html","test")
            z.writestr(name,"bad")
        # ZipInfo normalizes backslashes on Windows. Test the actual ZIP member bytes.
        path.write_bytes(path.read_bytes().replace(b"x/y.js", b"x\\y.js"))
        assert subprocess.run([exe,"addon",path],capture_output=True).returncode, name
