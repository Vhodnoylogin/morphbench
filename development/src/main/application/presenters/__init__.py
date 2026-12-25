"""Compatibility imports for earlier Python clients."""

import sys as _sys

from morphbench.common import text
from morphbench.gui import assets, launcher, launcher_window, raster, serve, web
from morphbench.slots import body_slots
from morphbench.physics import cbpc, fsmp as smp, document as physics_document
from morphbench.physics.havok import ppb

for _alias in (
    "text", "assets", "launcher", "launcher_window", "raster", "serve",
    "web", "body_slots", "cbpc", "smp", "physics_document", "ppb",
):
    _sys.modules[f"{__name__}.{_alias}"] = globals()[_alias]
del _alias, _sys
