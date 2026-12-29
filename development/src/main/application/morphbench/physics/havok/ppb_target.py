"""Resolve PPB 3.0 NPC capsule addresses against an actual NIF and mapping files.

This is a static decision. Loading an actor, enabling its controller and applying
body/pose dependent corrections are separate observations.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

from ...common.numbers import NUMBER, float32
from .ppb import (LEFT, NODES, SLOT_CHILDREN, _PARAMETERS, _number, _prefix,
                  bone_stem, parse_document, unique_bone)
from .ppb_catalog import FAMILIES, PATHS, ROLES

SLOT_NAMES = dict(zip(NODES, (
    "hand", "forearm", "upperarm", "head", "spine0", "spine1",
    "spine2", "neck", "thigh", "calf", "foot", "com",
), strict=True))
SLOTS = tuple(NODES)
_PLUGIN = re.compile(r"([\da-f]{1,8}):([^<>:/\\|?*\"#\x00-\x1f]+\.es[mlp])\Z", re.I | re.ASCII)
_CONTROLS = dict(capMirrorL=1, capMirrorComputedTol=0.05, capAutoFit=0, pelvisFollow=2,
                 bodyFollowThighTop=1, bodyFollowWaist=1, bodyFollowShoulder=1,
                 rigWorld=0, rigWorldRoom=0, pcwOthers=0, pcwCreatures=0, rigWorldPlayerBody=0)
_PRIVATE = dict(bFurniture="rigWorldRoom", bOtherPeople="pcwOthers",
                bCreatures="pcwCreatures", bYourBody="rigWorldPlayerBody")
_RACE_KEYS = {"F": ("race", "femaleModelContains"), "M": ("maleRace", "maleModelContains")}


class PpbError(ValueError):
    """Stable diagnostic for the CLI, SDK and translated editor."""

    def __init__(self, code, detail=""):
        self.code = code
        super().__init__(code + (" (" + str(detail) + ")" if detail else ""))


def _text(value):
    if not isinstance(value, str) or "\x00" in value or len(value) > 2_000_000:
        raise PpbError("invalid_text")
    return value


def _model(path):
    parts = str(path).replace("\\", "/").split("/")
    if "meshes" in (p.casefold() for p in parts):
        i = max(i for i, p in enumerate(parts) if p.casefold() == "meshes")
        parts = parts[i + 1:]
    return "/".join(parts).strip("/")


def _basename(path):
    return _model(path).rsplit("/", 1)[-1]


def _npc(ref):
    match = _PLUGIN.fullmatch(ref)
    if not match:
        raise PpbError("npc_base_required")
    number, plugin = match.groups()
    value = int(number, 16)
    if (not 0 < value <= 0xffffff or plugin != " ".join(plugin.split()) or
            re.search(r"\.es[mlp] ", plugin, re.I)):
        raise PpbError("npc_base_required")
    return f"{value:06X}:{plugin}"


def _values(row):
    try:
        if len(row["p1"]) != 3 or len(row["p2"]) != 3:
            raise ValueError
        return [_number(x) for x in (*row["p1"], *row["p2"])] + [_number(row["radius"], radius=True)]
    except (KeyError, TypeError, ValueError):
        raise PpbError("invalid_geometry") from None


def _geometry(values):
    try:
        nums = [float32(float(x)) for x in values]
        if len(nums) == 7 and all(math.isfinite(x) for x in nums) and nums[6] > 0:
            return dict(p1=nums[:3], p2=nums[3:6], radius=nums[6])
    except (ValueError, OverflowError):
        pass
    raise PpbError("invalid_geometry")


def _replace(source, changes=(), append=()):
    parts, cursor = [], 0
    for start, end, value in sorted(changes):
        parts.extend((source[cursor:start], value))
        cursor = end
    parts.append(source[cursor:])
    if append:
        eol = "\r\n" if "\r\n" in source else "\n"
        if source and not source.endswith("\n"):
            parts.append(eol)
        parts.extend(line + eol for line in append)
    return "".join(parts)


def _layout(rig):
    found = {}
    for names in (NODES, LEFT):
        for slot, expected in names.items():
            node = unique_bone(rig.bodies, expected)
            if node is None:
                if any(bone_stem(name) == bone_stem(expected) for name in rig.bodies):
                    raise PpbError("ambiguous_node", expected)
                continue
            body = rig.bodies[node]
            n = len(body.capsules)
            if body.shape_kind == "bhkCapsuleShape" and n == 1:
                count = -1
            elif (body.shape_kind == "bhkListShape" and n and
                  tuple(body.shape_children or ()) == ("bhkCapsuleShape",) * n):
                count = n
            else:
                raise PpbError("unsupported_shape", node)
            found[slot, names is LEFT] = node, count
    return found


def child_role(family, cell, index):
    """A numbered legacy child has no public role. A dash is reserved for padding."""
    name = ROLES[abs(FAMILIES[family][2][cell])][index]
    return None if name == "#" else name


def _new_role_addresses():
    places = {}
    for _, flags, table in FAMILIES.values():
        if flags & 1:
            for cell, group in enumerate(table):
                for index, name in enumerate(ROLES[abs(group)]):
                    if name not in ("-", "#"):
                        places.setdefault(name.casefold(), set()).add((cell, index))
    return {name: next(iter(cells)) for name, cells in places.items() if len(cells) == 1}


_ROLE_ADDRESS = _new_role_addresses()


def _family(layout, path, sex):
    matched = []
    for family, (gender, flags, slots) in FAMILIES.items():
        if sex and gender not in ("*", sex):
            continue
        for i, group in enumerate(slots):
            slot = SLOTS[i % len(SLOTS)]
            if i >= len(SLOTS) and slot not in LEFT:
                continue
            size = -1 if group < 0 else len(ROLES[group])
            if layout.get((slot, i >= len(SLOTS)), (None, 0))[1] != size:
                break
        else:
            matched.append(family)
    path = "/" + _model(path).casefold()
    rules = [(len(suffix), key) for suffix, key in PATHS if path.endswith(suffix)]
    longest = max((n for n, _ in rules), default=0)
    selected = [key for n, key in rules if n == longest and key in matched]
    if len(selected) == 1:
        return selected[0], "path_and_layout", matched
    # PPB takes a first-fit fallback. Do not authorize edits on indistinguishable
    # families merely because one was enumerated first.
    if len(matched) == 1:
        return matched[0], "layout_only", matched
    return None, "ambiguous_layout" if matched else "unknown_layout", matched


def _assignment(text, race, sex, model, *, excluded=False):
    trace = []
    if not sex:
        return model, trace
    name, contains = _RACE_KEYS[sex]
    section = ""
    for line, raw in enumerate(text.split("\n"), 1):
        value = re.split(r"[;#]", raw, 1)[0].strip(" \t\r")
        if value.startswith("[") and "]" in value:
            section = value[1:value.index("]")]
            continue
        key, _, entry = (x.strip(" \t\r") for x in value.partition("="))
        if not section or not entry:
            continue
        if ((key == name and entry.casefold() == race.casefold()) or
                (key == contains and not excluded and entry.casefold() in model.casefold())):
            model = section
            trace.append(dict(source="PPB_Skeletons_Added_Race.ini", line=line, key=key, path=model))
    return model, trace


def _switch(token, choice):
    s = token.strip().strip('"').strip().casefold()
    if s in ("yes", "on", "true"):
        return True
    if s in ("no", "off", "false"):
        return False
    if s == "default" and not choice:
        return True
    s = s.rstrip("%").strip().replace(",", ".")
    if "e" not in s and NUMBER.fullmatch(s):
        value = float(s)
        if not choice or value in (0, 1):
            return value != 0
    return None


def _settings(controls, settings, choices, notes):
    """PrivateWorlds switches. Explicit main settings win over sorted installer choices."""
    keys = {key.lower(): key for key in ("bPrivateWorlds", *_PRIVATE)}
    values = {}
    files = [(k, choices[k], True) for k in sorted(choices, key=lambda k: (k.lower(), k))
             if k.lower().endswith(".ini")]
    if settings is not None:
        files.append(("PPB_Settings.ini", settings, False))
    for filename, text, choice in files:
        for n, raw in enumerate(re.split(r"\r\n|\n|\r", _text(text).lstrip("\ufeff")), 1):
            name, sep, value = re.split(r"[;#]", raw, 1)[0].partition("=")
            key = keys.get(name.strip().lower())
            if not key or not sep:
                continue
            enabled = _switch(value, choice)
            if enabled is None:
                notes.append(dict(code="invalid_choice" if choice else "setting_default",
                                  key=key, file=filename, line=n))
                if choice:
                    continue
                enabled = True
            values[key] = dict(enabled=enabled, file=filename, line=n)
    off = not values.get("bPrivateWorlds", {}).get("enabled", True)
    if (settings is not None or "bPrivateWorlds" in values) and not off:
        controls["rigWorld"] = 1
    for key, field in _PRIVATE.items():
        if not values.get(key, {}).get("enabled", True):
            controls[field] = 0
    return dict(settings=values, disabled=off, requested=not off and controls["rigWorld"] > 0.5,
                channels={k: controls[f] for k, f in _PRIVATE.items()})


@dataclass(frozen=True)
class _Override:
    base: str
    slot: str
    child: str
    geometry: dict
    spans: tuple
    line: int


def _override(raw, start, number):
    words = list(re.finditer(r"\S+", raw, re.ASCII))
    end = next(i for i in range(1, len(words)) if words[i][0][-4:].lower() in (".esp", ".esm", ".esl"))
    base = _npc(" ".join(word[0] for word in words[1:end + 1]))
    slot, role = words[end + 1][0], words[end + 2][0]
    values = words[end + 3:end + 10]
    if len(values) != 7 or any(not NUMBER.fullmatch(v[0]) for v in values):
        raise PpbError("invalid_npc_line")
    if slot not in SLOT_NAMES.values():
        raise PpbError("invalid_npc_slot")
    if re.fullmatch(r"[0-9]{1,3}", role):
        role = str(int(role))
    else:
        address = _ROLE_ADDRESS.get(role.casefold())
        if not address or address[0] >= len(SLOTS) or SLOT_NAMES[SLOTS[address[0]]] != slot:
            raise PpbError("invalid_npc_role")
    return _Override(base, slot, role, _geometry([v[0] for v in values]),
                     tuple((v.start() + start, v.end() + start) for v in values), number)


def _skeleton_lines(text, notes):
    gates, overrides, races = [], [], []
    cursor = 0
    for n, line in enumerate(text.split("\n"), 1):
        start = cursor
        cursor += len(line) + 1
        raw = line.partition("#")[0]
        parts = raw.split()
        if not parts:
            continue
        if parts[0] == "race" and len(parts) > 2:
            races.append((n, parts[1], raw.split(None, 2)[2].rstrip()))
        if parts[0] == "sculpt":
            target = raw.split(None, 1)[1].strip() if len(parts) > 1 else ""
            slot = None
            if len(parts) >= 3 and "." not in parts[-1]:
                target, slot = target.rsplit(None, 1)
                target = target.rstrip()
            if not target or slot is not None and slot not in SLOT_NAMES.values():
                notes.append(dict(code="invalid_sculpt", line=n))
                continue
            gates.append(dict(file=target, slot=slot, line=n))
        if parts[0] == "npcCap":
            try:
                overrides.append(_override(raw, start, n))
            except (IndexError, StopIteration, ValueError):
                notes.append(dict(code="invalid_npc_line", line=n))
    return gates, overrides, races

class PpbProfile:
    """Parsed text inputs for multiple queries or exports. No filesystem access."""

    def __init__(self, *, tuning="", skeletons="", assignments="", settings=None, overrides=None):
        self.tuning = _text(tuning)
        self.skeletons = _text(skeletons)
        self.assignments = _text(assignments)
        if settings is not None:
            _text(settings)
        if overrides is None:
            overrides = {}
        if not isinstance(overrides, dict) or not all(isinstance(key, str) for key in overrides):
            raise PpbError("invalid_settings")
        self.settings, self.overrides = settings, overrides
        self.notes = []
        self.gates, self.npc_caps, self.races = _skeleton_lines(self.skeletons, self.notes)
        self.gate = self.gates[-1] if self.gates else None
        document = parse_document(self.tuning)
        self.groups = {c["label"]: c for c in document["capsules"]}
        self.fields = {f["id"]: f for f in document["fields"]}
        self.controls = _CONTROLS.copy()
        self.ambiguous = []
        for key, record in document["controls"].items():
            if record["ambiguous"]:
                self.ambiguous.append(key)
                self.notes.append(dict(code="invalid_control", key=key, line=record["line"]))
            elif key in self.controls:
                self.controls[key] = float32(record["value"])
        self.worlds = _settings(self.controls, settings, overrides, self.notes)

    def assigned(self, *, sex, race, model, excluded=False):
        """Resolve ordered race assignments for an adult, conditional on model availability."""
        if sex not in ("", "F", "M"):
            raise PpbError("invalid_sex")
        model, trace = _assignment(self.assignments, race, sex, model.replace("/", "\\"),
                                   excluded=excluded)
        if sex == "F":
            for line, key, path in self.races:
                if race.casefold() == key.casefold():
                    model = path
                    trace.append(dict(source="PPB_skeletons.txt", line=line, key="race", path=path))
        return dict(model=_model(model), trace=trace, conditional=bool(trace))

    def _lookup(self, npc, name, target):
        if not npc:
            return []
        return [cap for cap in self.npc_caps if cap.base.casefold() == npc.casefold() and
                cap.slot == name and cap.child.casefold() == target.casefold()]

    def _global(self, key):
        group = self.groups.get(key)
        if not group:
            return None, "missing_group"
        if "numeric_syntax" in group["issues"]:
            return None, "invalid_group"
        active = {k: self.fields[f]["value"] for k, f in group["fields"].items()}
        if float32(active.get("Enable", 1)) <= 0.5:
            return None, "disabled_group"
        if not group["transfer_supported"]:
            return None, "partial_group"
        return _geometry([active[k] for k in _PARAMETERS[1:]]), "global"

    def target(self, rig, bone, index, *, path="", sex="", race="", model="", npc="", excluded=False):
        """Resolve one selected body-local capsule. No claims of live activation."""
        if any(not isinstance(x, str) or len(x) > 1024 or any(ord(c) < 32 for c in x)
               for x in (path, sex, race, model, npc, bone)) or type(excluded) is not bool:
            raise PpbError("invalid_target")
        npc = _npc(npc) if npc else ""
        if type(index) is not int or index < 0:
            raise PpbError("invalid_index")
        if bone not in rig.bodies or index >= len(rig.bodies[bone].capsules):
            raise PpbError("invalid_index")
        body = rig.bodies[bone]
        selected = rig.capsule_row(bone, index)
        original = body._original_capsules
        if index >= len(original) or selected["sourceBlock"] != original[index].block:
            raise PpbError("changed_layout")
        layout = _layout(rig)
        address = next((k for k, v in layout.items() if v[0] == bone), None)
        if not address:
            raise PpbError("unknown_slot", bone)
        slot, left = address
        name = SLOT_NAMES[slot]
        path = _model(path or rig.path)
        filename = _basename(path)
        family, proof, candidates = _family(layout, path, sex)
        # Auto selection uses a sex-specific PPB file only when path and layout
        # agree. A shared skeleton (such as the werewolf) cannot prove actor sex.
        resolved_sex = sex
        if not sex and family and proof == "path_and_layout":
            value = FAMILIES[family][0]
            if value in _RACE_KEYS:
                resolved_sex = value
        assigned = self.assigned(race=race, sex=resolved_sex, model=model, excluded=excluded)
        assigned["sex"] = resolved_sex
        role, target, flags = None, "", 0
        cell = SLOTS.index(slot) + len(SLOTS) * int(left)
        if family:
            flags = FAMILIES[family][1]
            role = child_role(family, cell, index)
            if role != "-":
                if flags & 1 and role and _ROLE_ADDRESS.get(role.casefold()) == (cell, index):
                    target = role
                elif flags & 2:
                    target = str(index)
        key_index = index + int(slot == "Hand" and layout[address][1] > 0)
        key = _prefix(slot, key_index) if key_index <= SLOT_CHILDREN[slot] else None
        gate = self.gate
        gate_match = bool(gate and gate["file"].casefold() == filename.casefold()
                          and gate["slot"] in (None, name))
        eligible = []
        if not family or proof == "layout_only":
            eligible.append(proof)
        if flags & 4:
            eligible.append("child_family")
        if role == "-":
            eligible.append("padding")
        if left:
            eligible.append("edit_right")
        if (race or model) and not resolved_sex:
            by_sex = [self.assigned(race=race, sex=s, model=model, excluded=excluded) for s in _RACE_KEYS]
            if by_sex[0]["model"].casefold() != by_sex[1]["model"].casefold():
                eligible.append("sex_required")
                assigned["model"] = ""
            elif by_sex[0]["model"]:
                # Both rules pick the same file. Preserve both sources without
                # implying that the first (female) rule determined the choice.
                trace = by_sex[0]["trace"] + by_sex[1]["trace"]
                assigned = dict(model=by_sex[0]["model"], trace=trace, conditional=bool(trace), sex="")
        if assigned["model"] and assigned["model"].casefold() != path.casefold():
            eligible.append("different_skeleton")
        if not filename.lower().endswith(".nif") or "#" in filename or filename != filename.strip():
            eligible.append("invalid_filename")
        if any(len(part.capsules) != len(part._original_capsules) or
               any(c.block != old.block for c, old in zip(part.capsules, part._original_capsules))
               for part in rig.bodies.values()):
            eligible.append("changed_layout")
        if self.ambiguous:
            eligible.append("invalid_control")
        if self.controls["capAutoFit"] > 0.5 and slot in ("Fore", "Upper"):
            eligible.append("auto_fit")
        if family and FAMILIES[family][0] == "M" and role and role.startswith("BreastCollider"):
            eligible.append("female_only")
        existing = self._lookup(npc, name, target)
        local = {"p1": original[index].p1.tolist(), "p2": original[index].p2.tolist(),
                 "radius": original[index].radius}
        current = {k: selected[k] for k in local}
        source, configured, reason = "nif", local, None
        if gate_match and key:
            cap, reason = self._global(key)
            if cap is not None:
                source, configured, reason = "global", cap, None
            elif reason != "disabled_group":
                source, configured = "unresolved", None
        if existing:
            source, configured = "npc", existing[-1].geometry
            reason = None
        if len(existing) > 1:
            eligible.append("duplicate_npc")
        if eligible:
            source, configured = "unresolved", None
        global_errors, npc_errors = eligible.copy(), eligible.copy()
        if not key:
            global_errors.append("no_global_key")
        group = self.groups.get(key)
        if group:
            if "numeric_syntax" in group["issues"]:
                global_errors.append("invalid_group")
            if any(len(v) != 1 for v in group["occurrences"].values()):
                global_errors.append("duplicate_key")
        if len(self.gates) > 1 or any(n["code"] == "invalid_sculpt" for n in self.notes):
            global_errors.append("ambiguous_sculpt")
        if gate and not gate_match:
            global_errors.append("sculpt_conflict")
        if existing:
            global_errors.append("npc_priority")
        if not npc:
            npc_errors.append("npc_base_required")
        if not target or layout[address][1] < 0:
            npc_errors.append("no_npc_address")
        if any(n["code"] == "invalid_npc_line" for n in self.notes):
            npc_errors.append("invalid_npc_line")
        return dict(bone=bone, index=index, path=path, filename=filename, assigned=assigned,
                    block=selected["sourceBlock"], kind=selected["shapeKind"], count=len(body.capsules),
                    nifSha256=rig.source_sha256, hkxSha256=getattr(rig.ragdoll, "source_sha256", None),
                    family=family, proof=proof, candidates=candidates, slot=slot, slotName=name,
                    role=role, left=left, paired=slot in LEFT, key=key, npc=npc, npcAddress=target,
                    gate=gate, gateMatch=gate_match, activationRequired=not gate, controls=self.controls.copy(),
                    privateWorlds=self.worlds, notes=self.notes, source=source, unresolved=reason,
                    original=local, edited=current, configured=configured, frame="body-local",
                    errors=dict(globalTuning=global_errors, npc=npc_errors), liveConfirmed=False)

    def _write_global(self, key, values):
        changes, append = [], []
        group = self.groups.get(key, {})
        for name, value in zip(_PARAMETERS, ("1", *values), strict=True):
            field = self.fields.get(group.get("fields", {}).get(name))
            if field:
                changes.append((field["start"], field["end"], value))
            else:
                append.append(f"{key}{name} {value}")
        return _replace(self.tuning, changes, append)

    def export(self, rig, bone, index, *, scope, activate=False, **context):
        """Return complete replacement texts without touching the loaded files."""
        if scope not in ("globalTuning", "npc") or type(activate) is not bool:
            raise PpbError("invalid_scope")
        target = self.target(rig, bone, index, **context)
        errors = target["errors"][scope]
        if errors:
            raise PpbError(errors[0])
        values = _values(target["edited"])
        tuning, skeletons = self.tuning, self.skeletons
        files = {}
        if scope == "globalTuning":
            if target["activationRequired"]:
                if not activate:
                    raise PpbError("sculpt_required")
                line = f"sculpt {target['filename']} {target['slotName']}"
                skeletons = _replace(skeletons, append=[line])
                files["PPB_skeletons.txt"] = skeletons
            tuning = self._write_global(target["key"], values)
            files["PPB_tuning.txt"] = tuning
        else:
            base, slot, role = target["npc"], target["slotName"], target["npcAddress"]
            existing = self._lookup(base, slot, role)
            if existing:
                skeletons = _replace(skeletons, [(a, b, v) for (a, b), v in
                                                 zip(existing[0].spans, values, strict=True)])
            else:
                line = " ".join(("npcCap", base, slot, role, *values))
                skeletons = _replace(skeletons, append=[line])
            files["PPB_skeletons.txt"] = skeletons
        check = PpbProfile(tuning=tuning, skeletons=skeletons, assignments=self.assignments,
                           settings=self.settings, overrides=self.overrides)
        actual = check.target(rig, bone, index, **context)
        if (actual["source"] != ("global" if scope == "globalTuning" else "npc") or
                actual["configured"] != _geometry(values)):
            raise PpbError("round_trip_failed")
        return dict(files=files, after=actual, before=target)
