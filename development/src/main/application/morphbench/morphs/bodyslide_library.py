"""Resolve the winning project and preset files in one ordered BodySlide library."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path, PureWindowsPath
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from ..common.environment import dir_exists, file_exists
from ..common.i18n import t
from .fields import name


def relative(text):
    if (not isinstance(text, str) or not text.strip() or text.startswith(("/", "\\"))
            or any(c in text for c in ':*?"<>|\0')):
        raise ValueError(t("fields.relative"))
    parts = text.replace("\\", "/").split("/")
    if any(s in ("", ".", "..") or s.endswith((" ", ".")) or PureWindowsPath(s).is_reserved() for s in parts):
        raise ValueError(t("fields.component"))
    return Path(*parts)


def document(data, expected):
    if re.search(br"<!\s*(DOCTYPE|ENTITY)\b", data.replace(b"\0", b""), re.I):
        raise ValueError(t("fields.dtd"))
    try:
        doc = ET.fromstring(data, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    except (ET.ParseError, LookupError, UnicodeError) as error:
        raise ValueError(t("fields.xml")) from error
    if doc.tag != expected:
        raise ValueError(t("fields.sliderSetInfo" if expected == "SliderSetInfo" else "fields.presetFile"))
    return doc


def xml(tree):
    ET.indent(tree, space="    ")
    return ET.tostring(tree, encoding="utf-8", xml_declaration=True) + b"\n"


def zip_files(files, prefix=""):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for key, value in files.items():
            archive.writestr(ZipInfo(prefix + key.as_posix()), value, compress_type=ZIP_DEFLATED)
    return stream.getvalue()


def zip_target(roots, path):
    target = Path(path).resolve()
    if target.suffix.lower() != ".zip" or any(target.is_relative_to(root) for root in roots):
        raise ValueError(t("fields.outside"))
    return target


def export_zip(roots, path, data):
    target = zip_target(roots, path)
    with target.open("xb") as stream:
        stream.write(data)
    return target


class Library:
    """Look up exact relative filenames in highest-priority-first order."""

    def __init__(self, roots, environment=None):
        # Resolving a USVFS path before opening it may bypass the active profile.
        self._virtual = environment is not None and environment.inside_mo2()
        self.roots = tuple(Path(os.path.abspath(root)) if self._virtual else Path(root).resolve(strict=True)
                           for root in roots)
        if self._virtual and any(not environment.allows(root) for root in self.roots):
            raise ValueError(t("fields.dataDir"))
        if not self.roots or not all(dir_exists(root) for root in self.roots):
            raise ValueError(t("fields.atLeastOne"))

    def find(self, rel):
        rel = relative(str(rel))
        for root in self.roots:
            file = root / rel if self._virtual else (root / rel).resolve()
            if not file.is_relative_to(root):
                raise ValueError(t("fields.escape"))
            exists = file_exists(file) if self._virtual else file.is_file()
            if exists:
                return file
        raise FileNotFoundError(t("fields.missingFile", rel=rel))

    def _filenames(self, folder, suffix):
        seen = set()
        for root in self.roots:
            for path in sorted((root / folder).glob("*" + suffix)):
                key = path.name.casefold()
                if key not in seen:
                    seen.add(key)
                    yield path.name

    def _items(self, key, *, preset=False):
        folder, suffix, root, tag = (("SliderPresets", ".xml", "SliderPresets", "Preset") if preset
                                      else ("SliderSets", ".osp", "SliderSetInfo", "SliderSet"))
        filename = relative(key)
        if len(filename.parts) != 1 or filename.suffix.lower() != suffix:
            raise ValueError(t("fields.presetFile" if preset else "fields.osp"))
        path = self.find(folder / filename)
        data = path.read_bytes()
        return document(data, root).findall(tag), path, sha256(data).hexdigest()

    def catalog(self):
        return [{"osp": file, "project": item.get("name")}
                for file in self._filenames("SliderSets", ".osp")
                for item in self._items(file)[0] if item.get("name")]

    def presets(self):
        """A preset's set attribute describes its origin, not a compatibility filter."""
        result = []
        for file in self._filenames("SliderPresets", ".xml"):
            items, _, digest = self._items(file, preset=True)
            result.extend({"file": file, "name": item.get("name"), "set": item.get("set", ""), "sha256": digest}
                          for item in items if item.get("name"))
        return result

    def selected(self, key, title, *, preset=False):
        items, path, digest = self._items(key, preset=preset)
        title = name(title)
        matches = [p for p in items if p.get("name") == title]
        if len(matches) != 1:
            raise ValueError(t("fields.onePreset" if preset else "fields.oneProject"))
        return matches[0], path, digest

    def open(self, osp, project, cfg=None):
        from .bodyslide import BodySlideProject
        item, path, digest = self.selected(osp, project)
        return BodySlideProject(self, item, cfg, {Path("SliderSets", osp): (path, digest)})
