"""Browsing meshes: what bodies a folder holds, and which morph file goes with each.

Under a loose-game meshes tree, a BODYTRI declaration takes precedence over a same-name
or weight-suffix sibling. A byte scan identifies candidates for a native metadata read.
The catalogue does not decode vertex data or apply morphs.
"""
from __future__ import annotations

import numbers
import os
from bisect import bisect_left
from pathlib import Path, PureWindowsPath

from ..config import Config
from .environment import Environment, dir_exists, file_exists
from .i18n import t
from .model import BODY_TRI_KEY, read_body_tri_bindings


def _tri_stems(nif_stem: str) -> tuple[str, ...]:
    if nif_stem.endswith(("_0", "_1")):
        return nif_stem, nif_stem[:-2]
    return (nif_stem,)


def find_tri(nif: Path) -> Path | None:
    """The same sibling match for direct open and the catalogue, including VFS casing."""
    try:
        names = sorted(os.listdir(nif.parent), reverse=True)
    except OSError:
        names = []
    tris = {name.lower(): name for name in names if name.lower().endswith(".tri")}
    for stem in _tri_stems(nif.stem):
        expected = stem + ".tri"
        candidate = nif.with_name(tris.get(expected.lower(), expected))
        if file_exists(candidate):
            return candidate
    return None


def _body_tri_path(value: str) -> PureWindowsPath | None:
    """A BODYTRI is a Windows path relative to the game's meshes directory."""
    path = PureWindowsPath(value)
    if (path.anchor or path.suffix.lower() != ".tri"
            or any(part == ".." or part.endswith((" ", "."))
                   or any(char in '<>:"|?*' or ord(char) < 32 for char in part)
                   for part in path.parts)):
        return None
    return path


def _mesh_root(folder: Path) -> Path | None:
    folder = folder.absolute()
    return next((path for path in (folder, *folder.parents) if path.name.lower() == "meshes"), None)


def _may_have_body_tri(nif: Path) -> bool:
    """Screen for the literal key before asking the native reader about its attachments."""
    overlap = b""
    try:
        with open(nif, "rb") as stream:
            while block := stream.read(128 * 1024):
                if BODY_TRI_KEY in block or BODY_TRI_KEY in overlap + block[:len(BODY_TRI_KEY) - 1]:
                    return True
                overlap = block[-(len(BODY_TRI_KEY) - 1):]
    except OSError:
        return False
    return False


def resolve_morph_source(nif: Path, bindings: tuple[str, ...] | None, allows):
    """Prefer a declared loose-game path over a diagnostic name match."""
    if bindings is None:
        return find_tri(nif), "unreadable"
    if not bindings:
        path = find_tri(nif)
        return path, "sibling" if path is not None else "none"
    relative_paths = {_body_tri_path(value) for value in bindings}
    if None in relative_paths:
        return None, "invalid"
    if len(relative_paths) != 1:
        return None, "ambiguous"
    mesh_root = _mesh_root(nif.parent)
    if mesh_root is None:
        return find_tri(nif), "detached"
    path = mesh_root.joinpath(*relative_paths.pop().parts)
    if not allows(path) or not file_exists(path):
        return None, "missing"
    if Catalog._peek_kind(path) != "TRIP":
        return None, "invalid"
    return path, "bodytri"


class CatalogEntry:
    """One mesh: its path, the morph file matched to it, and that file's format."""

    __slots__ = ("root", "nif", "tri", "kind")

    def __init__(self, root: Path, nif: Path, tri: Path | None, kind: str | None):
        self.root = root
        self.nif = nif
        self.tri = tri
        self.kind = kind

    @property
    def name(self) -> str:
        """The name of an entry - its path from the root, with forward slashes: the same
        string picks the entry back out."""
        return self.nif.relative_to(self.root).as_posix()

    @property
    def has_morphs(self) -> bool:
        return self.tri is not None

    def as_dict(self) -> dict:
        return {"name": self.name, "nif": str(self.nif),
                "tri": None if self.tri is None else str(self.tri), "kind": self.kind,
                "folder": self.nif.parent.relative_to(self.root).as_posix(),
                "file": self.nif.name}

    def __repr__(self) -> str:
        return "CatalogEntry(%r, morphs=%s)" % (self.name, self.kind or "none")


