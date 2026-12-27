"""Generate the two-actor Skyrim Autotest plan. This module never starts the game."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

PLUGIN = "test_MorphbenchHumanColliders.esp"
ACTORS = (0x900, 0x901)
HANDS = ("NPC R Hand [RHnd]", "NPC L Hand [LHnd]")
THIGH = "NPC L Thigh [LThg]"
NODES = [*HANDS, "NPC R Finger12 [RF12]", "NPC R Finger11 [RF11]", "NPC R Finger22 [RF22]",
         "NPC L Finger12 [LF12]", "NPC L Finger11 [LF11]", "NPC L Finger22 [LF22]",
         THIGH, "NPC R Thigh [RThg]", "NPC Pelvis [Pelv]", "NPC R Forearm [RLar]", "NPC L Forearm [LLar]"]
REALM = "0x0A01A5C6"
# Papyrus MoveTo expects Float values. Integers can return called=true without moving an ACHR.
OFFSETS = ((-110.0, 130.0, 0.0), (110.0, 130.0, 0.0))

# Exact 3BA selection used for the moving hand controls. The verifier also
# checks the NIF hash, vertex identities, raw weights and bone indices.
PASS_VERTICES = (
    8, 294, 295, 296, 297, 298, 299, 300, 301, 302, 303, 304, 305, 306, 307, 308, 309, 311, 312,
    313, 315, 374, 382, 389, 441, 454, 687, 693, 1018, 1033, 1323, 1324, 1326, 1327, 1328, 1330,
    1331, 1332, 1333, 1334, 1380, 1381, 1382, 1384, 1385, 1388, 1410, 1411, 1413, 1415, 1416,
    1417, 1486, 1488, 1490, 1491, 1576, 1577, 1579, 1582, 1585, 1589, 1599, 1601, 1614, 1615,
    1616, 1617, 1618, 1619, 1742, 1748, 1763, 1765, 1766, 1767, 1962, 1967, 2144, 2153, 2211,
    2219, 2245, 2252, 2634, 2638, 2776, 2781, 3185, 3193, 3227, 3231, 3813, 3814, 4106, 4110,
    4136, 4146, 4319, 4326, 4420, 4435, 4439, 4446
)
PASS_NODES = (
    "NPC Spine2 [Spn2]", "CME Spine2 [Spn2]", "CME L Shoulder",
    "NPC L Clavicle [LClv]", "CME L Clavicle [LClv]", "NPC L UpperArm [LUar]",
    "CME L UpperArm [LUar]", "NPC L Forearm [LLar]", "CME L Forearm [LLar]",
    "NPC L Hand [LHnd]", "CME R Shoulder", "NPC R Clavicle [RClv]",
    "CME R Clavicle [RClv]", "NPC R UpperArm [RUar]", "CME R UpperArm [RUar]",
    "NPC R Forearm [RLar]", "CME R Forearm [RLar]", "NPC R Hand [RHnd]",
)
# Player-relative X, Y, Z in the two test cells. Move the actors and their
# position checks together. Never swap actor IDs, bones or stimuli.
PASS_OFFSETS = {
    "se": ((-270.0, 25.0, 0.0), (-270.0, -135.0, 0.0)),
    "vr": ((-12.0, -140.0, 0.0), (115.0, 10.0, 0.0)),
}


def plan(edition, *, engines=True, player_only=False, pose_window=False, geometry_pass=False, swap=False):
    vr = edition == "vr"
    if swap and not (geometry_pass and vr):
        raise ValueError("Swapping is defined for the VR hand pass only")
    if geometry_pass and player_only:
        raise ValueError("The geometry pass requires both hand rigs")
    if geometry_pass:
        engines = False
    offsets = PASS_OFFSETS[edition] if geometry_pass else OFFSETS
    if swap:
        offsets = offsets[::-1]
    origin = (5578.38, -17423.75, 4506.60) if vr else (-363.27, 2035.24, 6976.35)
    tolerance = 70 if vr and geometry_pass else 90
    cell = "RealmLorkhan" if vr else "QASmoke"
    # Pinned full plugins only. Stop at lookup if the load order changed.
    refs = [f"0x{(0x0B if vr else 0x0D):02X}{local:06X}" for local in ACTORS]
    steps = []

    def add(name, tool, args, **expected):
        step = dict(name=name, tool=tool, args=args, timeout=10)
        if expected:
            step["assert"] = [dict(path=k, equals=v) for k, v in expected.items()]
        else:
            step["observe"] = True
        steps.append(step)
        return step

    def call(name, func, args, *, target=None, timeout=3500, **expected):
        request = dict(action="call", script="ObjectReference" if target else "Game",
                       function=func, args=args, timeoutMs=timeout)
        if target:
            request["self"] = {"form": target}
        add(name, "papyrus", request, called=True, **expected)

    def sample(label, ref, repeats=0):
        number = int(ref, 16)
        expected = {"result.actor.form": number, "result.truncated": False}
        if number != 20:
            expected.update({"result.actor.plugin": PLUGIN, "result.actor.localId": number & 0xffffff})
        request = dict(targetFormId=number)
        provider, version = "autotest.havok", "1.1.0" if pose_window else "1.0.0"
        if geometry_pass:
            provider, version = "autotest.geometry-pass", "1.0.3"
            request["selection"] = dict(includeHavok=True)
            if number != 20:
                request["selection"].update(contains="(00000D6C)", indices=list(PASS_VERTICES),
                                            nodes=list(PASS_NODES), topology=True)
        name = f"Native {label} {number:#x}"
        for i in range(repeats + 1):
            args = dict(extension=provider, version=version, operation="sample", request=deepcopy(request))
            step = add(name if i == repeats else f"Pass {i} {name}", "test-extension", args, **expected)
            step["timeout"] = 20

    def probe(engine, ref, label):
        ready = "sinkReady" if engine == "cbpc" else "ready"
        number = int(ref, 16)
        step = add(f"{engine} {label} {number:#x}", "test-extension",
                   dict(extension="autotest." + engine, version="1.0.0", operation="sample",
                        request={"targetFormId": number}),
                   **{"result.actor.form": number, f"result.{engine}.{ready}": True})
        step["assert"].append(dict(path="result.actor.runtimeHandle", min=1))
        step["timeout"] = 20

    def pose(label, targets=(), *, repeats=0, **expected):
        nodes = [dict(name=n, ref=r, firstPerson=False) for r in refs for n in NODES]
        step = add(label, "inspect", dict(kind="world_observer", action="snapshot", refs=refs,
                                         nodes=nodes, timeoutMs=2600), **expected)
        for ref in targets:
            sample(label, ref, repeats)
        return step

    checks = {"playerLoaded": True, "cell.editorId": cell}
    if vr:
        checks["cell.formId"] = REALM
    add("Player and requested cell ready", "inspect", {"kind": "scene"}, **checks)
    if vr:
        add("Check the tracked HMD and both hands", "input", dict(device="vrTrackedSet", action="observe"),
            **{f"frame.{device}.valid": True for device in ("hmd", "left", "right")})
    add("Observer supported domains", "inspect", dict(kind="world_observer", action="capabilities"))
    sample("Observer supported domains", "0x14")
    if not vr:
        call("View hands in the world", "ForceThirdPerson", [], timeout=6000)
    startup = dict(startMode="new-game", requireSaveCustody=True) if vr else {}
    scenario = dict(schemaVersion=1, name=f"MorphBench | {edition} | hands", cell=cell, steps=steps, **startup)

    def inspect_player():
        for n in range(4):
            for engine in ("cbpc", "fsmp"):
                probe(engine, "0x14", f"player {n}")

    if player_only:
        inspect_player()
        return scenario
    for local, ref in zip(ACTORS, refs):
        call(f"Resolve {local:06X}", "GetFormFromFile", [local, PLUGIN], **{"returned.formId": ref})
    # No player transition in VR. These are persistent ACHR references, never NPC bases.
    if vr or geometry_pass:
        for ref, offset in zip(refs, offsets):
            call("Move fixture " + ref, "MoveTo", [{"form": "0x14"}, *offset, False], target=ref)
    checks = {f"refs.{i}.loaded3D": True for i in range(2)}
    for i, ref in enumerate(refs):
        for key, value in [("identity.form", ref), ("identity.sourcePlugin", PLUGIN),
                           ("cellForm", REALM if vr else "0x00032AE7"),
                           ("baseForm", f"{ref[:4]}00080{6+i}"), ("disabled", False), ("deleted", False)]:
            checks[f"refs.{i}.{key}"] = value
    checks.update({f"nodes.{i}.status": "available" for i in range(len(NODES)*2)})
    first = pose("Both hand rigs loaded", refs, **checks)
    first.update(poll=True, timeout=30)
    for i, offset in enumerate(offsets):
        first["assert"].append(dict(path=f"refs.{i}.identity.runtimeHandle", min=1))
        if vr or geometry_pass:
            for j, base in enumerate(origin):
                path = f"refs.{i}.position.{j}"
                first["assert"].extend([dict(path=path, min=base+offset[j]-tolerance),
                                        dict(path=path, max=base+offset[j]+tolerance)])
    if engines:
        inspect_player()
    for i in range(3):
        pose(f"Pre stimulus {i}", refs if i == 2 else ())
    for i, (local, ref) in enumerate(zip(ACTORS, refs)):
        label = f"{local:X}" if vr else str(i)
        actor = dict(plugin=PLUGIN, localId=f"{local:06X}")

        def observe(name, observation, **fields):
            add(f"{name} {label}", "platform", dict(operation="world.read",
                request=dict(observation=observation, actor=actor, **fields)))

        if engines:
            for n in range(3):
                probe("fsmp", ref, f"before {n}")
        if vr:
            observe("Confirm identity and bones", "actor.skeleton_physics", nodeNames=NODES,
                    perspective="third-person")
            add("Controlled push " + label, "platform", dict(operation="object.perform",
                request=dict(action="push_fixture_actor", source="player", target=actor, strength=2.5)))
        else:
            call("Push disposable witness " + label, "PushActorAway", [{"form": ref}, 2.5],
                 target="0x00000014", timeout=4000)
        for n in range(8 if vr else 7):
            # Retrieve the preceding lighting pass during the first moving sample.
            pose(f"Motion {label} sample {n}", [ref] if n % 2 == 0 else (),
                 repeats=4 if geometry_pass and n == 0 else 0)
            # The bodies are detached before the push. Arm exactly once after activation.
            if vr and not geometry_pass and n == 0:
                observe("Open bounded capture", "actor.contact_capture", afterSequence=0,
                        maximumSamples=256, captureWindowSeconds=.55)
            if vr and not geometry_pass and n == 2:
                observe("Inspect callbacks", "actor.contacts", afterSequence=0, maximumSamples=256)
        if engines:
            for n in range(2):
                probe("fsmp", ref, f"after {n}")
    return scenario


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", choices=("se", "vr"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--pose-window", action="store_true", help="Read actor state with Havok 1.1.0")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--havok-only", action="store_true")
    variant.add_argument("--player-only", action="store_true")
    variant.add_argument("--geometry-pass", action="store_true", help="Moving hand scene with Geometry Pass 1.0.3")
    parser.add_argument("--swap", action="store_true", help="Exchange the two VR test positions and their checks")
    args = parser.parse_args()
    if args.swap and (args.edition != "vr" or not args.geometry_pass):
        parser.error("--swap requires vr --geometry-pass")
    if args.pose_window and args.geometry_pass:
        parser.error("Geometry Pass already supplies the pose window")
    scenario = plan(args.edition, engines=not args.havok_only, player_only=args.player_only,
                    pose_window=args.pose_window, geometry_pass=args.geometry_pass, swap=args.swap)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(scenario, output, indent=2)
        output.write("\n")
