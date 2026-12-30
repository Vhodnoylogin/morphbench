"""Open a BodySlide project at its source topology and make a sibling project.

A project may span several MO2 mods. Every lookup uses the same ordered roots.
No installed mesh, preset or original OSD is included in the exported overlay.
"""
from __future__ import annotations

import copy
import os
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np

from ..common.i18n import t
from ..common.model import BodyModel
from ..common.mesh import triangle_key
from . import osd
from .fields import FieldEditor, dense, name, number


def relative(text):
    if (not isinstance(text, str) or not text.strip() or text.startswith(("/", "\\"))
            or any(c in text for c in ':*?"<>|\0')):
        raise ValueError(t("fields.relative"))
    parts = text.replace("\\", "/").split("/")
    if any(s in ("", ".", "..") or s.endswith((" ", ".")) or PureWindowsPath(s).is_reserved() for s in parts):
        raise ValueError(t("fields.component"))
    return Path(*parts)


def _flag(tag, key):
    value = tag.get(key, "false").lower()
    if value not in ("true", "false", "1", "0"):
        raise ValueError(t("fields.flag", item=key))
    return value in ("true", "1")


def _value(slider, side):
    try:
        return number(float(slider.get(side, slider.get("default", "0")))) / 100.
    except ValueError as error:
        raise ValueError(t("fields.default", slider=slider.get('name'))) from error


