"""Read existing PPB_tuning.txt source spans and export validated local capsules.

The reviewed provider is Telord72612/Precision-Physic-Bodies at commit
7cd6f23075cc5ade981e73fce4fee007d1a3bc1e: Tuning.cpp Index/ReloadGrabTune/
CapFixChildSlot and CapFix.cpp WriteCapsule/MirrorVals/SculptAllowsSlot/ApplyListSlot.
Only registered ``cap<Slot>[C#]{Enable,AX,AY,AZ,BX,BY,BZ,R}`` decimal spans are
editable. Everything else stays opaque. IDs belong to source order and duplicates
keep every occurrence while exposing the last supported assignment explicitly.

These are configured source values in body-local game units, not predicted live
capsules. Missing knobs retain provider defaults/prior hot-reload state; external
sculpt/npcCap rules, live child structure, actor gates, auto-fit and scale/shape
stages remain unresolved. No defaults, left-side capsules or runtime state are
manufactured by importing a tuning file.

Export targets one global bank per exact right/center node. Unlike importing
opaque lines, generating a snippet requires known topology and unambiguous keys.
"""
from __future__ import annotations

import math
import re
import struct

from ...common.i18n import t
from ...common.numbers import DECIMAL, FLOAT_MAX, finite_number as _finite, float32
from ..common import new_document
from ..workspace import PhysicsWorkspace

UPSTREAM_COMMIT = "7cd6f23075cc5ade981e73fce4fee007d1a3bc1e"
UPSTREAM_URL = "https://github.com/Telord72612/Precision-Physic-Bodies"

# Format schema limits, not user-adjustable geometry. Tuning.cpp registers exactly
# these suffixes. C0 and a zero-padded C01 are unknown upstream keys.
SLOT_CHILDREN = {"Hand": 7, "Fore": 3, "Upper": 5, "Head": 34,
                 "Spine0": 12, "Spine1": 13, "Spine2": 27, "Neck": 4,
                 "Thigh": 9, "Calf": 6, "Foot": 5, "Com": 43}
_PARAMETERS = ("Enable", "AX", "AY", "AZ", "BX", "BY", "BZ", "R")
_KEY = re.compile(r"cap([A-Za-z][A-Za-z0-9]*?)(?:C([0-9]+))?(Enable|AX|AY|AZ|BX|BY|BZ|R)\Z", re.ASCII)
_ENTRY = re.compile(r"[ \t\r\v\f]*([^ \t\r\v\f]+)(?:[ \t\r\v\f]+(.*))?\Z", re.ASCII)
_DECIMAL = re.compile(DECIMAL + r"(?=[ \t\r\v\f#;]|\Z)", re.ASCII)
_CONTROL_KEYS = {
    "capMirrorL", "capMirrorComputedTol", "capAutoFit", "pelvisFollow",
    "bodyFollowThighTop", "bodyFollowWaist", "bodyFollowShoulder",
    "rigWorld", "rigWorldRoom", "rigWorldPlayerBody", "pcwOthers", "pcwCreatures", "pcwOne",
}

# CapFix.cpp kSlotNode at the same reviewed revision as the parser. The bracket
# suffix and the trailing space in Foot/COM are part of the runtime node identity.
NODES = {
    "Hand": "NPC R Hand [RHnd]", "Fore": "NPC R Forearm [RLar]",
    "Upper": "NPC R UpperArm [RUar]", "Head": "NPC Head [Head]",
    "Spine0": "NPC Spine [Spn0]", "Spine1": "NPC Spine1 [Spn1]",
    "Spine2": "NPC Spine2 [Spn2]", "Neck": "NPC Neck [Neck]",
    "Thigh": "NPC R Thigh [RThg]", "Calf": "NPC R Calf [RClf]",
    "Foot": "NPC R Foot [Rft ]", "Com": "NPC COM [COM ]",
}
LEFT = {
    "Hand": "NPC L Hand [LHnd]", "Fore": "NPC L Forearm [LLar]",
    "Upper": "NPC L UpperArm [LUar]", "Thigh": "NPC L Thigh [LThg]",
    "Calf": "NPC L Calf [LClf]", "Foot": "NPC L Foot [Lft ]",
}
_PAIRED = frozenset(LEFT)


def bone_stem(name):
    # Some werewolf nodes carry the opposite bracket tag. Keep the anatomical
    # side from the full stem and reject multiple candidates for that stem.
    return name.rsplit("[", 1)[0].rstrip(" \t")


