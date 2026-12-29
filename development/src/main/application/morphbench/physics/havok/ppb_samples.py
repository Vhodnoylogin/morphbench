"""Compare one PPB 3 capsule to imported, independently measured VR samples.

This is a pose-conditioned prediction. PPBT supplies world points if available.
For a legacy exact-tag miss, the physical shape and its engine-reported world
bounds remain separately identifiable.
The body frame is measured in Havok. Neither measured local endpoints nor
PPBT world endpoints are used to construct the prediction.
"""
from __future__ import annotations

import math
import re

import numpy as np

from ...common.numbers import finite_number
from .ppb_motion import DrivePose, motion_rule, to_world
from .ppb_target import PpbError, SLOTS, child_role
from .ppb_workbench import FILES

_STOCK = "cf71b384209de42d384ec4796ff3e7136741f483356ee6863385a188adc21d9c"
_SHA = re.compile("[0-9a-f]{64}")
# Different error budgets for body-local numbers and world-space float32.
# These are checks for the calibrated test cell, not general collision margins.
LIMITS = {"local": .0001, "radius": .00001, "world": .005, "reprojection": .005, "bounds": .005}


def _require(ok, reason="invalid_sample"):
    if not ok:
        raise PpbError(reason)


def _id(n, limit=0xffffffff):
    _require(type(n) is int and 0 < n <= limit)
    return n


def _vec(values, size=3):
    _require(isinstance(values, list) and len(values) == size)
    return np.array([finite_number(v) for v in values])


