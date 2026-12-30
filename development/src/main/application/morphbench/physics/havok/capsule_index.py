"""Bounds checks for capsule selection and editing."""
import numpy as np

from ...common.i18n import t


class CapsuleIndexError(IndexError):
    """A caller supplied an invalid capsule index."""


def check_index(index, bone, count):
    if (isinstance(index, (bool, np.bool_))
            or not isinstance(index, (int, np.integer))
            or not 0 <= index < count):
        raise CapsuleIndexError(t("core.capsuleIndex", bone=bone,
                                  count=count, index=index))
