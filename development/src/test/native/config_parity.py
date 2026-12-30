from pathlib import Path
import json
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench.physics.document import parse_document

exe, mo = [Path(x).resolve() for x in sys.argv[1:]]
mods=mo/"mo2 se test/mods"
paths=list((mods/"CLAW Physics - FSMP Motion").rglob("*.xml"))
for edition in ("se","vr"):
    paths.extend((mo/f"mo2 {edition} test/mods/CBPC - Physics with Collisions").rglob("*CollisionConfig*.txt"))
assert len(paths)>=7
with tempfile.TemporaryDirectory(dir=exe.parent) as d:
    work=Path(d)
    example=work/"sample.xml"
    example.write_bytes(b'<?xml version="1.0"?><system><!-- 45 --><bone name="123"><tag>7</tag><mass>2.00</mass><vec x="0.12" y="3"/></bone></system>')
    paths.append(example)
    for i,path in enumerate(paths):
        fields=json.loads(subprocess.check_output([exe,"config-fields",path]))
        raw=path.read_bytes()
        text=raw.decode("utf8")
        ref=parse_document("fsmp" if path.suffix==".xml" else "cbpc",text)
        expected=[(len(text[:f["start"]].encode()),text[f["start"]:f["end"]]) for f in ref["fields"] if f.get("editable",True)]
        actual=[(f["offset"],f["token"]) for f in fields["fields"]]
        assert actual==expected,(path,len(actual),len(expected),list(set(actual)^set(expected))[:6])
        assert actual
        changes=[dict(field=k,value=1.25) for k in sorted({0,len(actual)//2,len(actual)-1})]
        output=work/(str(i)+path.suffix)
        job=work/"job.json"
        job.write_text(json.dumps(dict(sourceSha256=fields["sourceSha256"],changes=changes)))
        subprocess.run([exe,"edit-config",path,job,"--out",output],check=True)
        for change in reversed(changes):
            start,token=actual[change["field"]]
            raw=raw[:start]+b"1.25"+raw[start+len(token):]
        assert output.read_bytes()==raw
        again=json.loads(subprocess.check_output([exe,"config-fields",output]))
        assert len(again["fields"])==len(actual)
        assert all(again["fields"][c["field"]]["token"]=="1.25" for c in changes)
        print(path.name,len(actual))
    txt=work/"negative.txt"
    txt.write_bytes(b"[Bone]\r\n1, 2, 3, 4 # 42\r\n")
    fields=json.loads(subprocess.check_output([exe,"config-fields",txt]))
    for changes in ([dict(field=3,value=-1)], [dict(field=0,value=1)]*2, [dict(field=0,value=1e40)]):
        job.write_text(json.dumps(dict(sourceSha256=fields["sourceSha256"],changes=changes)))
        p=subprocess.run([exe,"edit-config",txt,job,"--out",work/"bad.txt"], capture_output=True)
        assert p.returncode==1 and not (work/"bad.txt").exists()
