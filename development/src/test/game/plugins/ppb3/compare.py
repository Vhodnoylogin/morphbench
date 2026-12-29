"""Validate a PPB 3 adult fixture against saved MorphBench inputs, with no game access."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenario import MIRROR_PLUGIN, PLUGIN
from variants import EXTRA, MIRROR, MIRROR_NIF, SKELETON

from morphbench import Config, MorphBench
from morphbench.physics.havok.ppb import NODES
from morphbench.physics.havok.ppb_motion import DrivePose
from morphbench.physics.havok.ppb_workbench import FILES

BASES = {0x900: 0x806, 0x901: 0x807}
CASES = {"sculpt", "control", "nif", "follow", "rigid", "stock", "mirror", "mirror-stock", "mirror-off",
         "extended", "extended-off", "extended-full"}
TARGETS = (("Fore", 0), ("Com", 0), ("Com", 1), ("Thigh", 0))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def expected(variant, base, slot):
    if variant.startswith("extended") and slot != "Fore" and base == 0x807:
        return "npc"
    if variant in ("mirror", "mirror-off") and base == 0x807:
        return "npc"
    if slot == "Fore" and variant in ("sculpt", "control"):
        return "npc" if base == 0x807 else "global" if variant == "sculpt" else "nif"
    if slot in ("Com", "Thigh") and variant in ("follow", "rigid") and base == 0x807:
        return "npc"
    return "nif"


def inputs(roots, *, mirror=False):
    def winner(relative):
        return next(x / relative for x in reversed(roots) if (x / relative).is_file())

    folder = Path("SKSE/Plugins")
    files = {name: winner(folder / name).read_bytes().decode("utf8") for name in FILES}
    for directory in roots:
        for path in (directory / folder / "PPB/Choices").glob("*.ini"):
            files[path.name] = path.read_bytes().decode("utf8")
    return winner(MIRROR_NIF if mirror else SKELETON), files


def travel(frames, key):
    """Do not concatenate two different physical bodies' trajectories."""
    start, distances, prior = {}, [], None
    for frame in frames:
        if frame["series"] != prior:
            prior = frame["series"]
            start = {}
        for side in frame["sides"]:
            shape = side[key]
            for end in ("p1", "p2"):
                origin = start.setdefault((side["bone"], side["index"], end), shape[end])
                distances.append(math.dist(shape[end], origin))
    return max(distances)


def alternative_errors(bench, rows, frames, target, *, mirror):
    """Hold the observed pose fixed and measure the error of alternative drive rules."""
    results = {}
    cfg = target["configured"]

    def record(name, got, expected):
        gap = max(math.dist(got[end], expected[end]) for end in ("p1", "p2"))
        results[name] = max(gap, results.get(name, 0.))

    for frame in frames:
        first = frame["sides"][0]
        if mirror:
            left = frame["sides"][1]
            scale = left["scale"]
            simple = {end: [-scale * cfg[end][0], scale * cfg[end][1], scale * cfg[end][2]]
                      for end in ("p1", "p2")}
            actual = {end: [scale * v for v in left["measured"][end]] for end in ("p1", "p2")}
            record("x_only", simple, actual)
        else:
            row = rows[frame["step"]]
            drive = row["drive"]
            scale = first["scale"]
            actual = {end: [scale * v for v in first["measured"][end]] for end in ("p1", "p2")}
            pose = DrivePose(bench.rig.ragdoll, nodes=drive["nodes"])
            for mode in (0, 1, 2):
                if mode == target["controls"]["pelvisFollow"]:
                    continue
                expected = pose.project(cfg, family=target["family"], role=target["role"],
                                        bone=target["bone"], controls={"pelvisFollow": mode}, scale=scale)
                record("pelvisFollow_" + str(mode), expected["local"], actual)
    return results


