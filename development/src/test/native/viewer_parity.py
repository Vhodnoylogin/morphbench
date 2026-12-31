"""Check browser-compatible geometry against the 0.14 payload, with no installed asset writes."""
import json
import sys
import subprocess
import tempfile
from pathlib import Path
from base64 import b64decode

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench import MorphBench
from morphbench.morphs.fields import preview_source
from morphbench.gui.web import WebPage

exe,mo=[Path(p).resolve() for p in sys.argv[1:]]


def decode(d):
    if "exactOffsets" in d:
        return np.frombuffer(b64decode(d["exactOffsets"]),"<f4")
    return (np.frombuffer(b64decode(d["offsets"]),"<i2").astype(float)*d["scale"]).astype("<f4")


for mod,stem in (("NeverNude","femalebody"),("NeverNude","malebody"),("CLAW NeverNude HIMBO and 3BA","femalebody")):
    root=mo/f"mo2 se test/mods/BodySlide Output - {mod}/meshes/actors/character/character assets"
    for weight in (0,1):
        nif=root/f"{stem}_{weight}.nif"
        tri=root/f"{stem}.tri"
        bench=MorphBench()
        bench.open(nif,tri,skeleton="")
        ref=WebPage(bench).payload()
        with tempfile.TemporaryDirectory(dir=exe.parent) as d:
            out=Path(d)/"viewer.html"
            subprocess.run([exe,"web",nif,"--tri",tri,"--out",out],check=True)
            html=out.read_text(encoding="utf-8")
            data=json.loads(html.split('id="mb-data"',1)[1].split(">",1)[1].split("</script>",1)[0])
        assert data["fieldSource"] == preview_source(bench.model,bench.morph_set)
        assert data["morphSource"]==ref["morphSource"]
        assert data["morphBinding"]==ref["morphBinding"]
        assert data["physics"]["nifIdentity"]==ref["physics"]["nifIdentity"]
        assert data["fileVisibility"]["counts"]==ref["fileVisibility"]["counts"]
        assert data["fileVisibility"]["shapes"]==ref["fileVisibility"]["shapes"]
        assert set(data["morphs"])==set(ref["morphs"])
        for shape,other in zip(data["shapes"],ref["shapes"],strict=True):
            for key in ("name","vertexCount","vertices","triangles","boneNames","boneKey","heldBones","addonFrame"):
                assert shape[key]==other[key],(nif,shape["name"],key)
        assert set(data["deltas"])==set(ref["deltas"])
        count=0
        for name,group in ref["deltas"].items():
            assert set(data["deltas"][name])==set(group)
            for shape,expected in group.items():
                actual=data["deltas"][name][shape]
                assert actual["indices"]==expected["indices"]
                np.testing.assert_array_equal(decode(actual),decode(expected))
                count+=actual["count"]
        print(mod,nif.name,count)