def unique_bone(names, target):
    key = bone_stem(target)
    matches = [name for name in names if bone_stem(name) == key]
    return matches[0] if len(matches) == 1 else None


def slot_key(bone: str) -> str:
    """Tells the body part from the name of the bone: "NPC L Thigh [LThg]" -> "thigh"."""
    core = bone.split("[")[0].strip().lower()
    for prefix in ("npc ", "l ", "r "):
        while core.startswith(prefix):
            core = core[len(prefix):]
    return core.replace(" ", "")


SLOTS = {slot_key(node): slot for slot, node in NODES.items()}


def _prefix(slot, index):
    return "cap%sC%d" % (slot, index) if index else "cap" + slot


def lines(rows: list[dict]) -> list[str]:
    """A validated source snippet, never an effective-runtime capsule prediction.

    Shape metadata describes what collider_save will write. An unchanged direct shape
    and a one-child list have different Hand keys. Original nested/wrapped lists stay
    unsupported until an explicit NIF edit gives them a known direct-capsule layout.
    Whole bilateral exports are refused: use --find for the exact right/center source
    or the explicit existing-document editor when a mapping requires user judgment.
    """
    out = []
    used = set()
    for row in rows:
        slot = SLOTS.get(slot_key(row["bone"]))
        if slot is None:
            continue
        if row["bone"] != NODES[slot]:
            raise ValueError(t("ppbExport.node", bone=row["bone"], expected=NODES[slot]))
        if slot in used:
            raise ValueError(t("ppbExport.duplicate", slot=slot, bone=row["bone"]))
        used.add(slot)
        caps = row.get("capsuleGeometry")
        if not isinstance(caps, list):
            raise ValueError(t("ppbExport.precision", bone=row["bone"]))
        kind = row.get("shapeKind")
        if kind == "bhkCapsuleShape":
            supported = len(caps) == 1
        elif kind == "bhkListShape":
            supported = (row.get("shapeChildren") == ["bhkCapsuleShape"] * len(caps)
                         and bool(caps))
        else:
            supported = False
        if not supported:
            raise ValueError(t("ppbExport.topology", bone=row["bone"], kind=kind or "?"))
        first = 1 if slot == "Hand" and kind == "bhkListShape" else 0
        maximum = SLOT_CHILDREN[slot] + 1 - first
        if len(caps) > maximum:
            raise ValueError(t("ppbExport.children", bone=row["bone"], count=len(caps), maximum=maximum))
        for index, cap in enumerate(caps):
            if type(cap.get("index")) is not int or cap["index"] != index:
                raise ValueError(t("ppbExport.topology", bone=row["bone"], kind=kind))
            prefix = _prefix(slot, index + first)
            out.append(prefix + "Enable 1")
            for end, key in (("A", "p1"), ("B", "p2")):
                for axis, name in enumerate("XYZ"):
                    out.append(f"{prefix}{end}{name} {_number(cap[key][axis])}")
            out.append(f"{prefix}R {_number(cap['radius'], radius=True)}")
    return out


def _number(value, *, radius=False) -> str:
    """Round-trip PPB's float fields rather than rounding a small radius to zero."""
    try:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError
        rounded = float32(value)
        if (not math.isfinite(rounded) or (value != 0 and rounded == 0) or
                (radius and rounded <= 0)):
            raise ValueError
    except (ValueError, TypeError, OverflowError, struct.error):
        raise ValueError(t("ppbExport.number")) from None
    return format(rounded, ".9g")


