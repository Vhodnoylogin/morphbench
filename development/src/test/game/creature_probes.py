"""Create private test assets outside the game. Requires the two pinned input skeletons."""
import argparse
import ctypes
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", choices=("se", "vr"))
    parser.add_argument("wolf", type=Path, help="Folder with original skeleton.nif and skeleton.hkx")
    parser.add_argument("werewolf", type=Path, help="Folder with original skeleton.nif and skeleton.hkx")
    parser.add_argument("output", type=Path, help="New offline output folder")
    parser.add_argument("--application", type=Path, default=HERE.parents[1] / "main/application")
    parser.add_argument("--motion", type=Path, help="Pinned CLAW motion scenario to adapt")
    parser.add_argument("--scenario", type=Path, help="Write the adapted scenario separately from Data")
    parser.add_argument("--stock", action="store_true", help="Use the frame provider on stock FSMP")
    parser.add_argument("--browser", type=Path, help="Replay with the original models, Chrome and Node 22+")
    parser.add_argument("--margins", type=float, nargs=2, metavar=("WOLF", "WEREWOLF"), default=(.8, 1.3))
    parser.add_argument("--receiver-radius", type=float, help="Override only the original head and finger radii")
    parser.add_argument("--layout", choices=("coarse", "calibrated", "native", "away", "ground", "fitted", "legacy",
                                             "side", "end", "axes", "shifted", "radius", "swapped", "track", "track-away"),
                        default="calibrated")
    args = parser.parse_args()
    if bool(args.motion) != bool(args.scenario) or (args.stock and not args.motion):
        parser.error("Provide --motion and --scenario together for a new game plan")
    if args.scenario and args.scenario.resolve().is_relative_to(args.output.resolve()):
        parser.error("Keep the scenario outside the deployable assets")
    sys.path[:0] = [str(args.application.resolve()), str(HERE)]
    import morphbench
    if not Path(morphbench.__file__).resolve().is_relative_to(args.application.resolve()):
        parser.error("Unexpected MorphBench installation")

from verify_creatures import (Config, FIXTURES, MorphBench, author, browser_check, capsule_values, digest,
                              load_nifly, open_nif, require)
from morphbench.physics.cbpc import capsule_line
from morphbench.physics.document import parse_document

DATA = json.loads(FIXTURES.read_bytes())
BONES = {"wolf": ("Canine_Head", "Canine_JawBone"),
         "werewolf": ("NPC R Finger11 [RF11]", "NPC R Finger12 [RF12]")}
SHAPES = {"wolf": "WolfREDUCED", "werewolf": "BODY"}
TOPOLOGY = {"wolf": "273a3e6f5b2340f5", "werewolf": "0658068d453348c1"}
# Include all 12 vertices with exclusive RF11 weight. Idle motion in VR can switch
# the nearest pair to 12555 / 9582 even with unchanged XML.
INDICES = {"wolf": [1561, 1546, 1256, 1228],
           "werewolf": [9580, 9582, 12557, 12560, 13974, 15802, 9567, 10045, 10251, 10353,
                        12555, 12567, 13581, 14052, 14276, 16578]}
ROOT = "NPC Root [Root]"
SMP = "SKSE/Plugins/hdtSkinnedMeshConfigs"
COARSE = (-4, -1, -.5, -.3, -.15, 0, .15, .3, .5, 1, 4)
GAPS = {"se": (-2.5, -.25, -.1, 0, .05, .1, .15, .2, .25, .35, 2.5),
        "vr": (-3., -1., -.4, -.2, -.08, 0., .08, .2, .4, 1., 3.)}
# Start poses are specific to the pinned levels. Measure each node again in the game.
ORIGINS = {"se": {"wolf": (-216.62, 28.68, -.9), "werewolf": (-230.29, -122.97, -.31)},
           "vr": {"wolf": (39.76, -362.24, 16.1), "werewolf": (107.19, 2.57, 18)}}

