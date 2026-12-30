"""Opt-in round trip on local NeverNude EYS projects. No third-party assets in Git."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np

HERE = Path(__file__).resolve().parent

BODIES = {"himbo": "HIMBO - Body HP", "cbbe": "CBBE", "3ba": "3BA"}
DETAIL = "EYS_ForearmTaper"
FOREARM = {"mirror": True, "protect": "joins", "fade": 2.35,
           "axis": {"start": [26.9, .2, 77], "end": [20.24, -4.77, 89.97], "radius": 7.5,
                    "feather": .36, "ramp": .22}}
ELBOW = {"mirror": True, "protect": "joins",
         "axis": {"start": [20.24, -4.77, 83.97], "end": [20.24, -4.77, 95.97],
                  "radius": 6, "feather": .9, "ramp": .45}}


def operations(editor, family):
    shape = BODIES[family]
    stock = "ArmsFore" if family == "himbo" else "ForearmSize"
    edits = [
        dict(op="gain", shape=shape, morph=stock, mask=ELBOW, amount=-.26 if family == "himbo" else -.08),
        dict(op="split", shape=shape, morph=DETAIL, mask=FOREARM, inside="MB_Arm", outside="MB_Rest"),
        dict(op="radial", shape=shape, morph=stock, mask=FOREARM, amount=-.035, target="MB_Taper")]
    for part in editor.meshes:
        if "EYS_RibContour" in editor.names(part):
            edits.append(dict(op="gain", shape=part, morph="EYS_RibContour", amount=-.1,
                              mask={"protect": "joins"}))
    return edits


def prepare(proj, family, dest, title):
    editor = proj.editor
    shape = BODIES[family]
    editor.apply(operations(editor, family))
    split = editor.delta(shape, "MB_Arm") + editor.delta(shape, "MB_Rest")
    np.testing.assert_allclose(split, editor.delta(shape, DETAIL), rtol=1e-6, atol=1e-7)
    assert editor.preview(shape, "MB_Taper", protection="joins")["metrics"]["joinShift"] == 0
    filename = dest / (family + ".zip")
    proj.export(title, filename)
    with ZipFile(filename) as archive:
        assert sorted(Path(n).suffix for n in archive.namelist()) == [".osd", ".osp", ".xml"]
        assert all(n.startswith("CalienteTools/BodySlide/") for n in archive.namelist())
    recipe = editor.recipe()
    with (dest / (family + ".json")).open("x", encoding="utf-8") as f:
        json.dump(recipe, f)
    assert editor.replay(recipe).recipe() == recipe
    assert proj.archive(title) == filename.read_bytes()
    root = ET.Element("SliderPresets")
    preset = ET.SubElement(root, "Preset", name=f"MB Probe {family}", set=title)
    ET.SubElement(preset, "Group", name=title)
    for size, value in (("small", "45"), ("big", "100")):
        ET.SubElement(preset, "SetSlider", name="MB_Taper", size=size, value=value)
    with (dest / (family + ".xml")).open("xb") as stream:
        ET.ElementTree(root).write(stream, encoding="utf-8", xml_declaration=True)
    print(family, "prepared", len(editor.changed), "fields", sha256(filename.read_bytes()).hexdigest()[:16])


def verify(proj, family, dest, builds, bench):
    from morphbench.morphs.fields import dense, read_recipe
    editor = proj.editor.replay(read_recipe((dest / (family + ".json")).read_bytes()))
    shape = BODIES[family]
    rows = []
    for weight in (0, 100):
        def built(label):
            files = list((builds / (label + "-" + family)).rglob(f"*_{weight//100}.nif"))
            assert len(files) == 1, files
            return files[0]
        original, neutral = built("eys"), built("mb")
        assert original.read_bytes() == neutral.read_bytes(), family
        bench.open(neutral)
        report = proj.compare_trip(bench, weight)
        tri_hash = bench.morph_set.source_sha256
        final = bench.model.shape(shape)
        # The rebuilt body must expose the entire input set, not just the edited controls.
        expected_keys = {key for key in editor.base[shape] if key.startswith("EYS_")}
        assert {key for key in bench.morph_set.by_shape[shape] if key.startswith("EYS_")} == expected_keys
        n = final.vertex_count
        for part in editor.meshes:
            keep = proj.visible_rows(part, weight)
            for key in editor.names(part):
                if not key.startswith("EYS_"):
                    continue
                field = bench.morph_set.get(part, key)
                delta = editor.delta(part, key)[keep]
                if np.any(delta):
                    assert field is not None
                    np.testing.assert_allclose(dense(field, len(keep)), delta, atol=.0002, rtol=0)
        offsets = dense(bench.morph_set.get(shape, "MB_Taper"), n)
        assert np.any(offsets)
        bench.open(built("probe"))
        assert tri_hash == bench.morph_set.source_sha256
        actual = bench.model.shape(shape).verts - final.verts
        expected = offsets * (.45 if weight == 0 else 1)
        assert np.any(actual)
        np.testing.assert_allclose(actual, expected, atol=.0002, rtol=0)
        print(family, weight, "EYS channels", len(expected_keys), "vertices", report[shape]["source"], n,
              "max delta", max(err for record in report.values() for err in record.get("fields", {}).values()),
              "max probe", float(np.abs(actual - expected).max()))
        rows.append(tri_hash)
    assert rows[0] == rows[1]


def rebuild(proj, family, dest, bench, builder):
    title = "MB Test " + family
    overlay = builder.work / family
    with ZipFile(dest / (family + ".zip")) as archive:
        archive.extractall(overlay)
    builder.install(overlay / "CalienteTools/BodySlide")
    with (builder.bs / "SliderPresets" / f"MB-Test-{family}.xml").open("xb") as stream:
        stream.write((dest / (family + ".xml")).read_bytes())
    for label, group, preset in (("eys", "EYS " + family.upper(), builder.zero(family)),
                                 ("mb", title, builder.zero(family)),
                                 ("probe", title, "MB Probe " + family)):
        builder.build(group, preset, builder.work / (label + "-" + family))
    verify(proj, family, dest, builder.work, bench)
    # The installed overlay built by group and the in-memory project built by
    # exact name must give identical assets, including BODYTRI and the UV block.
    preset_file = "HIMBO.xml" if family == "himbo" else "CBBE.xml"
    result = proj.with_preset(preset_file, builder.zero(family)).build()
    from morphbench.morphs import outfit_resources
    assert result.report["outfitStudioSha256"] == outfit_resources.EXECUTABLE
    output = builder.work / ("mb-" + family)
    assert result.report["files"] == {p.relative_to(output).as_posix(): sha256(p.read_bytes()).hexdigest()
                                      for p in output.rglob("*") if p.is_file()}
    with ZipFile(result.export(builder.work / (family + ".zip"))) as archive:
        assert set(archive.namelist()) == set(result.report["files"])
        for rel in archive.namelist():
            assert archive.read(rel) == (output / rel).read_bytes()
    print(family, "private build matched the overlay", sum(map(len, result.report["fields"].values())), "fields")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--app", type=Path, default=HERE.parents[2] / "main/application")
    parser.add_argument("--pynifly", type=Path)
    parser.add_argument("--eys-channels", type=int, choices=(10, 22), default=10,
                        help="Expected EYS slider count on each input body")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=Path)
    mode.add_argument("--build", action="store_true", help="Also rebuild with private BodySlide 6.2.0")
    args = parser.parse_args()
    # An embedded interpreter omits this script directory from sys.path.
    sys.path[:0] = [str(args.app.resolve(strict=True)), str(HERE)]
    from morphbench import MorphBench, Config
    from morphbench.morphs.bodyslide import Library
    from build_local import LocalBuild
    dest = args.destination
    if not args.check:
        dest.mkdir()
    cfg = Config(dest / "settings.json")
    if args.pynifly:
        cfg._values["pynifly"] = str(args.pynifly.resolve(strict=True))
    bench = MorphBench(cfg)
    library = Library([args.library])
    sets = library.catalog()
    with TemporaryDirectory(prefix="field-tests-") as tmp:
        builder = LocalBuild(args.library, Path(tmp)) if args.build else None
        for family in BODIES:
            [entry] = [p for p in sets if p["osp"].lower() == f"eys-{family}.osp"]
            proj = library.open(**entry, cfg=bench.cfg)
            actual = sum(name.startswith("EYS_") for name in proj.editor.base[BODIES[family]])
            assert actual == args.eys_channels, (family, actual, args.eys_channels)
            if args.check:
                verify(proj, family, dest, args.check, bench)
            else:
                prepare(proj, family, dest, "MB Test " + family)
                if builder:
                    rebuild(proj, family, dest, bench, builder)


if __name__ == "__main__":
    main()
