"""Open a BodySlide project at its source topology and make a sibling project.

A project may span several MO2 mods. Every lookup uses the same ordered roots.
No installed mesh, preset or original OSD is included in the exported overlay.
"""
from __future__ import annotations

import copy
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from ..common.i18n import t
from ..common.model import BodyModel
from . import osd, _triangle_key
from .bodyslide_library import Library, relative, xml, zip_files, export_zip
from .bodyslide_values import flag, slider_values
from .fields import FieldEditor, dense, name, number


class BodySlideProject:
    def __init__(self, library, project, cfg, inputs):
        self.cfg = cfg
        self.inputs = inputs
        self.preset = None
        self.project = project
        self._library = library
        self.roots = library.roots
        self.folder = relative(project.findtext("DataFolder"))
        self.nif = relative(project.findtext("SourceFile"))
        if self.nif.suffix.lower() != ".nif":
            raise ValueError(t("fields.sourceNif"))
        for key in ("OutputPath", "OutputFile"):
            relative(project.findtext(key))
        self._weights = flag(project.find("OutputFile"), "GenWeights", True)
        rel = "ShapeData" / self.folder / self.nif
        nif = library.find(rel)
        self.model = BodyModel.from_nif(nif, cfg)
        inputs[rel] = nif, self.model.source_sha256
        shapes = {}
        self.targets = {}
        for shape in project.findall("Shape"):
            target, key = name(shape.get("target")), name(shape.text)
            if target in shapes or key in self.targets or key not in self.model.shapes:
                raise ValueError(t("fields.nifShape", item=key))
            shapes[target] = shape
            self.targets[key] = target
        if not shapes:
            raise ValueError(t("fields.noTargets"))
        self.sliders, self.reserved = {}, set()
        self.zaps = {}
        fields = {s: {} for s in self.targets}
        tables, seen = {}, set()
        for slider in project.findall("Slider"):
            key = name(slider.get("name"))
            if key.casefold() in seen:
                raise ValueError(t("fields.duplicateSlider", item=key))
            seen.add(key.casefold())
            self.sliders[key] = slider
            uv, zap = flag(slider, "uv"), flag(slider, "zap")
            invert = flag(slider, "invert")
            if uv or zap or invert:
                self.reserved.add(key)
            used = set()
            for link in slider.findall("Data"):
                target = link.get("target")
                if target not in shapes or target in used:
                    raise ValueError(t("fields.shapeLink", item=key))
                used.add(target)
                shape = shapes[target]
                part = shape.text
                folder = self.folder
                if not flag(link, "local") and shape.get("DataFolder"):
                    folder = relative(shape.get("DataFolder"))
                record = relative(link.text)
                if (len(record.parts) != 2 or record.parent.suffix.lower() != ".osd"
                        or record.name != link.get("name")):
                    raise ValueError(t("fields.osdLink", item=key))
                rel = "ShapeData" / folder / record.parent
                if rel not in tables:
                    path = library.find(rel)
                    data = path.read_bytes()
                    inputs[rel] = path, sha256(data).hexdigest()
                    tables[rel] = osd.records(data)
                field = osd.read_field(tables[rel], record.name, part, key,
                                       self.model.shapes[part].vertex_count)
                if uv:
                    continue
                if zap:
                    self.zaps[part, key] = field.indices[osd.build_offsets(field.offsets).any(axis=1)]
                else:
                    fields[part][key] = field
        self.defaults = slider_values(self.sliders, weights=self._weights)
        self.paths = dict(inputs.values())
        self.files = {rel.as_posix(): digest for rel, (_, digest) in inputs.items()}
        self.editor = FieldEditor(self.model, fields,
                                  {"project": project.get("name"), "nifSha256": self.model.source_sha256,
                                   "files": self.files, "targets": self.targets},
                                  basis="bodySlideSource", paths=self.paths)

    def with_preset(self, filename, title, *, sha256=None):
        """Keep the editor and its source identity. Switch only the build settings."""
        item, path, digest = self._library.selected(filename, title, preset=True)
        if sha256 is not None and sha256 != digest:
            raise ValueError(t("fields.changed", file=filename))
        result = copy.copy(self)
        result._preset_path = path
        result._preset_xml = item
        result.preset = {"file": filename, "name": title, "sha256": digest}
        result.defaults = slider_values(self.sliders, item, weights=self._weights)
        return result

    def visible_rows(self, shape, weight):
        """Map batch-build vertices to the original OSD rows at either weight."""
        if type(weight) is not int or weight not in (0, 100):
            raise ValueError(t("fields.weight"))
        keep = np.ones(self.model.shapes[shape].vertex_count, dtype=bool)
        for (part, key), rows in self.zaps.items():
            if part == shape and self.defaults[key][1] > 0:
                keep[rows] = False
        return np.flatnonzero(keep)

    def default_points(self, shape, weight, *, exclude=(), source=False):
        """Apply effective slider values in source order, before deleting any vertices."""
        if type(weight) is not int or weight not in (0, 100):
            raise ValueError(t("fields.weight"))
        result = self.model.shapes[shape].verts.copy()
        for key, values in self.defaults.items():
            k = values[weight == 100]
            if k and key not in exclude:
                delta = self.editor._lookup(shape, key, source=source)
                if delta is not None:
                    result[delta.indices] += osd.build_offsets(delta.offsets) * np.float32(k)
        return result

    def preview(self, shape, morph, *, weight=100, **options):
        """Apply the selected preset and preview surviving triangles at a weight endpoint."""
        from .comparison import FieldComparison
        return FieldComparison(self.editor, project=self).preview(shape, morph, weight=weight, **options)

    def compare_build(self, model, weight, *, tolerance=.001):
        """Require exact indexed faces and a neutral spatial witness before using a remap."""
        self.check_sources()
        return self._compare_mesh(model, weight, number(tolerance, low=0))

    def _compare_mesh(self, model, weight, tolerance):
        if model.duplicate_shape_names:
            raise ValueError(t("fields.duplicateBuild"))
        result = {}
        for part in self.targets:
            keep = self.visible_rows(part, weight)
            original = self.model.shapes[part]
            actual = model.shapes.get(part)
            if not len(keep) and actual is None:
                continue
            if actual is None or actual.vertex_count != len(keep):
                raise ValueError(t("fields.zap", part=part))
            index = np.full(original.vertex_count, -1, dtype=int)
            index[keep] = np.arange(len(keep))
            faces = index[original.tris]
            faces = faces[(faces >= 0).all(axis=1)]
            if not np.array_equal(_triangle_key(actual.tris, oriented=True), _triangle_key(faces, oriented=True)):
                raise ValueError(t("fields.topology", part=part))
            predicted = self.default_points(part, weight)[keep]
            error = float(np.abs(actual.verts - predicted).max(initial=0))
            if not np.isfinite(error) or error > tolerance:
                raise ValueError(t("fields.pose", part=part, error=error))
            result[part] = {"source": original.vertex_count, "built": len(keep), "maxError": error,
                            "indexSha256": sha256(keep.astype("<u4").tobytes()).hexdigest()}
        return result

    def compare_trip(self, bench, weight, *, tolerance=.0002):
        """Validate a build before comparing edited fields at surviving indices."""
        if (bench.morph_binding()["status"] != "bodytri" or bench.morph_set is None
                or bench.morph_set.kind != "TRIP"):
            raise ValueError(t("fields.bodytri"))
        report = self.compare_build(bench.model, weight)
        self._compare_fields(report, bench.morph_set, number(tolerance, low=0))
        return report

    def _compare_fields(self, report, trip, tolerance=None):
        """Check edits or the complete batch output against the surviving XYZ rows."""
        changed = set(self.editor.changed)
        if tolerance is None:
            expected = {(part, key) for part in self.targets if part in report
                        for key in self.editor.names(part)}
            actual = {(part, key) for part, values in trip.by_shape.items() for key in values}
            if actual - expected:
                raise ValueError(t("fields.unexpectedFields"))
            changed.update(expected)
        rows = {}
        for shape, key in sorted(changed):
            if shape not in rows:
                rows[shape] = self.visible_rows(shape, 100)
            keep = rows[shape]
            if not len(keep):
                raise ValueError(t("fields.noSurvivors", shape=shape))
            expected = osd.build_offsets(self.editor.delta(shape, key)[keep])
            field = trip.get(shape, key)
            if field is None and np.any(expected):
                raise ValueError(t("fields.missingField", shape=shape, item=key))
            actual = dense(field, len(keep)) if field is not None else np.zeros_like(expected)
            error = float(np.abs(expected - actual).max(initial=0))
            valid = (np.array_equal(actual, osd.trip_offsets(expected)) if tolerance is None
                     else error <= tolerance)
            if not valid:
                raise ValueError(t("fields.tripMismatch", shape=shape, item=key, error=error))
            report[shape].setdefault("fields", {})[key] = error

    def check_sources(self):
        # A previously absent override can win while all original files retain
        # their old hashes. The exported links must resolve to the same layers.
        self.editor.check_files()
        if self.preset:
            rel = Path("SliderPresets", self.preset["file"])
            if (self._library.find(rel) != self._preset_path
                    or sha256(self._preset_path.read_bytes()).hexdigest() != self.preset["sha256"]):
                raise ValueError(t("fields.changed", file=self.preset["file"]))
        if any(self._library.find(rel) != path for rel, (path, _) in self.inputs.items()):
            raise ValueError(t("fields.priority"))

    def _edited(self, title, stem):
        project = copy.deepcopy(self.project)
        project.set("name", title)
        sliders = {s.get("name"): s for s in project.findall("Slider")}
        canonical = {s.casefold(): s for s in sliders}
        changes = {}
        for shape, key in self.editor.changed:
            if (shape not in self.targets or key in self.reserved or canonical.get(key.casefold(), key) != key
                    or key.startswith("#") or any(c in key for c in "\\/:*?\"<>|")):
                raise ValueError(t("fields.cannotExport", shape=shape, item=key))
            target = self.targets[shape]
            if key not in sliders:
                sliders[key] = ET.SubElement(project, "Slider", name=key, invert="false", small="0", big="0")
                canonical[key.casefold()] = key
            slider = sliders[key]
            link = next((d for d in slider.findall("Data") if d.get("target") == target), None)
            if link is None:
                link = ET.SubElement(slider, "Data", name=target + key, target=target)
            field = link.get("name")
            if field in changes:
                raise ValueError(t("fields.osdKey"))
            changes[field] = self.editor.delta(shape, key)
            link.set("local", "true")
            link.text = stem + ".osd\\" + field
        return project, osd.encode(changes) if changes else None

    def files_for(self, title):
        """Build a source overlay. Never include the original NIF, OSD or an installed path."""
        if not self.editor.changed:
            raise ValueError(t("fields.editFirst"))
        if name(title).casefold() == self.project.get("name").casefold():
            raise ValueError(t("fields.rename"))
        self.check_sources()
        if any(row["project"].casefold() == title.casefold() for row in self._library.catalog()):
            raise FileExistsError(t("fields.titleTaken"))
        stem = "MB-" + sha256(title.encode()).hexdigest()[:12]
        project, data = self._edited(title, stem)
        sets = ET.Element("SliderSetInfo", version="1")
        sets.append(project)
        groups = ET.Element("SliderGroups")
        ET.SubElement(ET.SubElement(groups, "Group", name=title), "Member", name=title)
        result = {Path("SliderSets", stem + ".osp"): xml(sets),
                  Path("SliderGroups", stem + ".xml"): xml(groups),
                  Path("ShapeData") / self.folder / (stem + ".osd"): data}
        if any((root / key).exists() for key in result for root in self.roots):
            raise FileExistsError(t("fields.installed"))
        return result

    def archive(self, title):
        return zip_files(self.files_for(title), "CalienteTools/BodySlide/")

    def export(self, title, path):
        return export_zip(self.roots, path, self.archive(title))

    def build(self):
        """Build privately and verify both weight endpoints and the shared XYZ fields."""
        from .bodyslide_build import build_project
        return build_project(self)