def verify(bench, data, files, variant):
    require(variant in CASES, "Unknown case")
    mirror = variant.startswith("mirror")
    plugin = MIRROR_PLUGIN if mirror else PLUGIN
    family = "legacy_werewolf" if mirror else "human_F"
    targets = [(slot, index) for slot, index, *_ in MIRROR] if mirror else TARGETS
    if variant.startswith("extended"):
        targets += tuple((slot, index) for slot, index, *_ in EXTRA)
    rigid = variant in ("rigid", "extended-off")
    context = {"sex": "M", "race": "WerewolfBeastRace"} if mirror else {"sex": "F"}
    result = dict(run=data["run"], variant=variant, scenarioSha256=data["scenarioSha256"],
                  pins={k: v for k, v in data["pins"].items() if "ppb" in k.lower() or
                        k.lower().endswith((".hkx", plugin.lower()))},
                  counts={}, maxima={}, localTravel={}, worldTravel={}, measurements=0, sources={})
    owners = {}
    result["alternateErrors"] = {}
    rows = {r["step"]: r for r in data["observations"]}
    require(len(rows) == len(data["observations"]), "Duplicate sample step")
    for row in data["observations"]:
        actor = row["actor"]
        ref = actor["localId"]
        require(ref in BASES and actor["plugin"] == row["basePlugin"] == plugin and
                row["baseLocalId"] == BASES[ref] and actor["form"] & 0xffffff == ref and
                row["base"] == ((actor["form"] & 0xff000000) | BASES[ref]) and
                owners.setdefault(ref, actor["form"]) == actor["form"], "Unexpected actor or base")
        if mirror:
            require(row["race"] == 0xCDD84, "Wrong werewolf race")
    require(len(owners) == 2, "Missing reference")
    for ref, runtime in sorted(owners.items()):
        base = BASES[ref]
        groups = []
        for slot, index in targets:
            bone = "NPC R Foot [Lft ]" if mirror and slot == "Foot" else NODES[slot]
            plan = bench.ppb_plan(bone=bone, index=index, files=files, actor=runtime,
                                  context=dict(context, npc=f"{base:06X}:{plugin}"),
                                  observations=data)
            target, sample = plan["target"], plan["samples"]
            require(target["family"] == family and target["source"] == expected(variant, base, slot),
                    f"Unexpected PPB writer at {ref:x} / {slot} / {index}")
            if variant.startswith("extended"):
                mode = {"extended-off": 0, "extended-full": 1, "extended": 2}[variant]
                require(target["controls"]["pelvisFollow"] == mode, "Unexpected pelvis mode")
            if mirror:
                require(plan["mirror"]["mode"] == "hkx" and target["role"] is None and
                        target["npcAddress"] == str(index), "Expected a numeric HKX pair")
                expected_left = "mirror" if variant == "mirror" and base == 0x807 else "nif"
                require(plan["mirror"]["source"] == expected_left and
                        (target["controls"]["capMirrorL"] > .5) == (variant != "mirror-off"),
                        "Unexpected left-side writer")
            require(bool(plan["rule"]["enabled"]) == (not mirror and slot != "Fore" and not rigid),
                    f"Unexpected follow switch at {ref:x} / {slot}")
            require(sample["status"] == "within_tolerance", f"{ref:x} / {slot} / {index} {sample.get('maxima', sample['status'])}")
            frames = sample["frames"]
            if mirror or variant.startswith("extended"):
                require("bounds" in sample["maxima"], "Missing native world limits")
            require(len(frames) >= 5 and {f["knockState"] for f in frames} & {1, 5, 6},
                    f"Insufficient motion at {ref:x}")
            require(all(skip["reason"] == "unattached" for skip in sample["skipped"]), "Missing drive or transition")
            groups.append([(f["step"], f["frame"]) for f in frames])
            tag = f"{ref:x}/" + (target["role"] or f"{slot}/{index}")
            if (mirror and expected_left == "mirror") or (slot == "Com" and not rigid):
                result["alternateErrors"][tag] = alternative_errors(bench, rows, frames, target, mirror=mirror)
            for f in frames:
                for side in f["sides"]:
                    source = side["worldSource"]
                    result["sources"][source] = 1 + result["sources"].get(source, 0)
                    result["measurements"] += 1
            result["limits"] = sample["limits"]
            for key, value in sample["maxima"].items():
                result["maxima"][key] = max(result["maxima"].get(key, 0), value)
            local = result["localTravel"][tag] = travel(frames, "measured")
            world = result["worldTravel"][tag] = travel(frames, "measuredWorld")
            require(world > 1, f"Stationary body {tag}")
            if mirror or slot == "Fore" or rigid:
                require(local < .0001, f"Unexpected local motion at {tag}")
            elif slot not in ("Com", "Fore"):
                require(local > .01, f"BodyFollow not exercised at {tag}")
        require(all(group == groups[0] for group in groups), "Different sample sets")
        result["counts"][f"{ref:x}"] = dict(attached=len(groups[0]), skipped=len(sample["skipped"]))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=sorted(CASES))
    parser.add_argument("observations", type=Path)
    parser.add_argument("hkx", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("roots", type=Path, nargs="+", help="Loose input roots, lowest priority first")
    args = parser.parse_args()
    bench = MorphBench(Config(args.config))
    skeleton, texts = inputs(args.roots, mirror=args.variant.startswith("mirror"))
    bench.open_skeleton(skeleton)
    bench.open_ragdoll(args.hkx)
    data = json.loads(args.observations.read_text("utf8"))
    print(json.dumps(verify(bench, data, texts, args.variant), indent=2, allow_nan=False))