class Catalog:
    """The meshes under a root, with their morphs matched. The walk happens once, at the
    first question; `rescan()` repeats it."""

    def __init__(self, root, subdirs=None, with_morphs: bool = True, *,
                 environment: Environment | None = None):
        self.root = Path(root)
        if not dir_exists(self.root):
            raise FileNotFoundError(t("catalog.noFolder", path=self.root))
        self.subdirs = [str(s) for s in (subdirs or [])]
        self.with_morphs = bool(with_morphs)
        self._environment = environment
        self._entries: list[CatalogEntry] | None = None

    # ---- the walk ---------------------------------------------------------------------
    def _walk_roots(self, environment: Environment | None) -> list[Path]:
        """Where to look: the named subfolders of the root if they are there, the whole
        root otherwise."""
        if environment is not None and not environment.allows(self.root):
            return []
        folders = (self.root / subdir for subdir in self.subdirs)
        found = [folder for folder in folders
                 if (environment is None or environment.allows(folder)) and dir_exists(folder)]
        return found or [self.root]

    @staticmethod
    def _peek_kind(tri: Path) -> str | None:
        try:
            with open(tri, "rb") as f:
                head = f.read(8)
        except OSError:
            return None
        if head[:4] in (b"PIRT", b"\0IRT"):
            return "TRIP"
        if head[:5] == b"FRTRI":
            return "FRTRI"
        return None

    def rescan(self) -> list[CatalogEntry]:
        entries: list[CatalogEntry] = []
        seen: set[str] = set()
        environment = self._environment
        if environment is None and Environment.inside_mo2():
            environment = Environment(Config())
        for base in self._walk_roots(environment):
            for dirpath, dirs, files in os.walk(base):
                # Linked folders (junctions) are walked - that is how mod folders are put
                # together - but every real folder only once: a loop back into the root is
                # endless otherwise.
                real = os.path.normcase(os.path.realpath(dirpath))
                if real in seen:
                    dirs[:] = []
                    continue
                seen.add(real)
                tris = {}
                nifs = []
                for f in sorted(files, reverse=True):
                    low = f.lower()
                    if low.endswith(".tri"):
                        tris[low[:-4]] = f
                    elif low.endswith(".nif"):
                        nifs.append(f)
                if not nifs:
                    continue
                folder = Path(dirpath)
                under_meshes = _mesh_root(folder) is not None
                for f in sorted(nifs, key=str.lower):
                    nif = folder / f
                    bindings = None
                    if under_meshes and _may_have_body_tri(nif):
                        if environment is None:
                            environment = Environment(Config())
                        bindings = read_body_tri_bindings(nif, environment.cfg)
                    if bindings:
                        tri, _ = resolve_morph_source(nif, bindings, environment.allows)
                        kind = "TRIP" if tri is not None else None
                    else:
                        stems = _tri_stems(f[:-4].lower())
                        tri_name = next((tris[stem] for stem in stems if stem in tris), None)
                        tri = folder / tri_name if tri_name else None
                        kind = self._peek_kind(tri) if tri is not None else None
                    if self.with_morphs and tri is None:
                        continue
                    entries.append(CatalogEntry(self.root, nif, tri, kind))
        entries.sort(key=lambda e: e.name.lower())
        self._entries = entries
        return entries

    @property
    def entries(self) -> list[CatalogEntry]:
        if self._entries is None:
            self.rescan()
        return self._entries

    # ---- questions --------------------------------------------------------------------
    def find(self, needle: str) -> list[CatalogEntry]:
        low = needle.lower()
        return [e for e in self.entries if low in e.name.lower()]

    def get(self, key, *, exact: bool = False) -> CatalogEntry:
        """Look up a row number or a path. Exact paths must match the displayed name."""
        entries = self.entries
        if isinstance(key, numbers.Integral) and not isinstance(key, bool):
            key = int(key)
            if 0 <= key < len(entries):
                return entries[key]
            raise KeyError(t("catalog.noEntryNumber", index=key, count=len(entries)))
        want = str(key).lower()
        if not exact:
            want = want.replace("\\", "/").lstrip("/")
        # Use the scan's existing sort order. Case-sensitive filesystems can have
        # several entries with the same folded key, so check ties for an exact match.
        i = bisect_left(entries, want, key=lambda entry: entry.name.lower())
        while i < len(entries) and entries[i].name.lower() == want:
            if not exact or entries[i].name == key:
                return entries[i]
            i += 1
        if exact:
            raise KeyError(t("catalog.noEntryName", name=key, near=""))
        hits = self.find(want)
        if len(hits) == 1:
            return hits[0]
        raise KeyError(t("catalog.noEntryName", name=key,
                          near="" if not hits else t("catalog.similarCount", count=len(hits))))

    def as_dicts(self) -> list[dict]:
        return [dict(e.as_dict(), index=i) for i, e in enumerate(self.entries)]

    def __len__(self) -> int:
        return len(self.entries)

    def __repr__(self) -> str:
        return "Catalog(%r, meshes=%d)" % (str(self.root), len(self))
