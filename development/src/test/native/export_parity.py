"""Compare engine-readable sections independently of translated comments."""
import json
from pathlib import Path
import subprocess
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


for static in (0,1,2,5):
    for parent,anchors in ((None,[]),("Outside & Root",[]),(None,["Upper"])):
        rows=[row|dict(parent=parent,anchors=anchors),row|dict(fit=False)]
        config=cfg|dict(smpStaticLinks=static)
        files=json.loads(subprocess.check_output([exe],input=json.dumps(dict(rows=rows,config=config)).encode()))
        xml=files.pop("system.xml")
        expected=fsmp.text(rows,[],config)
        assert tree(ET.fromstring(xml))==tree(ET.fromstring(expected))
        combined="".join(files[key] for key in ("CBPCMasterConfig.txt","CBPConfig.txt","CBPCollisionConfig.txt"))
        assert lines(combined)==lines(cbpc.text(rows,[],config))
print("12 FSMP XML and 36 CBPC sections agree")
for bad in (dict(links=[links[0]|dict(bone="Bad\nname")]),dict(links=[links[1]|dict(capsule=cap|dict(radius=-1))])):
    p=subprocess.run([exe],input=json.dumps(dict(rows=[row|bad],config=cfg)).encode(),capture_output=True)
    assert p.returncode==1 and not p.stdout