VR_CALIBRATED = {"wolf": (43.12, -352.62, 16.09), "werewolf": (110.671, 13.015, 18.002)}
# Centres for extra player spheres aimed at the real head and finger of the two stationary actors.
TARGETS = {"se": [(26.226, -251.179, 83.111), (167.391, -309.597, 49.042)],
           "vr": [(117.821, 464.04, 75.773), (-20.909, 33.424, 93.311)]}

FITTED = {"se": [(22, -256, 90, 10), (157, -304, 38, 10)],
          "vr": [(116, 473, 64, 10), (-63, 35, 30, 30)]}

# Fixed probes in the player's third-person NPC frame, using only VR B04
# for calibration. The two native receivers move independently in later runs.
VR_TRACK = ((-96, 470, 76), (-102, 477, 64),
            (-34, 22, 94), (-46, 22, 77), (-58, 22, 60), (-69, 21, 42),
            (-67, 14, 32), (-70, -3, 29), (-86, -9, 17))

# Two VR axes, four alternatives per axis. Derived once from the b08 pose.
# In order: third person, first person, world identity, yaw 180 degrees.
AXIS_CENTRES = {
    "wolf": [(132.49, -14.29, 15.35), (125.28, 45.27, 15.52), (-133.41, .08, 17.92), (133.24, -.35, 15.37),
             (14.07, 132.44, 16.72), (-45.48, 125.23, 17.28), (-.3, -133.47, 16.43), (.13, 133.2, 16.86)],
    "werewolf": [(140.79, -15.03, 17.67), (133.13, 48.21, 17.67), (-141.59, .22, 17.67), (141.59, -.23, 17.67),
                 (15.03, 140.79, 17.67), (-48.22, 133.13, 17.67), (-.22, -141.6, 17.67), (.23, 141.59, 17.67)],
}


def scenario(edition, original, layout, stock):
    """Keep the admitted two-actor scene and exit, replace the push with stationary probes."""
    expected = "QASmoke" if edition == "se" else "RealmLorkhan"
    require(original["cell"] == expected and original["requireSaveCustody"] is True, "Wrong test scene")
    old = original["steps"]
    names = [s["name"] for s in old]
    require(len(names) == len(set(names)), "Ambiguous motion steps")
    start = names.index("wolf idle 0")
    end = names.index("werewolf motion 13")
    witness = old[start-1]
    player = "0x00000014"
    refs = {k: f'0x0D{DATA[k]["localId"]:06X}' for k in BONES}
    require(start < end and witness["name"] == "Verify both witnesses"
            and witness["args"]["refs"] == list(refs.values()), "Unexpected actor order")
    nodes = [dict(name=ROOT, ref=ref, firstPerson=False) for ref in [*refs.values(), player]]
    for species, ref in refs.items():
        nodes.extend(dict(name=f"MB{species.title()}{i:02}", ref=ref, firstPerson=False) for i in range(len(COARSE)))
    nodes.append(dict(name="NPC", ref=player, firstPerson=False))
    if edition == "vr":
        nodes.append(dict(name="NPC", ref=player, firstPerson=True))
        if layout == "ground":
            nodes.append(dict(name=ROOT, ref=player, firstPerson=True))
    if layout in ("native", "away", "fitted", "legacy", "axes", "shifted", "track", "track-away"):
        nodes.extend(dict(name=BONES[k][0], ref=ref, firstPerson=False) for k, ref in refs.items())

    def geometry(k, label):
        step = deepcopy(old[names.index(k + " idle 0")])
        step["name"] = k + " geo " + label
        req = step["args"]["request"]
        selection = req["selection"]
        require(req["targetFormId"] == int(refs[k], 16) and selection["name"] == SHAPES[k], "Wrong mesh")
        selection.pop("path", None)  # The test wrapper changes the path. Require a unique, pinned shape.
        selection["indices"] = list(dict.fromkeys(INDICES[k] + selection["indices"]))
        require(len(selection["indices"]) <= 128, "Geometry request too large")
        step["assert"].extend([dict(path="result.geometry.matchCount", equals=1),
                               dict(path="result.geometry.matches.0.name", equals=SHAPES[k]),
                               dict(path="result.geometry.topology.directFNV64", equals=TOPOLOGY[k])])
        return step

    steps = old[:start] + [geometry(k, "0") for k in BONES]
    snapshot = {k: v for k, v in witness.items() if k != "poll"}
    for n in range(5):
        steps.append(dict(snapshot, name=f"Reference nodes {n}",
                          args=dict(witness["args"], refs=[*refs.values(), player], nodes=nodes)))
        if n == 4:
            break
        for engine, ready in (("cbpc", "sinkReady"), ("fsmp", "ready")):
            version = "1.0.1" if stock and engine == "fsmp" else "1.0.0"
            for k, ref in refs.items():
                actor = int(ref, 16)
                steps.append(dict(name=f"{engine} {k} {n}", tool="test-extension", timeout=20,
                                  args=dict(extension="autotest." + engine, version=version, operation="sample",
                                            request=dict(targetFormId=actor)),
                                  **{"assert": [dict(path="result.actor.form", equals=actor),
                                                dict(path=f"result.{engine}.{ready}", equals=True),
                                                dict(path="result.actor.runtimeHandle", min=1)]}))
    steps.extend(geometry(k, "end") for k in reversed(BONES))
    return dict(original, name=f"MorphBench {edition} {layout} boundaries", steps=steps + old[end+1:])


