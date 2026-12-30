"""Outfit Studio owns SliderSet authoring. MorphBench supplies only the measured edits."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import numpy as np

from ..common.i18n import t
from . import bodyslide_tool as tool, osd
from .bodyslide_library import document, relative, xml
from .bodyslide_values import flag
from .fields import dense


def _exchange(project):
    canonical = {key.casefold(): key for key in project.sliders}
    changes = {}
    for shape, key in project.editor.changed:
        if (shape not in project.targets or key in project.reserved
                or canonical.setdefault(key.casefold(), key) != key
                or key.startswith("#") or any(c in key for c in "\\/:*?\"<>|")):
            raise ValueError(t("fields.cannotExport", shape=shape, item=key))
        field = project.targets[shape] + key
        if field in changes:
            raise ValueError(t("fields.osdKey"))
        changes[field] = project.editor.delta(shape, key)
    return changes


def _script(folder, stem):
    # Do not pass user-supplied commands, file paths, titles or variables to automation.
    root = ET.Element("AutomationScript", name="Transfer")
    for command, fields in (
        ("AddProject", dict(SourceFile="SliderSets/MorphBench.osp", Set="MorphBench", AppendNewSliders="true")),
        ("ImportSliderData", dict(SliderDataFile=str(folder / "Transfer.osd"))),
        ("SaveProject", dict(DisplayName="Result", OutputFileName="Mesh", OutputDataPath="meshes",
                             SliderSetFile="Result.osp", ShapeDataFolder=stem,
                             ShapeDataFile=stem + ".nif", AutoCopyRef="true"))):
        step = ET.SubElement(root, "Step", type=command, active="true")
        for key, value in fields.items():
            ET.SubElement(step, key).text = value
    return xml(root)


def _run(project, stem, data):
    parent = project.cfg["editorTempDirectory"] if project.cfg else None
    skeleton = "male" if project.project.findtext("OutputFile").lower() == "malebody" else "female"
    with TemporaryDirectory(prefix="morphbench-studio-", dir=parent or None) as temp:
        folder, _ = tool.stage_tool(project._library, Path(temp).resolve(), skeleton=skeleton)
        tool.stage_inputs(project, folder, project.project)
        tool.stage_file(folder / "Transfer.osd", data)
        tool.stage_file(folder / "Automations/Transfer.xml", _script(folder, stem))
        tool.execute(folder, [str(folder / "OutfitStudio.exe"), "--automation", "Transfer"])
        project.check_sources()
        osp = folder / "SliderSets/Result.osp"
        diff = folder / "ShapeData" / stem / (stem + ".osd")
        if not osp.is_file() or not diff.is_file():
            raise ValueError(t("fields.studioOutput"))
        return document(osp.read_bytes(), "SliderSetInfo"), osd.records(diff.read_bytes())


def _links(item):
    folders = {s.get("target"): s.get("DataFolder") or item.findtext("DataFolder")
               for s in item.findall("Shape")}
    result = {}
    for slider in item.findall("Slider"):
        for link in slider.findall("Data"):
            target = link.get("target")
            folder = item.findtext("DataFolder") if flag(link, "local") else folders.get(target)
            pair = target, slider.get("name")
            path = relative(link.text)
            if pair in result or path.name != link.get("name"):
                raise ValueError(t("fields.studioOutput"))
            result[pair] = relative(folder) / path
    return result


def author(project, title, stem):
    """Require the saved links, flags and compiled displacements to match the request."""
    changes = _exchange(project)
    transfer = osd.encode(changes)
    root, saved = _run(project, stem, transfer)
    invalid = ValueError(t("fields.studioOutput"))
    sets = root.findall("SliderSet")
    if len(sets) != 1 or set(saved) != {key.encode("utf-8") for key in changes}:
        raise invalid
    item = sets[0]
    sliders = item.findall("Slider")
    fields = {s.get("name"): s for s in sliders}
    added = {key for _, key in project.editor.changed} - project.sliders.keys()
    if (len(sliders) != len(fields) or fields.keys() != project.sliders.keys() | added
            or len(item.findall("Shape")) != len(project.targets)
            or {s.text: s.get("target") for s in item.findall("Shape")} != project.targets):
        raise invalid
    expected = _links(project.project)
    for key, original in project.sliders.items():
        if fields[key].attrib != original.attrib:
            raise invalid
    for key in added:
        if fields[key].attrib != {"name": key, "invert": "false", "small": "0", "big": "0"}:
            raise invalid
    for shape, key in project.editor.changed:
        target = project.targets[shape]
        name = target + key
        expected[target, key] = Path(stem, stem + ".osd", name)
        delta = changes[name]
        result = osd.read_field(saved, name, shape, key, len(delta))
        if not np.array_equal(osd.build_offsets(dense(result, len(delta))), osd.build_offsets(delta)):
            raise invalid
    if _links(item) != expected:
        raise invalid
    # Keep the original NIF and external references. Remove the temporary project
    # ID and reference. Only the private OSD link needs a different data folder.
    item.attrib = {"name": title}
    for ref in item.findall("ReferenceInfo"):
        item.remove(ref)
    for tag in ("DataFolder", "SourceFile", "OutputPath", "OutputFile"):
        current = item.find(tag)
        if current is None:
            raise invalid
        item[list(item).index(current)] = project.project.find(tag)
    # Local links must now resolve next to the source mesh. A relative link
    # from Studio must not accidentally point at an unrelated existing file.
    for shape, key in project.editor.changed:
        target = project.targets[shape]
        expected[target, key] = project.folder / (stem + ".osd") / (target + key)
    if _links(item) != expected:
        raise invalid
    # Studio normalizes tiny components on save. The verified exchange file keeps
    # authored float32 values, the XYZ build is identical, and no mesh is copied.
    return item, transfer
