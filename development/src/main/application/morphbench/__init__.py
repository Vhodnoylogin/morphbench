"""Public Python API of MorphBench, including historical import paths."""
import sys as _sys

from .common.catalog import Catalog, CatalogEntry
from .config import Config
from .common.environment import Environment
from .common.model import BodyModel, Shape, Bone
from .morphs import MorphSet, Morph
from .gui.view import ViewState

__all__ = ["MorphBench", "Config", "BodyModel", "Shape", "Bone",
           "MorphSet", "Morph", "ViewState", "Catalog", "CatalogEntry", "Environment"]

from .common import bounds, catalog, environment, file_visibility, frames, i18n, journal, model, nifpatch
from .gui import view
from .morphs import analysis
from . import physics
from .physics import workspace as physics_workspace, evidence as physics_evidence
from .physics.common import chains
from . import plugins as addons, slots as placements

physics.chains = chains
_sys.modules[f"{__name__}.physics.chains"] = chains

for _alias in (
    "bounds", "catalog", "environment", "file_visibility", "frames", "i18n",
    "journal", "model", "nifpatch", "view", "analysis", "chains",
    "physics_workspace", "physics_evidence", "addons", "placements",
):
    _sys.modules[f"{__name__}.{_alias}"] = globals()[_alias]
del _alias, _sys


def __getattr__(name):
    # Loading a standalone physics reader must not construct the full facade.
    if name == "MorphBench":
        from .api import MorphBench
        globals()[name] = MorphBench
        return MorphBench
    if name in ("colliders", "ragdoll", "workspace"):
        from importlib import import_module
        return import_module(f".{name}", __name__)
    raise AttributeError(name)