def save_text(file, text):
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("xb") as stream:
        stream.write(text.encode("utf-8"))


def export(config, file, engine, source, select, expected):
    editor = MorphBench(config)
    doc = parse_document(engine, source)
    editor.physics_replace(doc)
    changes = {field["id"]: value for field in doc["fields"] if (value := select(field)) is not None}
    require(len(changes) == expected, "Unexpected field set")
    editor.physics_update(changes)
    save_text(file, editor.physics_export())
    other = MorphBench(config)
    again = parse_document(engine, file.read_text(encoding="utf-8"))
    other.physics_replace(again)
    require(other.physics_export() == editor.physics_export()
            and all(f["value"] == changes[f["id"]] for f in again["fields"] if f["id"] in changes),
            "Physics round trip failed")
    return file, source, changes


def add_ancestor(nif, dll):
    """FSMP looks for NPC. Retain the Canine_ subtree with an identity parent."""
    root, canine = nif.rootNode, nif.nodes["Canine_"]
    require("NPC" not in nif.nodes and canine.parent.id == root.id, "Different wolf hierarchy")

    def children(node):
        buf = (ctypes.c_int * 32)()
        count = dll.getNodeChildren(nif._handle, node.id, len(buf), buf)
        require(0 <= count < len(buf), "Unexpected child count")
        return list(buf[:count])

    def set_children(node, ids):
        dll.setNodeChildren(nif._handle, node.id, (ctypes.c_int * len(ids))(*ids), len(ids))
        require(children(node) == ids, "Failed to attach children")

    original = children(root)
    require(original.count(canine.id) == 1, "Missing Canine_")
    identity = type(canine.transform)()
    parent = nif.add_node("NPC", ctypes.byref(identity), root)
    require(set(children(root)) == set(original + [parent.id]), "Unexpected new hierarchy")
    set_children(root, [parent.id if n == canine.id else n for n in original])
    set_children(parent, [canine.id])


def radius_series(species, edition, scale, swapped):
    """Vary only radius. Keep controls beyond the measured spawn and idle offsets."""
    if edition == "se":
        # At the nominal centre the measured signed gap in QASmoke is about -0.10 GU.
        gaps = (-.20, .080, .090, .094, .098, .100, .102, .106, .110, .120, .30)
    elif species == "wolf":
        # The VR wolf can move over 0.73 GU between otherwise identical starts.
        gaps = (-1.5, -.50, -.30, -.22, -.14, -.08, -.055, -.03, -.005, .05, 1.5)
    else:
        gaps = (-.060, -.018, -.012, -.008, -.004, 0., .004, .008, .012, .018, .060)
    x = round(3.25 / scale + 3.65, 6)
    return [(x, 0., 0., round(3.65 - gap / scale, 6)) for gap in (reversed(gaps) if swapped else gaps)]


