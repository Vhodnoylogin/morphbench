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

from contextlib import closing
from http.client import HTTPConnection
from urllib.parse import urlsplit

root = builds.parent/"Mo2/mo2 se test/mods/BodySlide Output - NeverNude/meshes/actors/character/character assets"
args = [a for name in sources for a in ("--addon", builds/name)]
with subprocess.Popen([exe,"serve",root/"malebody_1.nif",*args],stdout=subprocess.PIPE) as p:
    try:
        url = urlsplit(p.stdout.readline().decode().strip())

        def get(path, dest, status=200):
            with closing(HTTPConnection(url.netloc, timeout=6)) as http:
                http.request("GET",path,headers={"Sec-Fetch-Dest":dest})
                response = http.getresponse()
                assert response.status == status, (path, response.status)
                if dest=="iframe" and status==200:
                    policy = response.getheader("Content-Security-Policy")
                    assert "sandbox allow-scripts" in policy and "connect-src 'none'" in policy
                return response.read()

        entries = json.loads(get("/api/addons?rescan=1","empty"))["addons"]
        assert len(entries)==3
        for name in sources:
            with ZipFile(builds/name) as package:
                entry = next(e for e in entries if e["id"] == json.loads(package.read("addon.json"))["id"])
            base = f"/addon-assets/{entry['id']}/{entry['generation']}/"
            with ZipFile(builds/name) as z:
                for f in z.namelist():
                    assert get(base+f,"iframe" if f==entry["entry"] else "script")==z.read(f)
            get(base.replace(entry["generation"],"invalid")+entry["entry"], "iframe",404)
        assert get("/web/addon-sdk.js","script")
        get("/api/payload","iframe",403)
    finally:
        p.terminate()
        p.wait(timeout=10)


def post(action, body, status=200):
    mime = "application/zip"
    if isinstance(body, dict):
        mime, body = "application/json", json.dumps(body).encode()
    with closing(HTTPConnection(url.netloc, timeout=6)) as http:
        http.request("POST","/api/addons/"+action,body,
                     {"Origin":"http://"+url.netloc,"Content-Type":mime})
        resp = http.getresponse()
        assert resp.status==status, (action,resp.status,resp.read())
        return json.loads(resp.read())


with tempfile.TemporaryDirectory(dir=exe.parent) as store:
    data = (builds/sources[0]).read_bytes()
    for restart in range(3):
        with subprocess.Popen([exe,"serve",root/"malebody_1.nif","--addon-store",store],stdout=subprocess.PIPE) as p:
            try:
                url = urlsplit(p.stdout.readline().decode().strip())
                rows = json.loads(get("/api/addons","empty"))["addons"]
                if restart==0:
                    assert not rows
                    entry = post("install",data)
                    assert not entry["enabled"]
                    asset = f"/addon-assets/{entry['id']}/{entry['generation']}/{entry['entry']}"
                    get(asset,"iframe",404)
                    post("install",data,422)
                    toggle = {"id":entry["id"],"enabled":True}
                    post("enabled",toggle)
                    post("update",data,422)
                    assert get(asset,"iframe")
                elif restart==1:
                    assert rows==[dict(entry,enabled=True)]
                    assert get(asset,"iframe")
                    post("enabled",dict(toggle,enabled=False))
                    post("update",b"broken",422)
                    assert post("update",data)==entry
                else:
                    assert rows==[entry]
                    get(asset,"iframe",404)
            finally:
                p.terminate()
                p.wait(timeout=10)
print("Install, duplicate rejection, activation, update and two restarts passed")