def parse_document(text, *, max_chars=2_000_000, max_fields=20_000):
    """Return source spans plus conservative capsule metadata, without rewriting text.

    The numeric subset permits ordinary decimal/exponent values followed by ASCII
    whitespace, a comment marker, or end-of-line. C++ numeric-prefix edge cases
    (``1foo``, incomplete exponents, etc.) stay opaque and block geometry transfer.
    ``transfer_supported`` means complete manual source geometry only; every
    capsule's ``runtime_resolved`` remains false. A consumer must resolve field IDs
    against its current edited field values, not cache numeric geometry here.
    """
    result = new_document("ppb", text, max_chars, max_fields, capsules=[], controls={},
                          provenance={"repository": UPSTREAM_URL, "commit": UPSTREAM_COMMIT},
                          runtime_resolved=False)
    groups, field_by_id, warned = {}, {}, set()

    def warn(code, message, *, owner=None, line=None, **extra):
        identity = (code, owner)
        if identity in warned:
            return
        warned.add(identity)
        item = {"code": code, "message": message, **extra}
        if owner is not None:
            item["group"] = owner
        if line is not None:
            item["line"] = line
        result["warnings"].append(item)

    def capsule(slot, index):
        identity = (slot, index)
        if identity not in groups:
            ident = "g%d" % len(groups)
            label = _prefix(slot, index)
            group = {"id": ident, "label": label, "slot": slot, "index": index}
            result["groups"].append(group)
            cap = {**group, "group": ident, "fields": {}, "occurrences": {}, "issues": [],
                   "child_index": index - 1 if slot == "Hand" and index else index,
                   "shape_scope": ("single" if slot == "Hand" and index == 0 else
                                   "single_or_list_child" if index == 0 else "list_child"),
                   "frame": "body-local", "units": "game_units", "supported": True,
                   "source_supported": True, "runtime_resolved": False,
                   "mirror": {"paired": slot in _PAIRED, "axis": "x", "radius": "same",
                              "policy": "hkx_or_x",
                              "runtime_resolved": False}}
            groups[identity] = cap
            result["capsules"].append(cap)
            result["records"].append({"id": "r%d" % (len(groups) - 1), "type": "raw",
                                      "group": ident, "label": label, "range_supported": False,
                                      "interpretation": t("ppbw.sourceOnly")})
        return groups[identity]

    warn("ppb_source_only", t("ppbw.sourceOnly"))
    warn("ppb_runtime_unresolved", t("ppbw.runtime"))
    cursor = 0
    # PPB uses std::getline(..., '\n'). Other Unicode line separators must never
    # turn an opaque line into an additional command in our adapter.
    for number, raw in enumerate(text.split("\n"), 1):
        line_start = cursor
        cursor += len(raw) + 1
        entry = _ENTRY.fullmatch(raw)
        if not entry:
            continue
        key, tail = entry.groups()
        if number == 1 and key.startswith("\ufeff"):
            warn("ppb_bom", t("ppbw.bom"), line=number)
            continue
        match = _KEY.fullmatch(key)
        control = key in _CONTROL_KEYS
        if not match and not control:
            continue
        cap = None
        if match:
            slot, suffix, parameter = match.groups()
            valid_suffix = suffix is None or (not suffix.startswith("0") and len(suffix) <= 2)
            index = 0 if suffix is None else int(suffix) if valid_suffix else -1
            if slot not in SLOT_CHILDREN or not valid_suffix or not 0 <= index <= SLOT_CHILDREN[slot]:
                warn("ppb_unsupported_key", t("ppbw.unsupported"), line=number, key=key)
                continue
            cap = capsule(slot, index)
        value_match = _DECIMAL.match(tail or "")
        value = float(value_match.group()) if value_match else None
        # PPB extracts float, not double. Values outside that finite domain cannot
        # be labelled supported even when Python would accept their spelling.
        valid = value is not None and abs(value) <= FLOAT_MAX
        if valid and value != 0 and float32(value) == 0:
            valid = False
        if not valid:
            if cap is not None:
                if "numeric_syntax" not in cap["issues"]:
                    cap["issues"].append("numeric_syntax")
                warn("ppb_malformed", t("ppbw.malformed"), owner=cap["id"], line=number, key=key)
            elif control:
                result["controls"].setdefault(key, {"value": None, "line": number})["ambiguous"] = True
            continue
        start = line_start + entry.start(2)
        if control:
            previous = result["controls"].get(key, {})
            result["controls"][key] = {"value": value, "line": number, "start": start,
                                       "end": start + len(value_match.group()), "editable": False,
                                       "ambiguous": previous.get("ambiguous", False)}
            continue
        if len(result["fields"]) >= max_fields:
            raise ValueError(t("physicsw.size"))
        ident = "f%d" % len(result["fields"])
        field = {"id": ident, "group": cap["id"], "label": parameter, "parameter": parameter,
                 "key": key, "value": value, "start": start, "end": start + len(value_match.group()),
                 "line": number, "active": True}
        previous = cap["fields"].get(parameter)
        if previous is not None:
            field_by_id[previous]["active"] = False
            field_by_id[previous]["superseded_by"] = ident
            warn("ppb_last_wins", t("ppbw.duplicates"), owner=cap["id"], line=number)
        cap["fields"][parameter] = ident
        cap["occurrences"].setdefault(parameter, []).append(ident)
        result["fields"].append(field)
        field_by_id[ident] = field


    for cap in result["capsules"]:
        fields = cap["fields"]
        cap["missing"] = [parameter for parameter in _PARAMETERS if parameter not in fields]
        cap["complete"] = not cap["missing"]
        if cap["missing"]:
            warn("ppb_incomplete", t("ppbw.incomplete"), owner=cap["id"])
        radius = field_by_id[fields["R"]]["value"] if "R" in fields else None
        if radius is not None and radius <= 0:
            cap["issues"].append("nonpositive_radius")
            warn("ppb_nonpositive_radius", t("ppbw.nonpositive"), owner=cap["id"])
        cap["geometry_supported"] = cap["complete"] and "numeric_syntax" not in cap["issues"]
        cap["transfer_supported"] = cap["geometry_supported"] and radius is not None and radius > 0
        cap["geometry"] = {"p1": [fields.get("A" + axis) for axis in "XYZ"],
                           "p2": [fields.get("B" + axis) for axis in "XYZ"],
                           "radius": fields.get("R"), "enabled": fields.get("Enable")}
        if cap["slot"] == "Hand":
            warn("ppb_hand_index", t("ppbw.hand"), owner=cap["id"])
    controls = result["controls"]
    if "capMirrorL" in controls:
        warn("ppb_mirror", t("ppbw.mirror"))
    if "capAutoFit" in controls:
        warn("ppb_autofit", t("ppbw.autofit"))
    return result


