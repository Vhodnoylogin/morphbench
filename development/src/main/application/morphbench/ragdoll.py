"""Keep the original Python import path without loading Havok for other engines."""
import sys
from .physics.havok import ragdoll as _module

sys.modules[__name__] = _module
