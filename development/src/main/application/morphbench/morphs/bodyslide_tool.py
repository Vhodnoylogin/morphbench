"""Stage the reference CLI without trusting a library's config, plugins or DLLs."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

from ..common.i18n import t
from ..common.windows_process import run_hidden
from .bodyslide_library import xml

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


def stage_tool(library, root):
    """Use private resources, settings and build records, even on a second invocation."""
    tool, data, output = (root / name for name in ("BodySlide", "Data", "Output"))
    for path in (tool, data, output):
        path.mkdir()
    exe = library.find("BodySlide.exe").read_bytes()
    if sha256(exe).hexdigest() != EXECUTABLE:
        raise ValueError(t("fields.toolVersion", version=VERSION))
    digest = sha256()
    for rel in resources():
        content = library.find(rel).read_bytes()
        digest.update(sha256(content).digest())
        stage_file(tool / rel, content)
    if digest.hexdigest() != RESOURCES:
        raise ValueError(t("fields.toolResources", version=VERSION))
    stage_file(tool / "BodySlide.exe", exe)
    tree = ET.Element("Config")
    for key, value in {"GameDataPath": data, "OutputDataPath": output, "ProjectPath": tool,
                       "TargetGame": 4, "WarnMissingGamePath": "false", "BSATextureScan": "false",
                       "Language": 0}.items():
        ET.SubElement(tree, key).text = str(value) + ("\\" if isinstance(value, Path) else "")
    ET.SubElement(ET.SubElement(tree, "GameDataPaths"), "SkyrimSpecialEdition").text = str(data) + "\\"
    stage_file(tool / "Config.xml", xml(tree))
    return tool, output


def run(tool, output, preset):
    args = [str(tool / "BodySlide.exe"), "--quiet", "--build", "MorphBench",
            "--targetdir", str(output), "--trimorphs"]
    if preset:
        args.extend(("--preset", "Selected.xml?MorphBench"))
    try:
        run_hidden(args, cwd=tool)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(t("fields.buildTimeout")) from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(t("fields.buildExit", code=error.returncode)) from error
