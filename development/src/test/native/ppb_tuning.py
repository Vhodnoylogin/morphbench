"""PPB lexical parity, stale input protection and byte-exact span editing."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench.physics.havok import ppb

exe,mo=[Path(p).resolve() for p in sys.argv[1:]]
stock=mo/"mo2 vr test/mods/Precision Physic Bodies 3.0/SKSE/Plugins/PPB_tuning.txt"
edge=b"\xef\xbb\xbfcapForeR 3\ncapForeC01R 4\ncapForeC4R 4\ncapForeR +2.45e-2;old\r\ncapForeR 2.7 # a\ncapMirrorL 1\ncapForeAX 3bad\ncapForeAY 1e-60\ncapComC43BX -2.0\n"
with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
    root=Path(tmp)
    src=root/"input.txt"
    job=root/"job.json"
    out=root/"edited.txt"
    for raw in (stock.read_bytes(),edge):
        src.write_bytes(raw)
        text=raw.decode()
        fields=ppb.parse_document(text)["fields"]
        report=json.loads(subprocess.check_output([exe,"ppb-fields",src]))
        digest=hashlib.sha256(raw).hexdigest()
        assert report["sourceSha256"]==digest
        assert len(report["fields"])==len(fields)>0
        for a,b in zip(report["fields"],fields):
            assert a["label"]==b["key"] and a["token"]==text[b["start"]:b["end"]]
            assert a["offset"]==len(text[:b["start"]].encode())
        i=next(i for i,f in enumerate(fields) if f["parameter"]=="R")
        cmd=[exe,"edit-ppb",src,job,"--out",out]
        for sha,value in [("0"*64,4),(digest,0),(digest,-1),(digest,1e-60),(digest,4.25)]:
            job.write_text(json.dumps(dict(sourceSha256=sha,changes=[dict(field=i,value=value)])))
            result=subprocess.run(cmd,capture_output=True)
            if value!=4.25:
                assert result.returncode and not out.exists()
            else:
                f=fields[i]
                assert not result.returncode and out.read_bytes()==(text[:f["start"]]+"4.25"+text[f["end"]:]).encode()
                out.unlink()
        print(len(fields),"PPB fields")
