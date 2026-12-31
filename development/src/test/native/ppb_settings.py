"""Compare PPB 3 installer and main INI precedence with the Python profile."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"main/application"))
from morphbench.physics.havok.ppb_target import PpbProfile

exe,mo=[Path(p).resolve() for p in sys.argv[1:]]
plugins=mo/"mo2 vr test/mods/Precision Physic Bodies 3.0/SKSE/Plugins"
stock=(plugins/"PPB_tuning.txt").read_text(encoding="utf8")
ini=(plugins/"PPB_Settings.ini").read_text(encoding="utf8")
defaults={p.name:p.read_text(encoding="utf8") for p in (plugins/"PPB/Choices").glob("*.ini")}
assert defaults
choices={"z.ini":"bPrivateWorlds=on\nbOtherPeople=false","A.ini":"bPrivateWorlds=0\nbCreatures=2"}
config="pcwOthers 1\npcwCreatures 1\nrigWorldRoom 1\nrigWorldPlayerBody 1\n"
cases=[(stock,ini,defaults),("",None,{}),(config,None,choices),(config,"",{}),
       (config,"\ufeffbPrivateWorlds=off\r\nbOtherPeople=1\rbFurniture = 0,0% # ok",choices),
       (config,"bYourBody=default\nbCreatures=unknown\nbPrivateWorlds=YES",choices),
       ("capMirrorL bad\ncapMirrorL 0.1\n",None,{"test.ini":"bYourBody=0%"})]
with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
    src=Path(tmp)/"profile.json"
    for tuning,settings,overrides in cases:
        src.write_text(json.dumps(dict(tuning=tuning,settings=settings,choices=overrides)))
        report=json.loads(subprocess.check_output([exe,"ppb-settings",src],timeout=15))
        expected=PpbProfile(tuning=tuning,settings=settings,overrides=overrides)
        for key in ("controls","worlds","notes"):
            assert report[key]==getattr(expected,key),(key,report[key],getattr(expected,key))
    for invalid in ({"a.ini":"","A.ini":""},{"../x.ini":""},{"x.ini":42}):
        src.write_text(json.dumps(dict(tuning="",settings=None,choices=invalid)))
        assert subprocess.run([exe,"ppb-settings",src],capture_output=True,timeout=15).returncode
print(len(cases),"PPB profiles and three rejections")
