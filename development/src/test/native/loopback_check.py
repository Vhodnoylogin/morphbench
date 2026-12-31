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
    skel = mo/"mo2 vr test/mods/XP32 Maximum Skeleton Special Extended/meshes/actors/character/character assets/skeleton.nif"
    source = Path(tmp)/"original.nif"
    source.write_bytes(skel.read_bytes())
    p = subprocess.Popen([exe, "serve", root/"malebody_1.nif", "--tri", root/"malebody.tri", "--ru", "--catalog", manifest, "--skeleton", source],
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
        def export(recipe, status=200, origin=None, path="/api/workspace/skeleton"):
            conn = http.client.HTTPConnection(url.netloc, timeout=8)
            try:
                conn.request("POST", path, body=json.dumps(recipe),
                             headers={"Origin": origin or "http://"+url.netloc, "Content-Type": "application/json"})
                res = conn.getresponse()
                assert res.status == status, res.status
                return res.read()
            finally:
                conn.close()

        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"main/application"))
        from morphbench.physics.document import parse_document
        endpoint = "/api/physics/import"
        from morphbench.physics.havok.ppb import parse_document as parse_ppb
        stock=mo/"mo2 vr test/mods/Precision Physic Bodies 3.0/SKSE/Plugins/PPB_tuning.txt"
        complete="".join(f"capHandC1{k} 1\r\n" for k in ("Enable","AX","AY","AZ","BX","BY","BZ","R"))
        for text in [stock.read_bytes().decode(),complete,
                     "\ufeffcapForeR 2\n# \u0416\U0001f40d\ncapMirrorL 1\ncapMirrorL bad\n"+complete+
                     "capHandC1R 3bad\ncapHandC1R -1\ncapComC43AX 3\ncapComC44AX 4\n"]:
            doc=json.loads(export(dict(kind="ppb",text=text),path=endpoint))["document"]
            ref=parse_ppb(text)
            for key in ("text","groups","fields","capsules","controls","runtime_resolved","provenance"):
                assert doc[key]==ref[key],(key,str(doc[key])[:300],str(ref[key])[:300])
            assert [w["code"] for w in doc["warnings"]]==[w["code"] for w in ref["warnings"]]
            print("PPB",len(doc["fields"]),len(doc["capsules"]))
        for kind, source_text in [
            ("cbpc", "# \u0416\U0001f40d\r\n[NPC Pelvis [Pelv]]\n1,2,3,4 & 2,3,4,5 | 1,2,3,5 & 2,3,4,6\n"),
            ("fsmp", "<system><!-- \u0416\U0001f40d --><bone name='A'><mass>2.15</mass></bone></system>"),
        ]:
            doc = json.loads(export(dict(kind=kind, text=source_text), path=endpoint))["document"]
            ref = parse_document(kind, source_text)
            assert doc["text"] == source_text and len(doc["fields"]) == len(ref["fields"]) > 0
            for f, g in zip(doc["fields"], ref["fields"]):
                for key in ("start","end","value","line","id"):
                    assert f[key] == g[key], (key,f,g)
            if kind == "cbpc":
                assert doc["records"][0]["geometry"] == ref["records"][0]["geometry"]
        paths = list((mo/"mo2 se test/mods/CLAW Physics - FSMP Motion").rglob("*.xml"))
        for edition in ("se","vr"):
            paths.extend((mo/f"mo2 {edition} test/mods/CBPC - Physics with Collisions").rglob("*CollisionConfig*.txt"))
        assert len(paths) >= 7
        for path in paths:
            kind = "fsmp" if path.suffix == ".xml" else "cbpc"
            text = path.read_bytes().decode("utf8")
            doc = json.loads(export(dict(kind=kind, text=text), path=endpoint))["document"]
            ref = parse_document(kind, text)
            expected = [r for r in ref["records"] if r["type"] in ("contact","limits")]
            assert len(expected) == len(doc["records"]), (path.name,len(expected),len(doc["records"]))
            for left,right in zip(expected,doc["records"]):
                keys = ("node","shape","geometry","contact_context") if kind=="cbpc" else (
                    "body_a","body_b","linear","angular","frame","frame_supported","range_supported",
                    "linear_stiffness_fields","angular_equilibrium_fields")
                for key in keys:
                    assert left[key]==right[key], (path.name,key,left[key],right[key])
            print(path.name,len(expected))
        export(dict(kind="fsmp", text="<!DOCTYPE system><system/>"), 422, path=endpoint)
        export(dict(kind="cbpc", text="", sourceName="../bad"), 422, path=endpoint)

        recipe = dict(format="morphbench-workspace", version=1, source=page["source"], actions=[])
        assert export(recipe) == skel.read_bytes()
        export(recipe, 403, "http://other")
        export(dict(recipe, source=None), 422)
        cap = page["colliderEditor"]["capsules"][0]
        recipe["actions"].append(dict(method="collider_set", args=[cap["bone"],0,dict(radius=4, p1=[1,2,3])]))
        target = Path(tmp)/"edited.nif"
        target.write_bytes(export(recipe))
        report = json.loads(subprocess.check_output([exe, "havok", target]))
        leaf = next(c for b in report["bodies"] for c in b["shapes"] if c["leaf"] == cap["sourceBlock"])
        assert abs(leaf["radius"]-4)<1e-5 and max(abs(a-b) for a,b in zip(leaf["a"],[1,2,3]))<1e-5
        assert source.read_bytes() == skel.read_bytes()
        source.write_bytes(target.read_bytes())
        export(recipe, 422)
        request("/", 403, Host="other")
        request("/", 403, Origin="http://localhost")
        request("/", 403, **{"Sec-Fetch-Dest": "iframe"})
        request("/", 403, **{"Sec-Fetch-Site": "cross-site"})
        request("/../main.cpp", 404)
        models = json.loads(request("/api/catalog?all=1"))
        assert len(models) == 2 and models[0]["tri"] == "malebody.tri"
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
