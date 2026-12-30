"""Measure what the installed Outfit Studio XML automation preserves on a file round trip."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import numpy as np


def exercise(library, nif, *, tri=None, shape=None, action=None, reference="female"):
    """Use the same pinned, private tool as the application. No configured paths are inherited."""
    from morphbench.common.windows_process import run_hidden
    from morphbench.morphs.bodyslide_tool import stage_file, stage_tool, xml

    with TemporaryDirectory(prefix="os-control-") as folder:
        root = Path(folder)
        tool, output = stage_tool(library, root, skeleton=reference)
        files = {path: path.read_bytes() for path in (nif, tri) if path}
        for path, data in files.items():
            stage_file(root / "Data" / path.name, data)
        if not tri:
            cfg = ET.parse(tool / "Config.xml")
            cfg.find("Anim/DefaultSkeletonReference").text = "res/reference.nif"
            (tool / "Config.xml").write_bytes(xml(cfg.getroot()))
            stage_file(tool / "res/reference.nif", files[nif])
        script = ET.Element("AutomationScript", name="Check")

        def step(command, **parameters):
            row = ET.SubElement(script, "Step", type=command, active="true")
            for key, value in parameters.items():
                ET.SubElement(row, key).text = str(value)

        step("ImportFile", FilePath=root / "Data" / nif.name, TRISliders="false")
        if tri:
            step("ImportSliderData", SliderDataFile=root / "Data" / tri.name)
            if action:
                step("NegateSlider", SliderNames=action, TargetMeshes=shape)
            result = output / "body.tri"
            step("ExportFile", FilePath=result, WithRef="true", TargetMeshes=shape, HeadTri="false")
        else:
            if action == "EditBone":
                step(action, BoneName="NPC Pelvis [Pelv]", ParentBone="NPC COM [COM ]", TransZ="7.25")
            if action == "AddCustomBone":
                step(action, BoneName="MB_Temporary", ParentBone="NPC Pelvis [Pelv]",
                     TransX="2.5", TransY="-3", TransZ="7.25")
            result = output / "skeleton.nif"
            step("ExportFile", FilePath=result, WithRef="true")
        stage_file(tool / "Automations/Check.xml", xml(script))
        code = 0
        try:
            run_hidden([str(tool / "OutfitStudio.exe"), "--automation", "Check"], cwd=tool)
        except subprocess.CalledProcessError as exc:
            code = exc.returncode
        assert all(path.read_bytes() == data == (root / "Data" / path.name).read_bytes()
                   for path, data in files.items())
        assert code == (10 if action == "EditBone" else 0), (action, code)
        assert result.stat().st_size > 0
        print(nif.name, sha256(files[nif]).hexdigest()[:12], action or "unchanged", "exit", code, end=" ")
        if tri:
            check_fields(tri, result, shape, action)
        else:
            check_blocks(nif, result)


def check_fields(source, result, selected, action):
    from morphbench.morphs.trip import xyz

    def read(path):
        with path.open("rb") as file:
            shapes = xyz(file, path)
            return {(s, k): m for s, fields in shapes.items() for k, m in fields.items()}, file.read()

    before, uv = read(source)
    after, exported_uv = read(result)
    assert before.keys() == after.keys()
    changed = lost = 0
    worst = 0.
    if action:
        assert (selected, action) in before
    for key, original in before.items():
        saved = after[key]
        indices = np.union1d(original.indices, saved.indices)
        values = np.zeros((2, len(indices), 3), np.float32)
        for row, m in zip(values, (original, saved)):
            row[np.searchsorted(indices, m.indices)] = m.offsets
        if key == (selected, action):
            assert np.max(np.abs(values[0])) > .01
            values[0] *= -1
        error = float(np.abs(values[1] - values[0]).max(initial=0))
        worst = max(worst, error)
        changed += error > 0
        lost += int(np.count_nonzero(values[0].any(axis=1) & ~values[1].any(axis=1)))
    print("XYZ with error", changed, "/", len(before), "lost nonzero rows", lost,
          "max", worst, "UV section identical", uv == exported_uv)
    # A successful sign change and an unchanged neighbouring field are separate claims.
    assert 0 < worst < .001 and lost > 0


def check_blocks(source, result):
    from morphbench.common.nifpatch import NifPatch

    def content(path):
        f = NifPatch(path)
        return [(name, f.raw[f.offsets[i]:f.offsets[i] + f.sizes[i]]) for i, name in enumerate(f.types)]

    original = content(source)
    assert original == content(result)
    print("identical blocks", len(original))


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("actors", type=Path, help="XP32 meshes/actors")
    parser.add_argument("--app", type=Path, default=here.parents[2] / "main/application")
    args = parser.parse_args()
    sys.path[:0] = [str(args.app.resolve(strict=True)), str(here)]
    from morphbench.morphs.bodyslide import Library
    from sdk import CASES
    library = Library([args.library])
    for family, (shape, key, *_rest) in CASES.items():
        root = args.catalog / ("stock-" + family)
        [nif], [tri] = root.rglob("*_1.nif"), root.rglob("*.tri")
        for action in (None, key):
            exercise(library, nif, tri=tri, shape=shape, action=action,
                     reference="male" if family == "himbo" else "female")
    male = args.actors / "character/character assets/skeleton.nif"
    for action in (None, "EditBone", "AddCustomBone"):
        exercise(library, male, action=action)
    for path in ("character/character assets female/skeleton_female.nif",
                 "canine/character assets wolf/skeleton.nif", "werewolfbeast/character assets/skeleton.nif"):
        exercise(library, args.actors / path)


if __name__ == "__main__":
    main()
