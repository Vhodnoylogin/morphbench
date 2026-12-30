"""Validate and stage complete coefficient changes before committing them."""
import math

import numpy as np

from ..common.i18n import t


def select_preset_state(nif, tri, valid, prior, candidate):
    """Publish the candidate only when every gate passes, else roll back to prior."""
    return candidate if nif == tri == valid == 1 else prior


class SliderState:
    """Detached staging of the complete coefficient vector."""

    @staticmethod
    def stage(session, values, replace):
        staged = {} if replace else session.sliders()
        if not values:
            return staged
        session._require_morphs()
        from . import _unordered_names
        names = _unordered_names(session.morph_set, values)
        for name, value in values.items():
            if name not in names:
                raise KeyError(t("core.noSlider", name=name))
            try:
                amount = float(value)
            except (TypeError, ValueError, OverflowError):
                raise ValueError(t("core.invalidSliderValue", name=name)) from None
            if not math.isfinite(amount):
                raise ValueError(t("core.invalidSliderValue", name=name))
            with np.errstate(over="ignore"):
                if not np.isfinite(np.float32(amount)):
                    raise ValueError(t("core.sliderFloat", name=name))
            if amount == 0:
                staged.pop(name, None)
            else:
                staged[name] = amount
        if staged and list(staged.items()) != list(session._sliders.items()):
            try:
                with np.errstate(over="raise", invalid="raise"):
                    if any(not np.isfinite(session._deformed(shape, staged)).all()
                           for shape in session.model.shape_names()):
                        raise ValueError(t("core.sliderGeometry"))
            except FloatingPointError:
                raise ValueError(t("core.sliderGeometry")) from None
        return staged

    @staticmethod
    def restore(session, values, nif, tri):
        candidate = SliderState.stage(session, values, True)
        return select_preset_state(nif, tri, 1, session._sliders, candidate)