def rig(config, species, edition, inputs, temp, target, layout):
    spec = DATA[species]
    require(digest(inputs / "skeleton.hkx") == spec["hkx"][edition], "Different HKX")
    skeleton, planned, _ = author(config, spec, "paired", inputs / "skeleton.nif", temp)
    before = MorphBench(config)
    before.open_skeleton(skeleton)
    lib = load_nifly(config)
    if species == "wolf":
        base = open_nif(lib, skeleton)
        add_ancestor(base, lib.nifly)
        skeleton = temp / "wolf-npc.nif"
        base.filepath = str(skeleton)
        base.save()
    nif = open_nif(lib, skeleton)
    parent = nif.nodes[ROOT]
    local = type(parent.transform)()
    coarse = layout == "coarse"
    gaps = COARSE if coarse else GAPS[edition]
    origin = (VR_CALIBRATED if edition == "vr" and layout not in ("ground", "coarse") else ORIGINS[edition])[species]
    local.translation[:] = origin
    names = [f"MB{species.title()}{i:02d}" for i in range(len(gaps))]
    for name in names:
        nif.add_node(name, ctypes.byref(local), parent)
    target.parent.mkdir(parents=True, exist_ok=True)
    require(not target.exists(), "Destination exists")
    nif.filepath = str(target)
    nif.save()
    editor = MorphBench(config)
    editor.open_skeleton(target)
    if species == "wolf":
        require(editor.rig.parents["Canine_"] == "NPC"
                and np.allclose(editor.rig.node_locals["NPC"], np.eye(4)), "Unexpected wrapper")
    for name in names:
        require(editor.rig.parents[name] == ROOT
                and np.allclose(editor.rig.node_locals[name][:3, 3], origin, rtol=0, atol=.00002),
                "Receiver not attached")
    for key, frame in before.rig.matrices.items():
        require(np.allclose(editor.rig.matrices[key], frame, rtol=0, atol=.00003), "Moved original node")
    actual = capsule_values(editor)
    require(actual.keys() == planned.keys() and all(np.allclose(actual[k], v, rtol=0, atol=.00002)
                                                    for k, v in planned.items()), "Moved Havok shape")
    scale = 1.20 if species == "wolf" else 1.13
    if layout in ("radius", "swapped"):
        return dict(zip(names, radius_series(species, edition, scale, layout == "swapped"), strict=True))
    size, player = (3, 4) if coarse else (3.65, 3.25)
    return {k: (round(player / scale + size + gap / scale, 6), 0., 0., size) for k, gap in zip(names, gaps)}


def template(species, layout):
    a, b = BONES[species]
    # 0.11.0 writes this tag even for vertex shapes. Isolate it from the editable margin.
    old_tag = "\n    <penetration>0.2</penetration>" if layout == "legacy" else ""
    factor = "\n    <margin-multiplier>1</margin-multiplier>" if layout in ("side", "end") else ""

    def shell(i, u, v):
        return f'''  <per-vertex-shape name="{SHAPES[species]}">
    <margin>0.1</margin>{old_tag}
    <shared>private</shared>
    <tag>MB.{species}.{i}</tag>
    <can-collide-with-tag>MB.{species}.{3 - i}</can-collide-with-tag>
    <can-collide-with-bone>{v}</can-collide-with-bone>
    <weight-threshold bone="{u}">0.99999</weight-threshold>
  </per-vertex-shape>'''

    return f'''<?xml version="1.0" encoding="utf-8"?>
<system>
  <bone name="{a}">
    <mass>0</mass>
    <shape type="sphere"><radius>0.25</radius></shape>
    <can-collide-with-bone>{b}</can-collide-with-bone>
  </bone>
  <bone name="{b}">
    <mass>0.1</mass>{factor}
    <inertia x="1" y="1" z="1" />
    <linearDamping>0.7</linearDamping><angularDamping>0.7</angularDamping>
    <gravity-factor>0</gravity-factor><wind-factor>0</wind-factor>
    <centerOfMassTransform>
      <basis x="0" y="0" z="0" w="1"/>
      <origin x="0" y="0" z="0"/>
    </centerOfMassTransform>
    <shape type="sphere"><radius>0.25</radius></shape>
    <can-collide-with-bone>{a}</can-collide-with-bone>
  </bone>
  <generic-constraint bodyA="{a}" bodyB="{b}">
    <frameInB/>
    <linearLowerLimit x="0" y="0" z="0"/>
    <linearUpperLimit x="0" y="0" z="0"/>
    <angularLowerLimit x="0" y="0" z="0"/>
    <angularUpperLimit x="0" y="0" z="0"/>
  </generic-constraint>
{shell(1, a, b)}
{shell(2, b, a)}
</system>
'''


