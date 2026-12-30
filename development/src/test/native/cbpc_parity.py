"""Compare exact Float32 projections and CBPC declaration scope against 0.14."""
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main/application"))
from morphbench.physics.cbpc import _cbpc, _cbpc_component, float32


def expected(text):
    data = dict(records=[], warnings=[])

    def field(start, end, *args, **kwargs):
        return float(text[start:end])

    _cbpc(text, data, lambda *a, **kw: 1, field)
    for row in data["records"]:
        if row["type"] != "contact":
            continue
        g = row["geometry"]
        out = []
        for weight in (0, 1, 33.33, 50, 99, 100):
            w = float32(weight)
            mix = float32(w * float32(.01))
            out.append([[_cbpc_component(lo, hi, w, mix, radius=i == 3)
                         for i, (lo, hi) in enumerate(zip(a, b))] for a, b in zip(g["low"], g["high"])])
        yield [row["node"], row["contact_context"], row["line"], out]


exe, mo = map(Path, sys.argv[1:])
examples = ["[X]\n1,2,3,4 & 2,3,4,5 | 1,2,3,4\n[bad\n1,2,3,4"]
for scope in ("", "[Options]", "[ColliderNodes]\nX", "[PlayerNodes]\nX\nX",
              "[AffectedNodes]\nOther", "[AffectedNodes]\nX (@)", "[ColliderNodes]\nNPC Root [Root]"):
    examples.append(scope+"\n[X]\n1,2,3,4 & 2,3,4,5 | 1,2,3,4 & 1,2,3,4\n"
                    "[NPC Root [Root]]\n2,3,4,5\n[X]:0.2\n2,3,4,5\n[Y]\n1,2,3,4")
examples.append("[X]\n1,2,3,4\n[ColliderNodes]\nX")
for edition in ("se", "vr"):
    sources = list((mo / f"mo2 {edition} test/mods/CBPC - Physics with Collisions").rglob("*CollisionConfig*.txt"))
    assert sources
    examples.extend(path.read_text(encoding="utf-8-sig") for path in sources)
total = 0
for i, text in enumerate(examples):
    ref = list(expected(text))
    native = json.loads(subprocess.check_output([exe], input=text.encode()))
    assert len(ref)==len(native), (i,len(ref),len(native))
    for a,b in zip(ref,native):
        assert a==b,(i,a,b)
    total += len(ref)
print(len(examples), "documents", total, "shapes", total*6, "weight comparisons")
