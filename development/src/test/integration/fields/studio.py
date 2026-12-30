"""Run an isolated, real-browser round trip on an installed EYS NeverNude project."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def run(args, work):
    # An embedded interpreter omits this script directory from sys.path.
    sys.path[:0] = [str(args.app.resolve(strict=True)), str(HERE)]
    import numpy as np
    from morphbench import MorphBench, Config
    from morphbench.gui.serve import WebServer
    from morphbench.common.journal import Journal
    from morphbench.morphs.bodyslide import Library
    from morphbench.morphs.fields import read_recipe
    cfg = Config(work/"settings.json")
    if args.pynifly:
        cfg._values["pynifly"] = str(args.pynifly.resolve(strict=True))
    bench = MorphBench(cfg)
    root, bs = args.catalog.resolve(strict=True), args.library.resolve(strict=True)
    [model] = [r["name"] for r in bench.catalog(root)
               if r["name"].startswith("eys-"+args.family+"/") and r["name"].endswith("body_1.nif")]
    library = Library([bs])
    [entry] = [p for p in library.catalog() if p["osp"].lower() == f"eys-{args.family}.osp"]
    target = "Field UI " + args.family
    request = {"chrome": args.chrome, "library": str(bs), "project": entry["project"],
               "output": str(work), "target": target, "family": args.family}
    if args.pictures:
        args.pictures.mkdir(exist_ok=True)
        request["pictures"] = str(args.pictures.resolve())
    server = WebServer(bench, root=str(root), host="127.0.0.1", port=0, journal=Journal()).start()
    try:
        request["url"] = server.url + "?" + urlencode({"name": model})
        subprocess.run(["node", str(HERE/"studio.cjs")], input=json.dumps(request), text=True,
                       encoding="utf-8", check=True, timeout=240)
        source = read_recipe((work/"built.json").read_bytes())
        base = bench.field_editor().replay(source)
        assert len(base.changed) == 1
        part, slider = base.changed[0]
        moved = np.linalg.norm(base.delta(part, slider)-base.delta(part, slider, source=True), axis=1)
        assert np.flatnonzero(moved).tolist() == source["operations"][0]["indices"]
        assert (work/"changed.tri").read_bytes() == base.tri_patch()[0]
        assert bench.morph_source() == source["sources"]
        project = library.open(**entry, cfg=cfg)
        recipe = read_recipe((work/"source.json").read_bytes())
        project.editor.replay(recipe)
        data = (work/"project.zip").read_bytes()
        assert project.archive(target) == data
        overlay = work/"overlay"
        with ZipFile(BytesIO(data)) as archive:
            assert len(archive.namelist()) == 3
            archive.extractall(overlay)
        lib = Library([overlay/"CalienteTools/BodySlide", bs])
        [edited] = [p for p in lib.catalog() if p["project"] == target]
        check = lib.open(**edited, cfg=cfg)
        for shape, key in project.editor.changed:
            np.testing.assert_array_equal(check.editor.delta(shape,key), project.editor.delta(shape,key))
        print("Reopened", target, len(project.editor.changed), "edited fields")
        if args.build:
            from build_local import LocalBuild
            bs_copy = LocalBuild(bs, work)
            bs_copy.install(overlay / "CalienteTools/BodySlide")
            endpoints = bs_copy.build(target, bs_copy.zero(args.family), work / "generated")
            for weight, nif in zip((0, 100), endpoints):
                sample = MorphBench(cfg)
                sample.open(nif)
                rows = project.compare_trip(sample, weight)
                print(args.family, weight, "max absolute error", max(
                    v for row in rows.values() for v in row.get("fields", {}).values()))
            request["builds"] = [str(p) for p in endpoints]
            request["preset"] = bs_copy.zero(args.family) + " · " + ("HIMBO.xml" if args.family == "himbo" else "CBBE.xml")
            subprocess.run(["node", str(HERE/"studio.cjs")], input=json.dumps(request), text=True,
                           encoding="utf-8", check=True, timeout=120)
            with ZipFile(work / "meshes.zip") as archive:
                assert len(archive.namelist()) == 3
                for file in archive.namelist():
                    assert archive.read(file) == (work / "generated" / file).read_bytes()
    finally:
        server.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("--family", choices=["cbbe","3ba","himbo"], default="cbbe")
    parser.add_argument("--app", type=Path, default=HERE.parents[2] / "main/application")
    parser.add_argument("--pynifly", type=Path)
    parser.add_argument("--chrome")
    parser.add_argument("--build", action="store_true", help="Run a private copy of BodySlide 6.2.0")
    parser.add_argument("--pictures", type=Path, help="Optional local UI review on clothed models")
    with TemporaryDirectory(prefix="studio-") as tmp:
        run(parser.parse_args(), Path(tmp))
