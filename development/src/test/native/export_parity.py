"""Compare engine-readable sections independently of translated comments."""
import json
from pathlib import Path
import subprocess
import tempfile
import sys
from xml.etree import ElementTree as ET

app = Path(__file__).resolve().parents[2]/"main/application"
sys.path.insert(0,str(app))
from morphbench.physics import cbpc, fsmp

cfg=json.loads((app/"morphbench.json").read_text(encoding="utf-8-sig"))
exe=Path(sys.argv[1])
cap=dict(p1=[1.0123456,0,-.0054],p2=[-1.5555,4,0],radius=3.4567)
links=[dict(bone=k,parent=p,shapes=['Shape & "part"','Mesh'],capsule=c,points=0)
       for k,p,c in (("Upper",None,None),("Lower","Upper",cap),("Other","Upper",cap),("Tip","Lower",cap))]
row=dict(fit=True,chain="NPC EarL [EarL]Bone",links=links,tail=["Tip"],anchors=[],parent="Outside & Root")


def lines(text):
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def tree(element):
    return element.tag, element.attrib,(element.text or "").strip(),list(map(tree,element))


def generate(rows,config,valid=True):
    with tempfile.TemporaryDirectory(dir=exe.resolve().parent) as d:
        request=Path(d)/"chains.json"
        request.write_text(json.dumps(dict(rows=rows,config=config)))
        result={}
        for engine in ["fsmp","cbpc"]:
            path=Path(d)/engine
            p=subprocess.run([exe,"export-"+engine,request,"--out",path],capture_output=True)
            if not valid:
                assert p.returncode==1 and not path.exists()
                continue
            assert p.returncode==0,p.stderr
            if engine=="fsmp":
                result["system.xml"]=path.read_text(encoding="utf-8")
            else:
                result.update(json.loads(path.read_bytes()))
        return result


for static in (0,1,2,5):
    for parent,anchors in ((None,[]),("Outside & Root",[]),(None,["Upper"])):
        rows=[row|dict(parent=parent,anchors=anchors),row|dict(fit=False)]
        config=cfg|dict(smpStaticLinks=static)
        files=generate(rows,config)
        xml=files.pop("system.xml")
        expected=fsmp.text(rows,[],config)
        assert tree(ET.fromstring(xml))==tree(ET.fromstring(expected))
        combined="".join(files[key] for key in ("CBPCMasterConfig.txt","CBPConfig.txt","CBPCollisionConfig.txt"))
        assert lines(combined)==lines(cbpc.text(rows,[],config))
print("12 FSMP XML and 36 CBPC sections agree")
generate([row|dict(links=[links[0]|dict(bone="Bad\nname")])],cfg,False)
