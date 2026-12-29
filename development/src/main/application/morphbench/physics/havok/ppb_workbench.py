"""The PPB editor accepts a selected local capsule and named PPB inputs.

No paths are accepted from JSON. Automatic discovery follows the active NIF's
own meshes root and sees the same virtual Data as the host.
"""
from __future__ import annotations

import hashlib
import stat
from pathlib import Path

import numpy as np

from .ppb import NODES
from .ppb_mirror import LEFT, mirror_plan, reflected, unique_bone
from .ppb_motion import DrivePose, motion_rule
from .ppb_target import PpbError, PpbProfile

FILES = {"PPB_tuning.txt": "tuning", "PPB_skeletons.txt": "skeletons",
         "PPB_Settings.ini": "settings", "PPB_Skeletons_Added_Race.ini": "assignments"}
MAX_BYTES = 2_000_000


def _regular(path, root, allows):
    # USVFS redirects reads to the current winner. Do not resolve its virtual
    # paths, or follow a real junction placed inside an imported mod.
    if not allows(path) or not path.exists():
        return False
    for entry in (path, *path.parents):
        if entry == root:
            return True
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PpbError("unsafe_path", entry.name)
    return False


def _read(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise PpbError("invalid_text", path.name)
    return data.decode("utf8")


def _profile_files(rig, allows):
    meshes = next((p for p in Path(rig.path).parents if p.name.casefold() == "meshes"), None)
    if not meshes:
        return {}
    plugins = meshes.parent / "SKSE/Plugins"
    files = {}
    for name in FILES:
        path = plugins / name
        if _regular(path, meshes.parent, allows) and path.is_file():
            files[name] = _read(path)
    folder = plugins / "PPB/Choices"
    if _regular(folder, meshes.parent, allows) and folder.is_dir():
        total = 0
        for path in folder.iterdir():
            if path.suffix.casefold() != ".ini" or not _regular(path, meshes.parent, allows) or not path.is_file():
                continue
            if path.name.casefold() in {k.casefold() for k in files}:
                raise PpbError("invalid_settings", path.name)
            text = _read(path)
            total += len(text)
            if total > MAX_BYTES or len(files) >= 128:
                raise PpbError("invalid_settings")
            files[path.name] = text
    return files


def _inputs(files):
    if not isinstance(files, dict) or len(files) > 128:
        raise PpbError("invalid_settings")
    result = {}
    seen = set()
    choices = {}
    keys = {k.casefold(): v for k, v in FILES.items()}
    for name, text in files.items():
        if (not isinstance(name, str) or not isinstance(text, str) or len(text.encode('utf8')) > MAX_BYTES or
                not name or len(name) > 255 or any(c in name for c in "\\/:\0") or name.casefold() in seen):
            raise PpbError("invalid_file")
        seen.add(name.casefold())
        key = keys.get(name.casefold())
        if key:
            result[key] = text
        elif name.lower().endswith(".ini") and name.lower() not in ("ppb.ini", "ppb_options.ini"):
            choices[name] = text
        else:
            raise PpbError("invalid_file", name)
    return dict(result, overrides=choices)


def profile_hashes(fields):
    """Hash only actual inputs. An absent file is distinct from a supplied empty file."""
    entries = {k: fields[key] for k, key in FILES.items() if key in fields}
    entries.update({"PPB/Choices/" + key: text for key, text in fields["overrides"].items()})
    return {k: hashlib.sha256(text.encode("utf8")).hexdigest()
            for k, text in entries.items() if text is not None}


def _geometry(capsule):
    return dict(p1=capsule.p1.tolist(), p2=capsule.p2.tolist(), radius=capsule.radius)


def bilateral(rig, target):
    """A PPB write can mirror. An untouched NIF keeps its own left shape."""
    if not target["paired"] or target["left"]:
        return None
    slot, index = target["slot"], target["index"]
    other = unique_bone(rig.bodies, LEFT[slot])
    if other is None or index >= len(rig.bodies[other]._original_capsules):
        return dict(reason="missing_pair", verified=False)
    controls = target["controls"]
    plan = mirror_plan(rig.ragdoll, slot, controls["capMirrorComputedTol"])
    original = _geometry(rig.bodies[other]._original_capsules[index])
    configured, source = original, "nif"
    if target["source"] == "unresolved":
        configured, source = None, "unresolved"
    elif target["source"] in ("global", "npc") and controls["capMirrorL"] > .5:
        configured = reflected(target["configured"], plan)
        source = "mirror"
    return dict(plan, bone=other, index=index, original=original, configured=configured, source=source)


def _tilt(rig, target, tilt):
    """Local X control about the hip line. Never modify the loaded NIF pose."""
    if type(tilt) not in (int, float) or not -90 <= tilt <= 90:
        raise PpbError("invalid_angle")
    if not tilt or target["slot"] != "Com" or not target["configured"]:
        return None
    angle = np.deg2rad(tilt)
    c, s = np.cos(angle), np.sin(angle)
    rotation = np.eye(4)
    rotation[1:3, 1:3] = [[c, -s], [s, c]]
    pose = DrivePose(rig.ragdoll, nodes={NODES["Com"]: np.eye(4), "NPC Pelvis [Pelv]": rotation})
    try:
        return pose.project(target["configured"], bone=target["bone"], family=target["family"],
                            role=target["role"], controls=target["controls"])["local"]
    except ValueError as exc:
        raise PpbError("missing_pose", exc) from exc


def workbench(bench, *, bone, index, files=None, context=None, scope=None, activate=False,
              tilt=0, discover=False, observations=None, actor=None):
    """Return preview layers, verified replacement texts and optional measured deltas."""
    bench._require_rig()
    rig = bench.rig
    if type(discover) is not bool or type(activate) is not bool:
        raise PpbError("invalid_target")
    if files is None:
        files = {}
    if context is None:
        context = {}
    if not isinstance(context, dict) or set(context) - {"race", "sex", "model", "npc", "excluded"}:
        raise PpbError("invalid_target")
    selected = _inputs(files)
    found = _profile_files(rig, bench.env.allows) if discover else {}
    profile_fields = _inputs(found)
    overrides = selected.pop("overrides")
    names = {k.casefold() for k in overrides}
    profile_fields["overrides"] = {k: v for k, v in profile_fields["overrides"].items()
                                   if k.casefold() not in names} | overrides
    profile_fields.update(selected)
    current = bench.ppb_export(if_loaded=True)
    if current is not None and "tuning" not in selected:
        profile_fields["tuning"] = current
    profile = PpbProfile(**profile_fields)
    result = {}
    if scope is None:
        target = profile.target(rig, bone, index, **context)
    else:
        for name in ("skeletons", "tuning") if scope == "globalTuning" else ("skeletons",):
            if name not in profile_fields:
                raise PpbError("missing_" + name)
        change = profile.export(rig, bone, index, scope=scope, activate=activate, **context)
        result.update(files=change["files"], priorSource=change["before"]["source"])
        target = change["after"]
        profile_fields.update({FILES[k]: v for k, v in change["files"].items()})
        profile = PpbProfile(**profile_fields)
    result.update(target=target, inputs=[name for name, key in FILES.items() if key in profile_fields],
                  hashes=profile_hashes(profile_fields), discovered=list(found), mirror=bilateral(rig, target),
                  rule=motion_rule(target["family"], target["role"], target["controls"]),
                  tilted=_tilt(rig, target, tilt))
    if observations is not None:
        from .ppb_samples import compare
        result["samples"] = compare(rig, profile, target, observations, result["hashes"],
                                    actor=actor, context=context, mirror=result["mirror"])
    return result