def _inputs(data, target, hashes):
    _require(type(data["schema"]) is int and data["schema"] == 1 and
             _SHA.fullmatch(data["scenarioSha256"]) and
             re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{6}", data["run"]))
    pins = {}
    for path, digest in data["pins"].items():
        key = path.casefold().replace("\\", "/")
        _require(key not in pins and _SHA.fullmatch(digest))
        pins[key] = digest
    _require(pins.get("skse/plugins/ppb.dll") == _STOCK, "wrong_ppb_build")
    _require(pins.get("meshes/" + target["path"].casefold()) == target["nifSha256"], "wrong_nif")
    # Exclude a matching hash pinned for a different actor skeleton.
    parts = ("meshes/" + target["path"].casefold()).split("/")
    if len(parts) > 2 and parts[-2] == "ppb":
        parts.pop(-2)
    parts[-1] = parts[-1].removesuffix(".nif") + ".hkx"
    _require(target["hkxSha256"] and pins.get("/".join(parts)) == target["hkxSha256"], "wrong_hkx")
    # A matching file supplied under a different name is not enough. In particular,
    # an omitted npcCap file could turn the correct actor into a silent NIF fallback.
    _require(FILES.keys() <= hashes.keys(), "missing_settings")
    wanted = {"skse/plugins/" + name.casefold(): value for name, value in hashes.items()}
    for k, digest in wanted.items():
        if pins.get(k) != digest:
            raise PpbError("different_profile", k.rsplit("/", 1)[-1])
    _require(all(k in wanted for k in pins if k.startswith("skse/plugins/ppb/choices/")), "missing_choices")


def _owners(rows):
    _require(isinstance(rows, list) and 0 < len(rows) <= 4096)
    found = {}
    previous = 0
    for sample in rows:
        seq = _id(sample["sequence"])
        _require(seq > previous, "sample_order")
        previous = seq
        _require(type(sample["build"]) is int and sample["build"] == 20112, "wrong_ppb_build")
        actor = sample["actor"]
        ref = _id(actor["form"])
        base = _id(sample["base"])
        plugin = sample["basePlugin"]
        local = _id(sample["baseLocalId"], 0xffffff)
        _require(isinstance(plugin, str) and 0 < len(plugin) <= 255 and
                 base & (0xfff if base >> 24 == 0xfe else 0xffffff) == local, "base_mismatch")
        if "localId" in actor:
            _require(ref & (0xfff if ref >> 24 == 0xfe else 0xffffff) == _id(actor["localId"]), "wrong_actor")
        record = dict(form=ref, base=base, npc=f"{local:06X}:{plugin}", handle=_id(actor["runtimeHandle"]),
                      epoch=_id(sample["epoch"]), cell=_id(actor["cell"]), race=sample.get("race"),
                      plugin=actor.get("plugin"))
        _require(found.setdefault(ref, record) == record, "actor_changed")
    return found


def _matrix(value):
    # A live HKX rig has already loaded the same Havok library as ragdoll.py.
    from pyn.havok_packfile import quat_to_matrix

    q = _vec(value["xyzw"], 4)
    length = float(np.linalg.norm(q))
    _require(abs(length - 1) < .005, "invalid_pose")
    frame = np.eye(4)
    frame[:3, :3] = quat_to_matrix(*(q / length))
    frame[:3, 3] = _vec(value["translation"])
    return frame


def _pose(rig, row, rule):
    if not rule["enabled"]:
        return DrivePose(rig.ragdoll), None
    drive, animation = row.get("drive"), row.get("animation")
    _require(drive and drive["source"] == "PPB.preDrive" and drive["status"] == "observed",
             "missing_drive")
    window = row["window"]
    # Last completed input only, adjacent to the traversal. No searching
    # neighbouring samples for a better fit.
    _require(_id(drive["frameBefore"]) == drive["frameAfter"] and
             0 <= row["producerFrame"] - drive["frameAfter"] <= 1 and
             0 < drive["startNs"] < drive["endNs"] <= window["startNs"] and
             window["startNs"] - drive["endNs"] <= 100_000_000, "stale_drive")
    stamp = (_id(drive["generation"]), _id(drive["sequence"]))
    if rule["group"] == "Pelvis":
        return DrivePose(rig.ragdoll, nodes=drive["nodes"]), stamp
    _require(animation and animation["status"] == "observed" and
             animation["before"] == animation["after"] == row["producerFrame"] and
             animation["count"] == drive["capacity"] and drive["size"] == 48 and
             drive["type"] == 1 and drive["flags"] == 0 and finite_number(drive["fraction"]) > 0 and
             0 < drive["count"] <= drive["capacity"] <= 1024, "invalid_track")
    actual = {}
    indices = set()
    for name, value in drive["pose"].items():
        i = value["index"]
        _require(type(i) is int and 0 <= i < drive["count"] and i not in indices, "invalid_track")
        indices.add(i)
        bone = animation["bones"][name]
        _require(bone["index"] == i and rig.ragdoll.animation_parents[name] == bone["parent"] and
                 np.max(np.abs(_matrix(bone["reference"]) - rig.ragdoll.animation_pose[name])) <= .001,
                 "reference_mismatch")
        actual[name] = _matrix(value)
    return DrivePose(rig.ragdoll, track=actual), stamp


def _gap(a, b):
    return max(math.dist(a[k], b[k]) for k in ("p1", "p2"))


def _shape(capsule, *, local):
    a, b, r = ("localA", "localB", "localRadius") if local else ("a", "b", "radius")
    radius = finite_number(capsule[r])
    _require(radius > 0)
    return dict(p1=_vec(capsule[a]).tolist(), p2=_vec(capsule[b]).tolist(), radius=radius)


def _draw(local, scale):
    return dict(p1=[x / scale for x in local["p1"]], p2=[x / scale for x in local["p2"]],
                radius=local["radius"] / scale)


def _measure(rig, row, target, subject, *, left):
    bone = subject["bone"]
    slot = SLOTS.index(target["slot"])
    family, index = target["family"], target["index"]
    cell = slot + int(left) * len(SLOTS)
    role = child_role(family, cell, index)
    matches = [c for c in row["capsules"] if c["role"] == role and c["node"] == bone and
               (role is not None or c["index"] == index)]
    _require(len(matches) == 1, "missing_role")
    cap = matches[0]
    _require(all(type(cap[k]) is int for k in ("slot", "index", "bound", "listSize")) and
             cap["slot"] == slot and cap["left"] is left and cap["index"] == index and
             cap["listSize"] == len(rig.bodies[bone].capsules), "wrong_child")
    source = cap.get("worldSource", "PPBT")
    bound = cap["bound"]
    if source == "PPBT":
        _require(index < bound or role is None and index == bound == 0, "wrong_child")
    else:
        _require(source == "Havok" and role is None and "bounds" in cap and
                 cap.get("ppbtFailure") in ("no_reading", "outside_reported_bound"), "wrong_child")
    _require(cap["ok"] is True and cap["membership"] == "cell_world", "unattached")
    scale = finite_number(row["nodes"][bone]["scale"])
    controls = target["controls"]
    rule = motion_rule(family, role, controls)
    pose, stamp = _pose(rig, row, rule)
    prediction = pose.project(subject["configured"], bone=bone, role=role, family=family,
                              controls=controls, scale=scale, body=cap["body"])
    local, world = prediction["local"], prediction["world"]
    seen, observed = _shape(cap, local=True), _shape(cap, local=False)
    errors = dict(local=_gap(local, seen), world=_gap(world, observed),
                  radius=max(abs(local["radius"] - other["radius"]) for other in (seen, observed)),
                  reprojection=_gap(to_world(seen, cap["body"]), observed))
    if "bounds" in cap:
        lo, hi = (_vec(cap["bounds"][k]) for k in ("min", "max"))
        _require(np.all(lo <= hi))
        a, b = world["p1"], world["p2"]
        errors["bounds"] = max(math.dist(np.minimum(a, b) - world["radius"], lo),
                               math.dist(np.maximum(a, b) + world["radius"], hi))
    _require(all(math.isfinite(v) for v in errors.values()))
    return dict(role=role, bone=bone, index=index, uid=_id(cap["uid"]), scale=scale,
                input=prediction["pose"], stamp=stamp, errors=errors,
                withinTolerance=all(x <= LIMITS[key] for key, x in errors.items()), worldSource=source,
                predicted=_draw(local, scale), measured=_draw(seen, scale),
                predictedWorld=world, measuredWorld=observed)


def _match(rig, rows, target, mirror, ref):
    _require(target["configured"] and target["proof"] == "path_and_layout", "unknown_slot")
    if mirror:
        _require(mirror.get("configured") and
                 (mirror.get("source") != "mirror" or mirror["verified"]), "missing_pair")
    # PPBT GetSkeleton reports a path category. Anatomy still requires the
    # verified NIF, actual list dimensions, actor base and role addresses.
    path = target["path"].casefold()
    category = next((k for k in ("werewolf", "khajiit", "draenei") if k in path),
                    "argonian" if "beast" in path else "human")
    skipped = []
    frames = []
    previous = {}
    for row in rows:
        if row["actor"]["form"] != ref:
            continue
        window = row["window"]
        frame = row["producerFrame"]
        _require(type(frame) is int and type(row["step"]) is int and row["step"] >= 0)
        _require(type(row["driven"]) is bool and type(row["ready"]) is bool)
        if not row["driven"] or not row["ready"]:
            detached = row["capsules"] and all(c.get("membership") == "detached" for c in row["capsules"])
            reason = "unattached" if detached else "missing_read"
            skipped.append(dict(step=row["step"], reason=reason))
            continue
        _require(row["skeleton"] == category, "wrong_family")
        if not (window["consistent"] is True and window["traversalComplete"] is True and
                window.get("knockStateStable", True) is True and window.get("frameStable", True) is True and
                type(window["knockState"]) is int and frame > 0 and
                window["frameBefore"] == window["frameAfter"] == frame and frame and
                window["knockStateBefore"] == window["knockStateAfter"] == window["knockState"] and
                0 < window["startNs"] < window["endNs"]):
            skipped.append(dict(step=row["step"], reason="transition"))
            continue
        try:
            selected = [_measure(rig, row, target, target, left=False)]
            if mirror:
                selected.append(_measure(rig, row, target, mirror, left=True))
        except PpbError as error:
            if error.code not in ("missing_drive", "unattached", "stale_drive"):
                raise
            skipped.append(dict(step=row["step"], reason=error.code))
            continue
        for x in selected:
            stamp = x["stamp"]
            if stamp:
                _require(stamp > previous.get((x["bone"], x["index"]), (0, 0)), "duplicate_drive")
                previous[x["bone"], x["index"]] = stamp
        drive = row.get("drive") if selected[0]["stamp"] else None
        _require(not frames or (frame > frames[-1]["frame"] and row["step"] > frames[-1]["step"]),
                 "sample_order")
        frames.append(dict(frame=frame, step=row["step"], knockState=window["knockState"],
                           driveFrame=drive["frameAfter"] if drive else None,
                           series=[x["uid"] for x in selected], sides=selected))
    sides = [s for f in frames for s in f["sides"]]
    keys = set(LIMITS)
    if not any("bounds" in s["errors"] for s in sides):
        keys.remove("bounds")
    _require(all(s["errors"].keys() == keys for s in sides))
    maxima = {key: max((s["errors"][key] for s in sides), default=None) for key in LIMITS if key in keys}
    status = "no_samples" if not frames else (
        "within_tolerance" if all(v <= LIMITS[k] for k, v in maxima.items()) else "mismatch")
    return dict(status=status, frames=frames, skipped=skipped, maxima=maxima,
                limits={key: LIMITS[key] for key in maxima})


def compare(rig, profile, target, data, hashes, *, actor=None, context=None, mirror=None):
    """Reject conflicting files, actors and samples. Report gaps instead of interpolating."""
    try:
        _inputs(data, target, hashes)
        rows = data["observations"]
        owners = _owners(rows)
        report = dict(run=data["run"], actors=list(owners.values()), frame="unscaled-body-local")
        if actor is None:
            refs = [k for k, v in owners.items() if not target["npc"] or
                    v["npc"].casefold() == target["npc"].casefold()]
            if len(refs) != 1:
                return dict(report, status="select_actor")
            actor = refs[0]
        _require(_id(actor) in owners, "wrong_actor")
        observed = owners[actor]
        npc = observed["npc"]
        _require(not target["npc"] or target["npc"].casefold() == npc.casefold(), "base_mismatch")
        if not target["npc"]:
            actual = profile.target(rig, target["bone"], target["index"], **dict(context or {}, npc=npc))
            if actual["source"] != target["source"] or actual["configured"] != target["configured"]:
                return dict(report, status="select_actor")
        match = _match(rig, rows, target, mirror, actor)
        return dict(report, actor=observed, **match)
    except PpbError:
        raise
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError, np.linalg.LinAlgError):
        raise PpbError("invalid_sample") from None
