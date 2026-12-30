"""BodySlide 6.2 batch slider resolution, in the order used by CommandLineBuild."""
from __future__ import annotations

from ..common.i18n import t
from ..common.numbers import float32
from .fields import name, number


SIDES = ("small", "big")


def flag(tag, key, default=False):
    value = tag.get(key, str(default)).lower()
    if value not in ("true", "false", "1", "0"):
        raise ValueError(t("fields.flag", item=key))
    return value in ("true", "1")


def _percent(tag, attr, default="0"):
    try:
        value = float32(float(tag.get(attr, default)))
        return number(float32(value / 100.))
    except (ValueError, OverflowError) as error:
        raise ValueError(t("fields.default", slider=tag.get("name", tag.get("slider")))) from error


def overrides(preset):
    values = {}
    for tag in preset.findall("SetSlider"):
        key, size = name(tag.get("name")), tag.get("size")
        if size not in (*SIDES, "both") or "value" not in tag.attrib:
            raise ValueError(t("fields.presetValue", item=key))
        value = _percent(tag, "value")
        for side in SIDES if size == "both" else (size,):
            if (key, side) in values:
                raise ValueError(t("fields.presetValue", item=key))
            values[key, side] = value
    return values


def slider_values(sliders, preset=None, *, weights=True):
    """Return effective coefficients. The batch builder shares the big zap map."""
    values = {}
    toggles = {}
    inverted = set()
    chosen = {} if preset is None else overrides(preset)
    for key, item in sliders.items():
        values[key] = [_percent(item, side if weights else "default") for side in SIDES]
        if flag(item, "invert"):
            inverted.add(key)
        if flag(item, "toggle") and not flag(item, "zap"):
            toggles[key] = item
    # Changing a zap flips *defaults* for linked sliders before explicit values win.
    for key, item in sliders.items():
        high = values[key][1]
        if flag(item, "zap") and chosen.get((key, "big"), high) != high:
            for target in filter(None, item.get("zaptoggles", "").split(";")):
                if target not in values:
                    raise ValueError(t("fields.zapTarget", item=target))
                values[target] = [float32(1 - x) for x in values[target]]
    for (key, side), value in chosen.items():
        # The editor may create a slider after selecting its preset. Unrelated
        # channels have no matching field and contribute nothing to the model.
        values.setdefault(key, [0., 0.])[side == "big"] = value
    # A toggle holds ordinary sliders, never other toggles. Later entries win.
    for key, item in toggles.items():
        for i, value in enumerate(values[key]):
            values[key][i] = _percent(item, "togglevalue", "100") if value > 0 else 0.
            if value > 0:
                for link in item.findall("Sets"):
                    target = link.get("slider")
                    if target in sliders and target not in toggles and not flag(sliders[target], "clamp"):
                        values[target][i] = _percent(link, "value", "100")
    return {key: tuple(float32(1 - x) if key in inverted else x for x in pair)
            for key, pair in values.items()}