def ppb_value(value):
    value = _finite(value)
    if abs(value) > FLOAT_MAX or value != 0 and float32(value) == 0:
        raise ValueError(t("ppbw.float"))
    return value


class PpbDocument(PhysicsWorkspace):
    """Bind source IDs once. Staged edits share only the unchanged source and indices."""

    def _validate(self, document):
        source, fields, radii = super()._validate(document)
        for field in fields.values():
            ppb_value(field["value"])
        capsules = source.get("capsules")
        if not isinstance(capsules, list):
            raise ValueError(t("physicsw.document"))
        groups = {group["id"] for group in source["groups"]}
        bindings = {}
        for cap in capsules:
            if (not isinstance(cap, dict) or not isinstance(cap.get("id"), str)
                    or cap["id"] in bindings or cap["id"] not in groups
                    or type(cap.get("geometry_supported")) is not bool
                    or not isinstance(cap.get("fields"), dict) or not isinstance(cap.get("geometry"), dict)):
                raise ValueError(t("physicsw.document"))
            active = cap["fields"].values()
            if any(not isinstance(key, str) or key not in fields
                   or fields[key].get("group") != cap["id"] or fields[key].get("active") is not True
                   for key in active):
                raise ValueError(t("physicsw.document"))
            geometry = cap["geometry"]
            if any(not isinstance(geometry.get(key), list) or len(geometry[key]) != 3 for key in ("p1", "p2")):
                raise ValueError(t("physicsw.document"))
            bindings[cap["id"]] = None
            if cap["geometry_supported"]:
                ids = (*geometry["p1"], *geometry["p2"], geometry.get("radius"), geometry.get("enabled"))
                if any(not isinstance(key, str) or key not in active for key in ids) or len(set(ids)) != 8:
                    raise ValueError(t("physicsw.document"))
                if cap.get("frame") == "body-local" and all(fields[key].get("editable") is not False for key in ids[:-1]):
                    bindings[cap["id"]] = ids[:-1]
        self._bindings = bindings
        return source, fields, radii

    def state(self):
        result = super().state()
        for cap in result.get("capsules", ()):
            cap["transfer_supported"] = cap["geometry_supported"] and self._value(cap["geometry"]["radius"]) > 0
        return result

    def geometry(self, capsule_id):
        """Use only active, editable fields in the requested body-local frame."""
        ids = self._bindings.get(capsule_id) if self._document and isinstance(capsule_id, str) else None
        if ids is None:
            raise ValueError(t("ppbw.transfer"))
        values = [self._value(key) for key in ids]
        if values[-1] <= 0:
            raise ValueError(t("ppbw.transfer"))
        return ids, {"p1": values[:3], "p2": values[3:6], "radius": values[6]}

    def stage_geometry(self, ids, p1, p2, radius, touched=("p1", "p2", "radius")):
        """Validate the whole capsule, but keep the exact tokens of untouched fields."""
        if radius <= 0:
            raise ValueError(t("ppbw.transfer"))
        values = [ppb_value(float(v)) for v in (*p1, *p2, radius)]
        parts = ("p1",) * 3 + ("p2",) * 3 + ("radius",)
        return self._stage((key, value) for key, value, part in zip(ids, values, parts) if part in touched)
