"""Exercise the public SDK in an actual iframe, then replay every export in Python."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
CASES = {"himbo": ("HIMBO - Body HP", "ArmsFore", 1006, 5496, [-.259350129, 1.050967806, .268298767]),
         "cbbe": ("CBBE", "ForearmSize", 864, 10711, [-.413276801, -.033291916, .512855160]),
         "3ba": ("3BA", "ForearmSize", 858, 2649, [-.413178438, -.033268344, .512733098])}


def run(opts, work):
    sys.path.insert(0, str(opts.app.resolve()))
    import numpy as np
    from morphbench import MorphBench, Config
    from morphbench.gui.serve import WebServer
    from morphbench.common.journal import Journal
    addon = work/"plugins/field-check"
    addon.mkdir(parents=True)
    (addon/"addon.json").write_text(json.dumps({"id": "field-check", "name": "Field SDK test",
        "version": "1.0.0", "apiVersion": 1, "entry": "index.html"}), encoding="utf-8")
    (addon/"index.html").write_text('<!doctype html><meta charset="utf-8">'
        '<script src="/web/addon-sdk.js" defer></script><body>Field test</body>', encoding="utf-8")
    cfg = Config(work/"settings.json")
    cfg._values["addonDirectory"] = str(work/"plugins")
    if opts.pynifly:
        cfg._values["pynifly"] = str(opts.pynifly.resolve(strict=True))
    bench = MorphBench(cfg)
    bench.addon_enable("field-check", True)
    root = opts.catalog.resolve(strict=True)
    entries = [r["name"] for r in bench.catalog(root)]
    cases = []
    for prefix in ("stock", "eys"):
        for family, control in CASES.items():
            for weight in (0, 1):
                [entry] = [n for n in entries if n.startswith(prefix+"-"+family+"/") and
                           n.endswith("body_"+str(weight)+".nif")]
                check = MorphBench(cfg)
                check.open_entry(entry, str(root))
                editor = check.field_editor()
                garment = next((s, m) for s in editor.meshes if s != control[0]
                               for m in editor.names(s) if editor.get(s, m)["indices"])
                cases.append(dict(name=entry, garment=garment, known=control if prefix == "stock" else None,
                                  shape=control[0], morph=control[1] if prefix == "stock" else "EYS_ForearmTaper"))
    server = WebServer(bench, root=str(root), host="127.0.0.1", port=0, journal=Journal()).start()
    try:
        request = dict(url=server.url + "?" + urlencode(dict(name=entries[0], addon="field-check")),
                       chrome=opts.chrome, cases=cases, output=str(work))
        subprocess.run(["node", str(HERE/"sdk.cjs")], input=json.dumps(request), text=True, check=True, timeout=360)
        for index, case in enumerate(cases):
            receipt = json.loads((work/f"{index}.json").read_text(encoding="utf-8"))
            check = MorphBench(cfg)
            check.open_entry(case["name"], str(root))
            fields = check.field_editor().replay(receipt["recipe"])
            delta = fields.delta(case["shape"], case["morph"])
            expected = fields.delta(case["shape"], case["morph"], source=True)
            expected[receipt["index"]] *= .5
            np.testing.assert_array_equal(delta, expected)
        print("Python replay", len(cases))
    finally:
        server.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--app", type=Path, default=HERE.parents[2] / "main/application")
    parser.add_argument("--pynifly", type=Path)
    parser.add_argument("--chrome")
    with TemporaryDirectory(prefix="field-sdk-") as scratch:
        run(parser.parse_args(), Path(scratch))