def _document(data):
    if re.search(br"<!\s*(DOCTYPE|ENTITY)\b", data.replace(b"\0", b""), re.I):
        raise ValueError(t("fields.dtd"))
    try:
        doc = ET.fromstring(data, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    except (ET.ParseError, LookupError, UnicodeError) as error:
        raise ValueError(t("fields.xml")) from error
    if doc.tag != "SliderSetInfo":
        raise ValueError(t("fields.sliderSetInfo"))
    return doc


def _xml(tree):
    ET.indent(tree, space="    ")
    return ET.tostring(tree, encoding="utf-8", xml_declaration=True) + b"\n"


class Library:
    """Resolve only regular files of the expected kind under the supplied roots."""

    def __init__(self, roots, environment=None):
        # Resolving a USVFS path before opening it may bypass the active profile.
        self._virtual = environment is not None and environment.inside_mo2()
        self.roots = tuple(Path(os.path.abspath(root)) if self._virtual else Path(root).resolve(strict=True)
                           for root in roots)
        if self._virtual and any(not environment.allows(root) for root in self.roots):
            raise ValueError(t("fields.dataDir"))
        if not self.roots or any(not p.is_dir() for p in self.roots):
            raise ValueError(t("fields.atLeastOne"))
        self.loaded = {}

    def _find(self, rel):
        for root in self.roots:
            file = root / rel if self._virtual else (root / rel).resolve()
            if not file.is_relative_to(root):
                raise ValueError(t("fields.escape"))
            if file.is_file():
                return file
        raise FileNotFoundError(t("fields.missingFile", rel=rel))

    def _read(self, rel):
        path = self._find(rel)
        blob = path.read_bytes()
        self.loaded[path] = sha256(blob).hexdigest()
        return blob

    def _sets(self, osp):
        rel = relative(osp)
        if len(rel.parts) != 1 or rel.suffix.lower() != ".osp":
            raise ValueError(t("fields.osp"))
        document = _document(self._read("SliderSets" / rel))
        return document.findall("SliderSet")

    def catalog(self):
        result, seen = [], set()
        for root in self.roots:
            for path in sorted((root / "SliderSets").glob("*.osp")):
                key = path.name.casefold()
                if key in seen:
                    continue
                seen.add(key)
                result.extend({"osp": path.name, "project": p.get("name")}
                              for p in self._sets(path.name) if p.get("name"))
        return result

    def open(self, osp, project, cfg=None):
        self.loaded.clear()
        sets = [s for s in self._sets(osp) if s.get("name") == name(project)]
        if len(sets) != 1:
            raise ValueError(t("fields.oneProject"))
        return BodySlideProject(self, sets[0], cfg)


class BodySlideProject:
    def __init__(self, library, project, cfg):
        self.project = project
        self._library = library
        self.roots = library.roots
        self.folder = relative(project.findtext("DataFolder"))
        self.nif = relative(project.findtext("SourceFile"))
        if self.nif.suffix.lower() != ".nif":
            raise ValueError(t("fields.sourceNif"))
        for key in ("OutputPath", "OutputFile"):
            relative(project.findtext(key))
        nif = library._find("ShapeData" / self.folder / self.nif)
        self.model = BodyModel.from_nif(nif, cfg)
        library.loaded[nif] = self.model.source_sha256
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
        self.zaps, self.defaults = {}, {}
        fields = {s: {} for s in self.targets}
        tables, seen = {}, set()
        for slider in project.findall("Slider"):
            key = name(slider.get("name"))
            if key.casefold() in seen:
                raise ValueError(t("fields.duplicateSlider", item=key))
            seen.add(key.casefold())
            self.sliders[key] = slider
            uv, zap = _flag(slider, "uv"), _flag(slider, "zap")
            invert = _flag(slider, "invert")
            defaults = tuple(_value(slider, side) for side in ("small", "big"))
            if invert:
                defaults = tuple(1 - x for x in defaults)
            self.defaults[key] = defaults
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
                if not _flag(link, "local") and shape.get("DataFolder"):
                    folder = relative(shape.get("DataFolder"))
                record = relative(link.text)
                if (len(record.parts) != 2 or record.parent.suffix.lower() != ".osd"
                        or record.name != link.get("name")):
                    raise ValueError(t("fields.osdLink", item=key))
                rel = "ShapeData" / folder / record.parent
                if rel not in tables:
                    tables[rel] = osd.records(library._read(rel))
                field = osd.read_field(tables[rel], record.name, part, key,
                                       self.model.shapes[part].vertex_count)
                if uv:
                    continue
                if zap:
                    self.zaps[part, key] = field.indices
                else:
                    fields[part][key] = field
        self.paths = dict(library.loaded)
        self.files = {path.relative_to(max((root for root in self.roots if path.is_relative_to(root)),
                                           key=lambda root: len(root.parts))).as_posix(): digest
                      for path, digest in self.paths.items()}
        self.editor = FieldEditor(self.model, fields,
                                  {"project": project.get("name"), "nifSha256": self.model.source_sha256,
                                   "files": self.files, "targets": self.targets},
                                  basis="bodySlideSource", paths=self.paths)

    def visible_rows(self, shape, weight):
        """Map a default build back to source indices. No guess at user preset zaps."""
        if type(weight) is not int or weight not in (0, 100):
            raise ValueError(t("fields.weight"))
        keep = np.ones(self.model.shapes[shape].vertex_count, dtype=bool)
        for (part, key), rows in self.zaps.items():
            if part == shape and self.defaults[key][weight == 100] > 0:
                keep[rows] = False
        return np.flatnonzero(keep)

    def default_points(self, shape, weight, *, exclude=(), source=False):
        """Apply the OSP defaults in source order, before deleting any vertices."""
        if type(weight) is not int or weight not in (0, 100):
            raise ValueError(t("fields.weight"))
        result = self.model.shapes[shape].verts.copy()
        for key, values in self.defaults.items():
            k = values[weight == 100]
            if k and key not in exclude:
                delta = self.editor._lookup(shape, key, source=source)
                if delta is not None:
                    delta.accumulate(result, k)
        return result

    def preview(self, shape, morph, *, weight=100, **options):
        """Apply OSP defaults and preview surviving triangles at a weight endpoint."""
        from .comparison import FieldComparison
        return FieldComparison(self.editor, project=self).preview(shape, morph, weight=weight, **options)

    def compare_build(self, model, weight, *, tolerance=.001):
        """Require exact indexed faces and a neutral spatial witness before using a remap."""
        self.check_sources()
        tolerance = number(tolerance, low=0)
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
            if not np.array_equal(triangle_key(actual.tris, oriented=True), triangle_key(faces, oriented=True)):
                raise ValueError(t("fields.topology", part=part))
            predicted = self.default_points(part, weight)[keep]
            error = float(np.abs(actual.verts - predicted).max(initial=0))
            if not np.isfinite(error) or error > tolerance:
                raise ValueError(t("fields.pose", part=part, error=error))
            result[part] = {"source": original.vertex_count, "built": len(keep), "maxError": error,
                            "indexSha256": sha256(keep.astype("<u4").tobytes()).hexdigest()}
        return result

    def compare_trip(self, bench, weight, *, tolerance=.0002):
        """Validate a default build before comparing edited fields at surviving indices."""
        if (bench.morph_binding()["status"] != "bodytri" or bench.morph_set is None
                or bench.morph_set.kind != "TRIP"):
            raise ValueError(t("fields.bodytri"))
        report = self.compare_build(bench.model, weight)
        tolerance = number(tolerance, low=0)
        for shape, key in self.editor.changed:
            keep = self.visible_rows(shape, weight)
            if not len(keep):
                raise ValueError(t("fields.noSurvivors", shape=shape))
            expected = self.editor.delta(shape, key)[keep]
            field = bench.morph_set.get(shape, key)
            if field is None and np.any(expected):
                raise ValueError(t("fields.missingField", shape=shape, item=key))
            actual = dense(field, len(keep)) if field is not None else np.zeros_like(expected)
            error = float(np.abs(expected - actual).max(initial=0))
            if error > tolerance:
                raise ValueError(t("fields.tripMismatch", shape=shape, item=key, error=error))
            report[shape].setdefault("fields", {})[key] = error
        return report

    def check_sources(self):
        # A previously absent override can win while all original files retain
        # their old hashes. The exported links must resolve to the same layers.
        self.editor.check_files()
        if any(self._library._find(Path(rel)) not in self.paths for rel in self.files):
            raise ValueError(t("fields.priority"))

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
        sets = ET.Element("SliderSetInfo", version="1")
        sets.append(project)
        groups = ET.Element("SliderGroups")
        ET.SubElement(ET.SubElement(groups, "Group", name=title), "Member", name=title)
        result = {Path("SliderSets", stem + ".osp"): _xml(sets),
                  Path("SliderGroups", stem + ".xml"): _xml(groups),
                  Path("ShapeData") / self.folder / (stem + ".osd"): osd.encode(changes)}
        if any((root / key).exists() for key in result for root in self.roots):
            raise FileExistsError(t("fields.installed"))
        return result

    def archive(self, title):
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            for key, value in self.files_for(title).items():
                info = ZipInfo("CalienteTools/BodySlide/" + key.as_posix())
                archive.writestr(info, value, compress_type=ZIP_DEFLATED)
        return stream.getvalue()

    def export(self, title, path):
        target = Path(path).resolve()
        if target.suffix.lower() != ".zip" or any(target.is_relative_to(root) for root in self.roots):
            raise ValueError(t("fields.outside"))
        data = self.archive(title)
        with target.open("xb") as stream:
            stream.write(data)
        return target
