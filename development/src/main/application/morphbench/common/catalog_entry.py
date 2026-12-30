"""One catalogue selection and its public representation."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True, eq=False)
class CatalogEntry:
    root: Path
    nif: Path
    tri: Path | None
    kind: str | None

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
