"""Check HTTP transport with the same real inputs as the standalone viewer."""
import http.client
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

exe, mo = map(Path, sys.argv[1:])
root = mo / "mo2 se test/mods/BodySlide Output - NeverNude/meshes/actors/character/character assets"
from tempfile import TemporaryDirectory
with TemporaryDirectory(dir=exe.parent) as tmp:
    manifest = Path(tmp)/"models.json"
    manifest.write_text(json.dumps([{"name": "CBBE/body", "nif": str((root/"femalebody_1.nif").resolve()),
                                     "tri": str((root/"femalebody.tri").resolve())}]))
    p = subprocess.Popen([exe, "serve", root/"malebody_1.nif", "--tri", root/"malebody.tri", "--ru", "--catalog", manifest],
                      stdout=subprocess.PIPE)
    try:
        url = urlsplit(p.stdout.readline().decode().strip())
        assert url.hostname == "127.0.0.1" and url.port

        def request(path, status=200, **headers):
            conn = http.client.HTTPConnection(url.netloc, timeout=8)
            try:
                conn.request("GET", path, headers=headers)
                reply = conn.getresponse()
                assert reply.status == status, (path, reply.status)
                assert reply.getheader("X-Frame-Options") == "DENY"
                return reply.read()
            finally:
                conn.close()

        assert json.loads(request("/api/environment"))["pid"] == p.pid
        html = request("/").decode()
        page = json.loads(html.split('id="mb-data"', 1)[1].split(">", 1)[1].split("</script>", 1)[0])
        assert page == json.loads(request("/api/payload"))
        assert "ArmsFore" in page["morphs"] and len(page["morphs"]) == 124
        request("/", 403, Host="other")
        request("/", 403, Origin="http://localhost")
        request("/", 403, **{"Sec-Fetch-Dest": "iframe"})
        request("/", 403, **{"Sec-Fetch-Site": "cross-site"})
        request("/../main.cpp", 404)
        assert len(json.loads(request("/api/catalog?all=1"))) == 2
        request("/api/payload?name=unknown", 404)
        request("/api/payload?name=%xx", 400)
        preview = json.loads(request("/api/preview-payload?root=.&name=CBBE%2Fbody&all=1"))
        assert "ForearmSize" in preview["morphs"]
        assert page == json.loads(request("/api/payload"))
        assert preview == json.loads(request("/api/payload?name=CBBE%2Fbody"))
        print("HIMBO 124 fields, embedded and HTTP data identical, origin controls passed")
    finally:
        p.terminate()
        p.wait(timeout=10)
