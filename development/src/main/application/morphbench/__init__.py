"""Public Python API of MorphBench, including historical import paths."""
import sys as _sys

from .api import MorphBench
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
from .physics import chains, workspace as physics_workspace, evidence as physics_evidence, havok as colliders
from .physics.havok import ragdoll, ppb as _ppb
from .plugins import session as _plugin_session
from . import plugins as addons, slots as placements, workspace

# These types moved out of the two workspaces. Bind the original names only
# after both workspaces have loaded, since PPB extends PhysicsWorkspace.
physics_workspace.PpbDocument = _ppb.PpbDocument
physics_workspace.ppb_value = _ppb.ppb_value
physics_workspace.node_matrix = frames.node_matrix
workspace.AddonSessionMixin = _plugin_session.AddonSessionMixin

for _alias in (
    "bounds", "catalog", "environment", "file_visibility", "frames", "i18n",
    "journal", "model", "nifpatch", "view", "analysis", "chains",
    "physics_workspace", "physics_evidence", "colliders", "ragdoll", "addons", "placements",
):
    _sys.modules[f"{__name__}.{_alias}"] = globals()[_alias]
del _alias, _sys, _ppb, _plugin_session