def xml_export(config, file, species, margin, layout):
    require(0 < margin < 10, "Test margin out of range")
    x, y, z = (.025, -.0125, .0375) if layout == "swapped" else (.25, -.125, .375)
    edits = {"radius": .7, "origin.x": x, "origin.y": y, "origin.z": z, "margin": margin}
    if layout in ("side", "end"):
        edits["margin-multiplier"] = .5 if layout == "side" else .1
    export_count = 7 + int("margin-multiplier" in edits)
    return export(config, file, "fsmp", template(species, layout), lambda f: edits.get(f["label"]), export_count)


def cbpc_export(config, output, receivers, edition, layout, receiver_radius):
    source = ROOT if layout == "ground" else "NPC"
    rate = .3 if layout == "coarse" else .6
    probes = [(0., 0., 0., 4. if layout == "coarse" else 3.25)]
    if layout in ("native", "away", "track", "track-away"):
        receivers = {**receivers, **{pair[0]: (.85, -.5, 1.25, 6.) for pair in BONES.values()}}
        if layout in ("track", "track-away"):
            require(edition == "vr", "The native motion track is specific to the VR scene")
            probes.extend((x, y, z + (150 if layout == "track-away" else 0), 14.) for x, y, z in VR_TRACK)
        else:
            probes.extend((x, y, z + (45 if layout == "away" else 0), 7.) for x, y, z in TARGETS[edition])
    elif layout in ("fitted", "legacy", "axes", "shifted"):
        receivers = {**receivers, **{pair[0]: (1.7, -1., 2.5, 9.) for pair in BONES.values()}}
        if layout in ("axes", "shifted"):
            require(edition == "vr", "Axis controls require the VR spawn")
            for species, axes in AXIS_CENTRES.items():
                prefix = "MB" + species.title()
                receivers[prefix + "08"] = receivers[prefix + "00"]
                receivers.update({f"{prefix}{i:02}": (*centre, 3.) for i, centre in enumerate(axes)})
            probes.extend([(160, 0, 20, 4), (0, 160, 20, 4)])
            if layout == "axes":
                probes.extend([(-102, 478, 64, 10), (-75, 3, 30, 30)])
            else:
                probes.extend([(-102, 501, 64, 10), (-125, 3, 30, 30)])
        else:
            probes.extend(FITTED[edition])
    if receiver_radius is not None:
        require(np.isfinite(receiver_radius) and receiver_radius > 0 and all(k in receivers for k, _ in BONES.values()),
                "A radius override requires the two native receivers")
        for name, _ in BONES.values():
            receivers[name] = (*receivers[name][:3], receiver_radius)
    plugins = output / "SKSE/Plugins"
    master = "[Settings]\nTuningMode=0\nMalePhysics=1\n[ConfigMap]\n"
    save_text(plugins / "CBPCMasterConfig.txt", master + "".join(f"{k}=MBIndex\n" for k in receivers))
    params = (HERE / "fixtures/hand-physics/CBPConfig.txt").read_text(encoding="utf-8")
    for key in ("linearX", "linearY", "linearZ", "collisionMultipler"):
        params = params.replace("." + key + " 1", "." + key + " 0")
    save_text(plugins / "CBPConfig.txt", params)
    save_text(plugins / "CBPCPlayerCollisionEventConfig.txt",
              f"[Settings]\nMinimumCollisionDuration={rate}\n[PlayerCollisionEventNodes]\n{source}\n")
    text = "[AffectedNodes]\n" + "\n".join(receivers) + f"\n[ColliderNodes]\n{source}\n"
    values = []
    for name, sphere in receivers.items():
        text += f"[{name}]\n"
        if layout in ("side", "end"):
            x, _, _, radius = sphere
            a, b = ((x, -3, 0), (x, 3, 0)) if layout == "side" else ((x, 0, 0), (x+6, 0, 0))
            line = capsule_line(dict(p1=a, p2=b, radius=radius))
            values.extend(map(float, line.replace("|", ",").replace("&", ",").split(",")))
            text += "-1,1,0,1 & 1,1,0,1 | -1,1,0,1 & 1,1,0,1\n"
        else:
            text += "-1,1,0,1\n"
            values.extend(sphere)
    text += f"[{source}]\n" + "-1,1,0,1\n"*len(probes)
    values.extend(value for probe in probes for value in probe)
    parts = iter(values)
    return export(config, plugins / "CBPCollisionConfig.txt", "cbpc", text, lambda _: next(parts), len(values))


