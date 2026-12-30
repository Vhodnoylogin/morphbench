"""Private BodySlide 6.2 builds for local use. Only publish files after readback."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from ..common.catalog import resolve_morph_source
from ..common.i18n import t
from ..common.model import BodyModel
from . import MorphSet, bodyslide_tool as tool
from .bodyslide_library import relative, xml, zip_files, export_zip
from .bodyslide_values import flag


@dataclass(frozen=True)
class BodySlideBuild:
    report: dict
    archive: bytes
    _roots: tuple

    def export(self, path):
        return export_zip(self._roots, path, self.archive)


def _outputs(project):
    root = project.project
    output = root.find("OutputFile")
    folder = relative(root.findtext("OutputPath"))
    stem = relative(output.text)
    if (not project._weights or flag(output, "PreventMorphFile") or flag(output, "KeepZappedShapes")
            or any(flag(item, "clamp") or flag(item, "inherited") or item.get("addon")
                   for item in project.sliders.values())
            or len(stem.parts) != 1 or folder.parts[0].lower() != "meshes"):
        raise ValueError(t("fields.buildType"))
    return tuple(folder / (stem.name + ext) for ext in ("_0.nif", "_1.nif", ".tri"))


def _stage_project(project, folder):
    # The staged file contains just one project, with a fixed CLI name. Do not
    # forward unrelated sets, add-on files, user build records or user options.
    for rel, (path, digest) in project.inputs.items():
        if rel.parts[0] != "ShapeData":
            continue
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(t("fields.changed", file=path.name))
        tool.stage_file(folder / rel, data)
    item, changes = project._edited("MorphBench", "MorphBench")
    if changes is not None:
        tool.stage_file(folder / "ShapeData" / project.folder / "MorphBench.osd", changes)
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
    tool.stage_file(folder / "SliderSets/MorphBench.osp", xml(root))
    if project.preset:
        preset = ET.Element("SliderPresets")
        selected = ET.SubElement(preset, "Preset", name="MorphBench", set="MorphBench")
        selected.extend(project._preset_xml.findall("SetSlider"))
        tool.stage_file(folder / "Selected.xml", xml(preset))


def _readback(project, root, expected):
    present = {p.relative_to(root) for p in root.rglob("*") if p.is_file()}
    if present != set(expected):
        raise ValueError(t("fields.buildOutputs"))
    files = {rel: (root / rel).read_bytes() for rel in expected}
    hashes = {rel.as_posix(): sha256(data).hexdigest() for rel, data in files.items()}
    tri = root / expected[-1]
    trip = MorphSet.from_file(tri, project.cfg)
    if trip.kind != "TRIP" or trip.source_sha256 != hashes[expected[-1].as_posix()]:
        raise ValueError(t("fields.bodytri"))
    weights = {}
    for weight, rel in zip((0, 100), expected[:2]):
        nif = root / rel
        model = BodyModel.from_nif(nif, project.cfg)
        # Resolve only against this private tree, including when the library is
        # a virtual MO2 Data path and the temporary directory is outside Data.
        path, status = resolve_morph_source(nif, model.body_tri_bindings, lambda p: p == tri)
        if status != "bodytri" or path != tri or model.source_sha256 != hashes[rel.as_posix()]:
            raise ValueError(t("fields.bodytri"))
        weights[str(weight)] = project._compare_mesh(model, weight, tolerance=.001)
    project.check_sources()
    # Batch builds use one zap map and one shared TRI for both weights.
    high = weights["100"]
    project._compare_fields(high, trip)
    fields = {name: stats.pop("fields") for name, stats in high.items() if "fields" in stats}
    report = {"version": tool.VERSION, "exeSha256": tool.EXECUTABLE,
              "project": project.project.get("name"), "preset": project.preset,
              "sources": project.files, "files": hashes, "weights": weights, "fields": fields}
    return BodySlideBuild(report, zip_files(files), project.roots)


def build_project(project, *, read_guard=None):
    expected = _outputs(project)
    project.check_sources()
    parent = project.cfg["editorTempDirectory"] if project.cfg else None
    with TemporaryDirectory(prefix="morphbench-build-", dir=parent or None) as temp:
        folder, output = tool.stage_tool(project._library, Path(temp).resolve())
        _stage_project(project, folder)
        tool.run(folder, output, project.preset)
        with read_guard if read_guard is not None else nullcontext():
            return _readback(project, output, expected)
