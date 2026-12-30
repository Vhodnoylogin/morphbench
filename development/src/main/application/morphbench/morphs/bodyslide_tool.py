"""Stage the reference CLI without trusting a library's config, plugins or DLLs."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from ..common.i18n import t
from ..common.windows_process import run_hidden
from .bodyslide_library import relative, xml

VERSION = "6.2.0"
EXECUTABLE = "356a6b79de9efe5ecbf5cad136193dd1f29ef21e5b7976f7981c889139445a3a"
RESOURCES = "99f66898bde5f357d36dc8beb59a01b564b2dd2158cc92162548220555986278"
XRC = "BodySlide BatchBuild Settings About".split()
IMAGES = ("LoadProj_sm EditSmall FavoriteStarEmpty FavoriteStar BodySlide EditSmall_d EditSmall_green "
          "PopOut PopIn Discord GitHub PayPal Settings save").split()


def resources():
    for subdir, ext, names in (("xrc", ".xrc", XRC), ("images", ".png", IMAGES)):
        for stem in names:
            yield Path("res", subdir, stem + ext)


def stage_file(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as stream:
        stream.write(data)


def stage_tool(library, root, *, skeleton=None):
    """Use private resources, settings and build records, even on a second invocation."""
    tool, data, output = (root / name for name in ("BodySlide", "Data", "Output"))
    for path in (tool, data, output):
        path.mkdir()
    from . import outfit_resources as studio
    name = "OutfitStudio.exe" if skeleton else "BodySlide.exe"
    files, binary_hash, data_hash = ((studio.resources, studio.EXECUTABLE, studio.RESOURCES)
                                     if skeleton else (resources, EXECUTABLE, RESOURCES))
    try:
        exe = library.find(name).read_bytes()
    except FileNotFoundError as error:
        raise FileNotFoundError(t("fields.toolMissing", tool=name, version=VERSION)) from error
    if sha256(exe).hexdigest() != binary_hash:
        raise ValueError(t("fields.toolVersion", version=VERSION, tool=name))
    digest = sha256()
    for rel in files():
        content = library.find(rel).read_bytes()
        digest.update(sha256(content).digest())
        stage_file(tool / rel, content)
    if digest.hexdigest() != data_hash:
        raise ValueError(t("fields.toolResources", version=VERSION, tool=name))
    stage_file(tool / name, exe)
    tree = ET.Element("Config")
    for key, value in {"GameDataPath": data, "OutputDataPath": output, "ProjectPath": tool,
                       "TargetGame": 4, "WarnMissingGamePath": "false", "BSATextureScan": "false",
                       "Language": 0}.items():
        ET.SubElement(tree, key).text = str(value) + ("\\" if isinstance(value, Path) else "")
    ET.SubElement(ET.SubElement(tree, "GameDataPaths"), "SkyrimSpecialEdition").text = str(data) + "\\"
    if skeleton:
        anim = ET.SubElement(tree, "Anim")
        ET.SubElement(anim, "DefaultSkeletonReference").text = "res/skeleton_" + skeleton + "_sse.nif"
        ET.SubElement(anim, "SkeletonRootName").text = "NPC Root [Root]"
    stage_file(tool / "Config.xml", xml(tree))
    return tool, output


def run(tool, output, preset):
    args = [str(tool / "BodySlide.exe"), "--quiet", "--build", "MorphBench",
            "--targetdir", str(output), "--trimorphs"]
    if preset:
        args.extend(("--preset", "Selected.xml?MorphBench"))
    execute(tool, args)


def execute(tool, args):
    try:
        run_hidden(args, cwd=tool)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(t("fields.buildTimeout", tool=Path(args[0]).name)) from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(t("fields.buildExit", code=error.returncode, tool=Path(args[0]).name)) from error


def stage_inputs(project, folder, item):
    # The staged file contains just one project, with a fixed CLI name. Do not
    # forward unrelated sets, add-on files, user build records or user options.
    for rel, (path, digest) in project.inputs.items():
        if rel.parts[0] != "ShapeData":
            continue
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(t("fields.changed", file=path.name))
        stage_file(folder / rel, data)
    root = ET.Element("SliderSetInfo", version="1")
    description = ET.SubElement(root, "SliderSet", name="MorphBench")
    for tag in ("DataFolder", "SourceFile", "OutputPath", "OutputFile"):
        ET.SubElement(description, tag).text = item.findtext(tag)
    for shape in item.findall("Shape"):
        for path in shape.get("DataFolder", "").split(";"):
            if path:
                relative(path)
        description.append(shape)
    for slider in item.findall("Slider"):
        for link in slider.findall("Data"):
            relative(link.text)
        description.append(slider)
    stage_file(folder / "SliderSets/MorphBench.osp", xml(root))
