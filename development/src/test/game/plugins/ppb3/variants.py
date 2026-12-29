"""Regenerate the adult-witness changes. Never write into a game or MO2 profile."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "main/application"))

from morphbench.config import Config
from morphbench.physics.havok import ColliderSet
from morphbench.physics.havok.ppb import NODES, parse_document
from morphbench.physics.havok.ppb_target import PpbProfile, unique_bone

SKELETON = Path("meshes/actors/character/character assets female/PPB/skeleton_female.nif")
BASE = "000807:test_MorphbenchHumanColliders.esp"
MIRROR_NIF = Path("meshes/actors/werewolfbeast/character assets/PPB/skeleton.nif")
MIRROR_BASE = "000807:test_MorphbenchPpbMirror.esp"
MIRROR = [
    ("Foot", 0, [.65, -.45, 1.1], [.4, .5, .83], .55),
    ("Foot", 1, [-.74, .45, -1.], [.4, -.45, -.7], -.43),
    ("Upper", 0, [.8, -.4, .61], [.49, -.38, 1.35], .54),
]
FOREARM = ("Fore", 0, [.7, -.4, .35], [.9, -.2, .55], .5)
PERSONAL = ("Fore", 0, [-.65, .45, -.2], [-.45, .35, -.65], -.45)
FOLLOW = [
    ("Com", 0, [.5, -.42, -.62], [.25, .35, .52], .55),
    ("Com", 1, [-.35, .31, .15], [.6, -.55, -.72], -.32),
    ("Thigh", 0, [.47, -.23, .38], [.62, -.73, -.2], .44),
]
EXTRA = [
    ("Upper", 0, [.7, -.53, .48], [-.45, .42, .47], .44),
    ("Spine0", 0, [.32, .69, .25], [-.75, .38, -.65], -.49),
    ("Spine2", 9, [.62, -.35, .64], [-.49, .63, -.48], .62),
    ("Com", 20, [-.4, .56, .34], [.4, .53, -.25], .3),
]


def change(rig, item):
    slot, index, da, db, dr = item
    bone = unique_bone(rig.bodies, NODES[slot])
    original = rig.bodies[bone]._original_capsules[index]
    rig.set_capsule(bone, index, dict(p1=(original.p1 + da).tolist(), p2=(original.p2 + db).tolist(),
                                      radius=original.radius + dr))
    return bone, index


def save(root, relative, data):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as out:
        out.write(data.encode("utf8"))


def generate(ppb_root, hkx, cfg, destination, *, mirror=False):
    if destination.exists():
        raise FileExistsError(destination)
    folder = Path("SKSE/Plugins")
    raw = ppb_root / folder
    inputs = {k: (raw / f).read_bytes().decode("utf8") for k, f in (
        ("tuning", "PPB_tuning.txt"), ("skeletons", "PPB_skeletons.txt"),
        ("assignments", "PPB_Skeletons_Added_Race.ini"), ("settings", "PPB_Settings.ini"))}
    rig = ColliderSet.from_nif(ppb_root / (MIRROR_NIF if mirror else SKELETON), cfg, hkx=hkx)
    profile = PpbProfile(**inputs)
    if mirror:
        for item in MIRROR:
            result = profile.export(rig, *change(rig, item), scope="npc", npc=MIRROR_BASE,
                                    sex="M", race="WerewolfBeastRace")
            if result["after"]["family"] != "legacy_werewolf":
                raise ValueError("Expected the PPB 3 werewolf fixture")
            inputs["skeletons"] = result["files"]["PPB_skeletons.txt"]
            profile = PpbProfile(**inputs)
        save(destination / "mirror", folder / "PPB_skeletons.txt", inputs["skeletons"])
        if "capMirrorL" in parse_document(inputs["tuning"])["controls"]:
            raise ValueError("Expected stock mirror settings")
        disabled = inputs["tuning"].rstrip("\r\n") + "\r\ncapMirrorL 0\r\n"
        save(destination / "mirror-off", folder / "PPB_tuning.txt", disabled)
        return
    first = profile.export(rig, *change(rig, FOREARM), scope="globalTuning", activate=True)
    if not first["before"]["activationRequired"] or first["after"]["family"] != "human_F":
        raise ValueError("Expected a stock, inactive human_F profile")
    tuning = first["files"]["PPB_tuning.txt"]
    for mode in ("sculpt", "control"):
        p = PpbProfile(**dict(inputs, tuning=tuning, skeletons=(
            first["files"]["PPB_skeletons.txt"] if mode == "sculpt" else inputs["skeletons"])))
        result = p.export(rig, *change(rig, PERSONAL), scope="npc", npc=BASE)
        save(destination / mode, folder / "PPB_tuning.txt", tuning)
        save(destination / mode, folder / "PPB_skeletons.txt", result["files"]["PPB_skeletons.txt"])

    for case, changes in (("follow", FOLLOW), ("extended", EXTRA)):
        for item in changes:
            result = profile.export(rig, *change(rig, item), scope="npc", npc=BASE)
            inputs["skeletons"] = result["files"]["PPB_skeletons.txt"]
            profile = PpbProfile(**inputs)
        save(destination / case, folder / "PPB_skeletons.txt", inputs["skeletons"])

    # The same npcCap inputs, but remove the follow contribution. This
    # separates the local rest edit from the motion of the attached body.
    controls = parse_document(inputs["tuning"])["controls"]
    keys = ("pelvisFollow", "bodyFollowThighTop", "bodyFollowWaist", "bodyFollowShoulder")
    if profile.ambiguous or any(k in controls for k in keys):
        raise ValueError("Expected stock follow settings")
    prefix = inputs["tuning"].rstrip("\r\n") + "\r\n"
    full = prefix + "pelvisFollow 1\r\n"
    if PpbProfile(tuning=full).controls["pelvisFollow"] != 1:
        raise ValueError("Unresolved full pelvis control")
    save(destination / "extended-full", folder / "PPB_tuning.txt", full)
    control = prefix + "pelvisFollow 0\r\nbodyFollowThighTop 0\r\n"
    check = PpbProfile(tuning=control)
    if check.ambiguous or check.controls["bodyFollowThighTop"] or check.controls["pelvisFollow"]:
        raise ValueError("Unresolved negative control")
    save(destination / "rigid", folder / "PPB_tuning.txt", control)
    control += "bodyFollowWaist 0\r\nbodyFollowShoulder 0\r\n"
    if any(PpbProfile(tuning=control).controls[key] for key in keys):
        raise ValueError("Unresolved extended control")
    save(destination / "extended-off", folder / "PPB_tuning.txt", control)

    # Start from a fresh file for the independent NIF-only case.
    rig = ColliderSet.from_nif(ppb_root / SKELETON, cfg, hkx=hkx)
    for item in (FOREARM, *FOLLOW):
        change(rig, item)
    path = destination / "nif" / SKELETON
    path.parent.mkdir(parents=True)
    rig.save_as(path, cfg)
    other = ColliderSet.from_nif(path, cfg, hkx=hkx)
    if set(other.bodies) != set(rig.bodies):
        raise ValueError("Changed body set")
    for name, before in rig.bodies.items():
        after = other.bodies[name]
        if (before.shape_kind, before.shape_children) != (after.shape_kind, after.shape_children):
            raise ValueError("Changed shape layout")
        for a, b in zip(before.capsules, after.capsules, strict=True):
            if a.block != b.block or max(abs(float(x) - float(y)) for x, y in zip(
                    [*a.p1, *a.p2, a.radius], [*b.p1, *b.p2, b.radius])) > .00001:
                raise ValueError(f"NIF round trip failed at {name} / {a.index}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("ppb_root", "hkx", "config", "destination"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--mirror", action="store_true")
    args = parser.parse_args()
    generate(args.ppb_root, args.hkx, Config(args.config), args.destination, mirror=args.mirror)
