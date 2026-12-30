"""Read a native NIF and its block graph once per requested input."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from pathlib import Path
import sys

from ..config import Config
from .environment import file_exists, file_sha256, verify_source
from .file_visibility import read_nif_scene_graph
from .i18n import t


def load_nifly(cfg: Config):
    """Import the configured wrapper before loading its sibling DLL once per process."""
    root = cfg.pynifly_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from pyn import pynifly
    if not hasattr(pynifly, "nifly") and getattr(pynifly.NifFile, "nifly", None) is None:
        pynifly.NifFile.Load(str(root / "NiflyDLL.dll"))
    return pynifly


def open_nif(pynifly, path):
    """Report the NIF header even when the native loader returns an empty error."""
    try:
        return pynifly.NifFile(str(path))
    except Exception as e:                  # noqa: BLE001 - PyNifly raises the base class
        # The library's own words first, and the header line beside them: nifly refuses a
        # file of the wrong generation with an empty message, and empty brackets help nobody.
        # PyNifly's refusal of a foreign generation is the two characters `''` - a quoted
        # empty string, not an empty one - so the quotes come off before it is judged empty.
        said = [part for part in (str(e).strip().strip("'\"").strip(), header_line(path))
                if part]
        raise ValueError(t("model.notAMesh", path=path,
                           error="; ".join(said) or type(e).__name__)) from e


@contextmanager
def reading_nif(path):
    """Preserve known refusals and label native read failures with the input file."""
    try:
        yield
    except (ValueError, KeyError, FileNotFoundError):
        raise                               # already one of ours, already a line
    except Exception as e:                  # noqa: BLE001 - PyNifly raises the base class
        raise ValueError(t("model.unreadable", path=path, error=e)) from e


def header_line(path) -> str:
    """Read the bounded text header independently of PyNifly."""
    try:
        with open(path, "rb") as fh:
            head = fh.readline(120)
    except OSError:
        return ""
    text = head.decode("ascii", "replace").strip()
    return text if text.startswith(("Gamebryo", "NetImmerse")) else ""


class NifSource:
    """A single open operation may need the same file for both shape and rig."""

    def __init__(self, path):
        self.path = Path(path)
        self.nif = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        # PyNifly 30.4 frees both the native handle and the cyclic node/shape
        # caches. Earlier wrappers (Launcher v3) only provide a destructor.
        close = getattr(self.nif, "close", None)
        self.nif = None
        if close is not None:
            close()

    def open(self, cfg):
        if self.nif is None:
            self.library = load_nifly(cfg)
            self.nif = open_nif(self.library, self.path)
        return self.nif

    @classmethod
    @contextmanager
    def read(cls, path, cfg, missing="model.noMeshFile", *, fingerprint=True):
        """Borrow an outer source, or own the handle for this one read."""
        with (nullcontext(path) if isinstance(path, cls) else cls(path)) as src:
            if src.nif is None:
                if not file_exists(src.path):
                    raise FileNotFoundError(t(missing, path=src.path))
                src.digest = file_sha256(src.path) if fingerprint else None
                src.open(cfg)
                with reading_nif(src.path):
                    src.graph = read_nif_scene_graph(src.nif, src.library, getattr(src.nif, "shapes", ()) or (),
                                                     cfg["visibilityGraphLimit"])
            with reading_nif(src.path):
                yield src
                if src.digest is not None:
                    verify_source(src.path, src.digest)
