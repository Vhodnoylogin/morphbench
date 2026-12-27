"""Keep the original Python import path without loading Havok for other engines."""
import sys
from .physics import havok as _module

sys.modules[__name__] = _module