def verify_exports(config, inputs, output, temp, browser, cbpc, systems):
    """Repeat the same edits through the two browser tabs and compare the saved bytes."""
    for species, system in systems.items():
        spec = DATA[species]
        folder = temp / species / "web"
        folder.mkdir()
        bench = MorphBench(config)
        location = inputs[species]
        tri = location / spec["triFile"] if "triFile" in spec else ""
        bench.open(location / spec["filename"], tri, output / spec["folder"] / "skeleton.nif")
        bench.open_ragdoll(location / "skeleton.hkx")
        if tri:
            bench.set_sliders(spec["morphs"], replace=True)
        jobs = {}
        for kind, (target, source, values) in (("cbpc", cbpc), ("fsmp", system)):
            doc = parse_document(kind, source, source_name=target.name)
            bench.physics_replace(doc)
            warnings = [w["message"] for w in doc["warnings"] if w["code"] == "vertex_penetration"]
            jobs[kind] = dict(name=target.name, values=values, text=target.read_bytes().decode("utf-8"),
                              warnings=warnings)
        result = browser_check(bench, browser, folder, {}, edits=jobs)
        require(set(result["edits"]) == {"cbpc", "fsmp"}, "Missing browser export")
        print(species, result["edits"])


def generate(edition, inputs, output, margins, temp, layout="calibrated", browser=None, receiver_radius=None):
    output.mkdir()
    config = Config(temp / "settings.json")
    config.set("collidersFollowParts", False)
    mapping, receivers, systems = [], {}, {}
    for species, margin in zip(BONES, margins, strict=True):
        folder = temp / species
        folder.mkdir()
        spec = DATA[species]
        target = output / spec["folder"] / "skeleton.nif"
        receivers.update(rig(config, species, edition, inputs[species], folder, target, layout))
        xml = f"{SMP}/MorphBench/MB{species}.xml"
        systems[species] = xml_export(config, output / xml, species, margin, layout)
        for name in dict.fromkeys((SHAPES[species], spec["shape"])):
            mapping.append(f'  <map shape="{name}" file="{xml}"/>')
    save_text(output / SMP / "defaultBBPs.xml", "<default-bbps>\n" + "\n".join(mapping) + "\n</default-bbps>\n")
    contacts = cbpc_export(config, output, receivers, edition, layout, receiver_radius)
    if browser:
        verify_exports(config, inputs, output, temp, browser, contacts, systems)


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        generate(args.edition, {"wolf": args.wolf, "werewolf": args.werewolf}, args.output, args.margins,
                 Path(temp), args.layout, args.browser, args.receiver_radius)
    if args.motion:
        plan = scenario(args.edition, json.loads(args.motion.read_bytes()), args.layout, args.stock)
        save_text(args.scenario, json.dumps(plan, indent=2) + "\n")
    for file in sorted(args.output.rglob("*")):
        if file.is_file():
            print(digest(file), file.relative_to(args.output))
