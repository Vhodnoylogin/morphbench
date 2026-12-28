"""Compare a MorphBench export with the same reference actors in a completed Autotest run."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import numpy as np

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", choices=("se", "vr"))
    parser.add_argument("receipt", type=Path)
    parser.add_argument("export", type=Path, help="Private assets produced by creature_probes.py")
    parser.add_argument("wolf", type=Path, help="Original model directory")
    parser.add_argument("werewolf", type=Path, help="Original model directory")
    parser.add_argument("--browser", type=Path, help="Check measured contact anchors in a private Chromium")
    parser.add_argument("--application", type=Path, default=HERE.parents[1] / "main/application")
    args = parser.parse_args()
    sys.path[:0] = [str(args.application.resolve()), str(HERE)]
    import morphbench
    if not Path(morphbench.__file__).resolve().is_relative_to(args.application.resolve()):
        parser.error("Unexpected MorphBench installation")

from creature_probes import BONES, DATA, ROOT, SHAPES, SMP, TOPOLOGY, Config, MorphBench, digest, parse_document
from engines import body_key, cbpc, fsmp_steps, require, rigid_rotation
from verify_creature_fsmp import frame_view, verify_joint
from verify_creatures import PLUGIN, browser_check, source_vertices, verified_run
from verify_motion import capsule_samples, check_stream, checked_palette, skin_weights, topology

CELLS = {"se": 0x32AE7, "vr": 0x0A01A5C6}


def measured(steps, species, edition):
    local = DATA[species]["localId"]
    form = 0x0D000000 + local
    reads = {"geometry": [], "cbpc": [], "fsmp": []}
    identity = None
    for row in steps:
        data = row.get("result")
        if not isinstance(data, dict) or data.get("actor", {}).get("form") != form:
            continue
        actor = data["actor"]
        require(data["ok"] and actor["plugin"] == PLUGIN and actor["localId"] == local
                and actor["runtimeHandle"] > 0 and actor["cell"] == CELLS[edition]
                and identity in (None, actor), "Wrong or stale actor")
        identity = actor
        for key, group in reads.items():
            if key not in data:
                continue
            sample = data["sample"]
            require(sample["clock"] == "steady_clock" and sample["lifecycleEpoch"] > 0
                    and (not group or (sample["lifecycleEpoch"] == group[-1]["sample"]["lifecycleEpoch"]
                                       and sample["producerMonotonicNs"] > group[-1]["sample"]["producerMonotonicNs"])),
                    "Reused sample or changed world")
            group.append(data)
    require(len(reads["geometry"]) == 2 and len(reads["cbpc"]) == len(reads["fsmp"]) == 4,
            "Incomplete two-actor boundary scenario")
    start, end = [r["sample"]["producerMonotonicNs"] for r in reads["geometry"]]
    require(all(start < sample["sample"]["producerMonotonicNs"] < end
                for stream in ("cbpc", "fsmp") for sample in reads[stream]), "Physics outside mesh checks")
    for data in reads["geometry"]:
        geom = data["geometry"]
        require(geom["matchCount"] == 1 and geom["matches"][0]["name"] == SHAPES[species]
                and geom["topology"]["directFNV64"] == TOPOLOGY[species], "Unexpected shape")
    return reads


def bullet_step(body, dt):
    """First interpolation before solving. Restrict to the small angular steps of these fixtures."""
    pre = body["pre"]
    rotation = rigid_rotation(pre["rotation"])

    def displacement(kind):
        damping = (1 - body[kind + "Damping"]) ** dt if body["mass"] else 1.
        return np.asarray(pre[kind + "Velocity"]) * (dt * damping)

    omega = displacement("angular")
    angle = np.linalg.norm(omega)
    require(0 < dt <= 1/60 and angle < np.pi/4, "Outside the tested integration range")
    x, y, z = omega
    skew = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
    spin = np.eye(3) + skew * np.sinc(angle / np.pi) + .5 * (skew @ skew) * np.sinc(angle/(2*np.pi))**2
    return spin @ rotation, np.asarray(pre["translation"]) + displacement("linear")


def advance_surface(body, dt, local, scale, com):
    """Project bone-local vertices at the first collision query, before constraint solving."""
    rotation, shift = bullet_step(body, dt)
    # SkinnedMeshBone::internalUpdate applies rigToLocal on the left, unlike
    # SkyrimBone::writeTransform. Here COM is a translation in game units.
    return (np.asarray(local) * scale) @ rotation.T + shift - scale * np.asarray(com)


def single_bone(shape, name):
    # A half-float weight of 1 can coexist with a small second weight.
    mixed = set().union(*(v.weights.keys() for k, v in shape.bones.items() if k != name))
    ids = [i for i, w in shape.bones[name].weights.items() if w == 1 and i not in mixed]
    require(ids, "No single-bone witnesses")
    local = np.column_stack((np.asarray(shape.verts)[ids], np.ones(len(ids)))) @ np.asarray(shape.skin_to_bone[name]).T
    return ids, local[:, :3]


def closest(points, radii):
    a, b = points
    delta = a[:, None] - b[None, :]
    dist = np.linalg.norm(delta, axis=2)
    i, j = np.unravel_index(dist.argmin(), dist.shape)
    require(np.isfinite(dist).all() and dist[i, j] > 0 and min(radii) > 0, "Unusable surface pair")
    normal = delta[i, j] / dist[i, j]
    return (float(dist[i, j] - sum(radii)), int(i), int(j), a[i] - normal*radii[0], b[j] + normal*radii[1], normal)


def compare_point(prediction, contact, first):
    gap, i, j, a, b, unit = prediction
    if contact["a"]["node"] != first:
        a, b, unit = b, a, -unit
    return dict(point=max(float(np.linalg.norm(t-contact[k])) for k, t in (("pointA", a), ("pointB", b))),
                depth=abs(gap-contact["signedDistance"]), cosine=float(np.dot(unit, contact["normalOnB"])))


def frame_prediction(bench):
    """Separate calcFrame's node guide from the inverse COM applied by the rigid body."""
    row, = bench.physics_envelopes("fsmp")["records"]
    if "setup_node_joint_frames" in row:
        return row, "direct"
    # Version 0.11.0 withholds the guide for non-zero anchor offsets.
    # Establish its node frame independently without altering the deployed XML.
    original = bench.physics_export()
    offset = row["anchor_com"][:3]
    try:
        bench.physics_update(dict.fromkeys(offset, 0.))
        row, = bench.physics_envelopes("fsmp")["records"]
        require("setup_node_joint_frames" in row, "Missing HKX setup")
        return row, "neutral COM control"
    finally:
        bench.physics_replace(parse_document("fsmp", original))


def shell_check(bench, species, xml, reads):
    keys = BONES[species]
    bench.physics_replace(parse_document("fsmp", xml))
    require(bench.physics_export() == xml, "FSMP XML did not round-trip")
    root = ET.fromstring(xml)
    shells = root.findall("per-vertex-shape")
    bones = root.findall("bone")
    margins = [float(s.findtext("margin")) for s in shells]
    require(len(shells) == len(bones) == 2 and all(
        b.get("name") == name and s.get("name") == SHAPES[species]
        and s.find("weight-threshold").get("bone") == name and float(s.findtext("weight-threshold")) == .99999
        and s.findtext("can-collide-with-bone") == keys[1-i] and 0 < margins[i] < 10
        for i, (b, s, name) in enumerate(zip(bones, shells, keys))), "Unexpected FSMP test")
    factors = [float(b.findtext("margin-multiplier", "1")) for b in bones]
    require(all(0 < f <= 1 for f in factors), "Unexpected test margin factors")
    origin = np.array([float(bones[1].find("centerOfMassTransform/origin").get(k)) for k in "xyz"])
    require(tuple(origin) in ((.25, -.125, .375), (.025, -.0125, .0375)), "Unverified COM shift")
    shape = bench.model.shapes[DATA[species]["shape"]]
    groups = [single_bone(shape, k) for k in keys]
    vertices = bench.deformed(shape.name)
    require(all(np.array_equal(vertices[ids], shape.verts[ids]) for ids, _ in groups),
            "This probe requires unmorphed contact vertices")
    actor = reads[0]["actor"]
    require(reads[0]["fsmp"]["status"] == "armed", "No FSMP arming sample")
    diagnostic = reads[0]["fsmp"]["diagnostic"]
    if not diagnostic:
        setup, setup_source = frame_prediction(bench)
    result = []
    for z, matches in fsmp_steps(reads, keys, independent=True):
        bodies = {b["node"]: b for b in z["bodies"] if b["node"] in keys}
        require(len(bodies) == sum(b["node"] in keys for b in z["bodies"]) == 2, "Missing or ambiguous FSMP bodies")
        require(len(z["constraints"]) == 1 and z["constraints"][0]["enabled"], "Missing constraint")
        link = z["constraints"][0]
        require(all(body_key(link[s]) == body_key(bodies[name])
                    and link[s]["bodyIndex"] == bodies[name]["bodyIndex"]
                    for s, name in zip("ab", keys)), "Mismatched constraint")
        dt = min(z["pre"]["timeStep"], 1 / 60)
        points, radii = [], []
        for i, name in enumerate(keys):
            body = bodies[name]
            desc = body["shape"]
            scale = desc["localScaling"][0]
            require(body_key(body) == (actor["form"], actor["runtimeHandle"], "third-person", name)
                    and desc["kind"] == "sphere" and body["filterGroup"] == body["filterMask"] == 0
                    and scale > 0 and np.allclose(desc["localScaling"], scale, rtol=0, atol=.00001)
                    and abs(float(bones[i].findtext("shape/radius"))*scale - desc["radius"]) < .00001
                    and abs(float(bones[i].findtext("mass"))*scale**3 - (body["mass"] or 0)) < .00001,
                    "Different simulated body")
            points.append(advance_surface(body, dt, groups[i][1], scale, origin if i else np.zeros(3)))
            radii.append(margins[i] * factors[i] * scale)
        require(abs(bodies[keys[0]]["shape"]["localScaling"][0] - scale) < .00001,
                "This test requires a common body scale")
        prediction = closest(points, radii)
        gap, i, j = prediction[:3]
        first = [p for p in matches if p["substep"] == 1]
        require(len(first) <= 1 and all(side["bodyIndex"] == bodies[side["node"]]["bodyIndex"]
                for p in matches for side in (p["a"], p["b"])), "Unattributed solver point")
        error = compare_point(prediction, first[0], keys[0]) if first else None
        if diagnostic:
            require(abs(gap) <= .001 or bool(first) == (gap < 0), "Unexpected first-substep contact")
            if error:
                require(error["point"] < .005 and error["depth"] < .001 and abs(1-error["cosine"]) < .0001,
                        "Different first-substep surface, depth or normal")
        result.append(dict(step=z["step"], missed=z["droppedCallbacks"], gap=gap, indices=[groups[0][0][i], groups[1][0][j]],
                           contacts=[p["substep"] for p in matches] if z["diagnostic"] else None,
                           error=error))
        if not diagnostic:
            frames = verify_joint(link, {b["bodyIndex"]: b for b in bodies.values()}, setup,
                                  {keys[0]: np.zeros(3), keys[1]: origin}, actor["runtimeHandle"], scale,
                                  actor=actor["form"], springs=False)
            result[-1].update(frame=frames, setupSource=setup_source)
    require(len(result) >= 2, "Need repeated solver snapshots")
    return dict(margins=margins, multipliers=factors, samples=result, scope="individual paired steps",
                firstMissed=reads[0]["fsmp"]["droppedCallbacks"], lastMissed=result[-1]["missed"])


def bind(bench, species, geometry, surfaces):
    shape = bench.model.shape(DATA[species]["shape"])
    names = list(shape.skin_to_bone)
    weights, raw = skin_weights(shape, names), bench.deformed(shape.name)
    signature = topology(shape.tris)
    witnesses = {i for row in surfaces["samples"] for i in row["indices"]}
    selected = set()
    stages = []
    for index, read in enumerate(geometry):
        mesh = read["geometry"]
        ids = [v["index"] for v in mesh["vertices"]]
        target = source_vertices(shape, raw, mesh, ids, entry=index == 0)
        check_stream(mesh, ids, target, weights, signature)
        stages.append("pre-distribution" if not np.array_equal(target[ids], raw[ids]) else "configured")
        require(set(BONES[species]) <= checked_palette(mesh, shape, names).keys(), "Missing vertex binding")
        selected.update(ids)
    require(witnesses <= selected, "Contact vertices outside the measured sample")
    return dict(stages=stages, verifiedVertices=len(selected), nearestVerified=sorted(witnesses))


def sphere(node, local):
    world = node["world"]
    require(node["status"] == "available" and world["scale"] > 0 and local[3] > 0, "Missing sphere pose")
    r = rigid_rotation(np.asarray(world["rotationRowMajor"]).reshape(3, 3))
    return np.asarray(world["translation"]) + world["scale"] * (r @ local[:3]), world["scale"] * local[3]


def separation(receiver, sources):
    """Keep the nearest source and the part of the receiver reached at each sample."""
    first, size = receiver[0]
    require(len(receiver) in (1, 2) and receiver[-1][1] == size and sources, "Expected equal receiver radii")
    distances = []
    for index, (centre, radius) in enumerate(sources):
        if len(receiver) == 1:
            gap = float(np.linalg.norm(first - centre) - size - radius)
            distances.append((gap, index, None))
        else:
            gaps, positions = capsule_samples(np.array([centre]), (first, receiver[1][0]), size + radius)
            distances.append((float(gaps[0]), index, float(positions[0])))
    require(all(np.isfinite(row[0]) for row in distances), "Nonfinite sphere or capsule")
    return min(distances)


def gaps_for(nodes, row, actor, coordinates, source, first_person):
    require(row["ok"] and row["producerMonotonicNs"] > 0, "Missing world observation")
    selected = {}
    for node in row["nodes"]:
        name = node["name"]
        if (name not in nodes and name != source) or node["firstPerson"] != (first_person and name == source):
            continue
        ident = node["identity"]
        require(name not in selected and node["form"] == ident["form"]
                and ident["loadGeneration"] == row["loadGeneration"] and (
                    int(ident["form"], 16) == 20 if name == source else (
                        int(ident["form"], 16) == actor["form"] and ident["sourcePlugin"] == PLUGIN
                        and ident["runtimeHandle"] == actor["runtimeHandle"])), "Ambiguous sphere owner")
        selected[name] = [sphere(node, coord) for shape in coordinates[name] for coord in shape]
    require(set(selected) == {*nodes, source}, "Missing receiver or player")
    sources = selected.pop(source)
    return {name: separation(receiver, sources) for name, receiver in selected.items()}


def bracket(ranges):
    inside, outside = [], []
    for item in ranges.values():
        low, high = item["min"], item["max"]
        prediction_check(low, high, item["events"])
        if item["events"]:
            inside.append((low, high))
        else:
            outside.append((low, high))
    require(inside and outside, "Need positive and negative controls")
    # The receiver may move between samples. Preserve both extremes at the transition.
    a, b = max(inside), min(outside, key=lambda pair: pair[1])
    return {"event": a, "quiet": b, "separated": max(x[1] for x in inside) < 0 < min(x[0] for x in outside)}


def check_ground(log, reads, species):
    """A reserved ground node is not a regular player sphere in these builds."""
    names = ["MB" + species.title() + f"{i:02}" for i in range(11)]
    window = cbpc(reads, actor=reads[0]["actor"]["form"], nodes=names)
    counts, updates = Counter(), Counter()
    with log.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if line.startswith("Collider sphere count = "):
                counts[int(line.split("=")[-1])] += 1
            if "Thing.update() MB" in line:
                updates[line.split("Thing.update() ")[1].split()[0]] += 1
    require(set(counts) == {0} and counts[0] >= 2 and min(updates[n] for n in names) >= 2
            and window["events"] == 0, "No independent confirmation of ground-only behaviour")
    return dict(windowMs=window["windowMs"], events=0, probes={}, native=None, bracket=None,
                groundChecks=counts[0], minimumNodeUpdates=min(updates[n] for n in names))


def prediction_check(low, high, events):
    """A sign change or tangency cannot predict event timing between observations."""
    require(np.isfinite([low, high]).all() and low <= high and type(events) is int and events >= 0,
            "Invalid contact range")
    if low <= 0 <= high:
        return "transition"
    if (high < 0) != bool(events):
        return "mismatch"
    return "inside" if events else "outside"


def pose_window(snapshots, window):
    """The observer is sampled on the main thread. Its time bracket does not imply a solver frame."""
    times = [row["producerMonotonicNs"] for row in snapshots]
    require(len(times) == 5 and all(b > a for a, b in zip(times, times[1:]))
            and times[0] < window["windowStartNs"] < window["windowEndNs"] < times[-1]
            and len({(row["sessionId"], row["loadGeneration"]) for row in snapshots}) == 1,
            "Missing CBPC window coverage")
    handles = set()
    for row in snapshots:
        require(row["space"] == "world" and row["quality"] == "complete"
                and row["coherence"]["mode"] == "single_main_thread_task", "Incomplete node sample")
        handles.update(n["identity"]["runtimeHandle"] for n in row["nodes"] if n["name"] == "NPC")
    require(len(handles) == 1 and next(iter(handles)) > 0, "Changed player identity")


def contact_check(bench, species, xml, source, snapshots, reads, compare_views=False):
    bench.physics_replace(parse_document("cbpc", xml))
    require(bench.physics_export() == xml, "CBPC text did not round-trip")
    prefix = "MB" + species.title()
    coords = {}
    native = BONES[species][0]
    for row in bench.physics_envelopes()["records"]:
        name = row.get("node", "")
        if name.startswith(prefix) or name in (source, native):
            require(row["status"] == "resolved" and row["contact_context"] == "declared"
                    and (len(row["local_endpoints"]) == 1 or (name != source and len(row["local_endpoints"]) == 2))
                    and (name == source or name not in coords), "Unusable test primitive")
            coords.setdefault(name, []).append(row["local_endpoints"])
    names = [n for n in coords if n != source]
    require(len(names) >= 3 and source in coords, "Missing boundary probes")
    actor = reads[0]["actor"]
    window = cbpc(reads, actor=actor["form"], nodes=names)
    pose_window(snapshots, window)
    events = Counter(e["stringArg"] for e in reads[-1]["cbpc"]["events"])

    def evaluate(first_person):
        samples = [gaps_for(names, row, actor, coords, source, first_person) for row in snapshots]
        bounds = {}
        for name in names:
            gaps, nearest, parameters = zip(*(sample[name] for sample in samples))
            low, high = min(gaps), max(gaps)
            bounds[name] = dict(min=low, max=high, events=events[name], nearest=sorted(set(nearest)),
                                prediction=prediction_check(low, high, events[name]))
            if parameters[0] is not None:
                bounds[name]["axis"] = [min(parameters), max(parameters)]
        original = bounds.pop(native, None)
        outside = all(r["prediction"] == "outside" for r in bounds.values())
        return dict(firstPerson=first_person, probes=bounds, native=original,
                    bracket=None if outside else bracket(bounds))

    report = dict(windowMs=window["windowMs"], events=window["events"], poseSamples=len(snapshots),
                  **evaluate(False))
    if compare_views:
        # Both hypotheses use exactly the same collision notifications and receiver transforms.
        report["firstPersonControl"] = evaluate(True)
    return report


def pose_view(bench, browser, folder, species, text, snapshot, first_person):
    """Replay the last witnessed node pose with the uploaded player probes in a common coordinate frame."""
    def chosen(n):
        name = n["name"]
        if name == "NPC":
            return n["firstPerson"] == first_person
        return name.startswith("MB" + species.title()) or name == BONES[species][0]

    nodes = {n["name"]: n for n in snapshot["nodes"] if chosen(n)}
    original = bench.rig.matrices.copy()
    centre = np.array(nodes["NPC"]["world"]["translation"])
    expected = []
    try:
        for name, node in nodes.items():
            require(name in original, "Cannot substitute a missing anchor")
            world = node["world"]
            pose = np.eye(4)
            pose[:3, :3] = np.reshape(world["rotationRowMajor"], (3, 3)) * world["scale"]
            pose[:3, 3] = world["translation"] - centre
            bench.rig.matrices[name] = pose
        for row in bench.physics_envelopes("cbpc")["records"]:
            name = row["node"]
            if name not in nodes:
                require(row["status"] == "unresolved_node", "Unexpected cross-species binding")
                expected.append([name, None])
                continue
            require(row["status"] == "resolved", "Unresolved pose on observed node")
            ends = [sphere(nodes[name], local) for local in row["local_endpoints"]]
            expected.append([name, [[*(point - centre), radius] for point, radius in ends]])
        folder.mkdir()
        return browser_check(bench, browser, folder, {}, contacts=dict(text=text, records=expected))
    finally:
        bench.rig.matrices.update(original)


def ground_view(bench, browser, folder, species, skeleton, hkx, text):
    """Require a ground reference with local values, no world sphere, and both joint frames."""
    records = []
    seen = 0
    for row in bench.physics_envelopes("cbpc")["records"]:
        name = row["node"]
        if name == ROOT:
            require(row["contact_context"] == "ground_reference" and row["local_endpoints"]
                    and row["world_endpoints"] is None, "Reserved ground drawn as a sphere")
            seen += 1
            records.append([name, None, "withheld_configured_context"])
        elif name.startswith("MB" + species.title()):
            require(row["status"] == "resolved", "Missing control receiver")
            records.append([name, row["world_endpoints"]])
        else:
            require(row["status"] == "unresolved_node", "Unexpected cross-species binding")
            records.append([name, None])
    require(seen == 1, "Expected one ground reference")
    folder.mkdir()
    return frame_view(bench, browser, folder, skeleton, DATA[species]["count"], hkx=hkx,
                      contacts=dict(text=text, records=records))


def inspect(edition, receipt, exported, inputs, temp, browser=None):
    run, files = verified_run(receipt, edition)
    steps = [json.loads(p.read_bytes()) for p in sorted(run.glob("step-*.json"))]
    require(files.get(PLUGIN.lower()) == DATA["plugin"][edition], "Different test scene")
    pins = DATA["boundaryProviders"]
    plugins = exported / "SKSE/Plugins"
    diagnostic = files.get("skse/plugins/hdtsmp64.dll") == pins["diagnostic"]["hdtsmp64.dll"]
    engine = pins["diagnostic"] if diagnostic else {Path(k).name: v for k, v in DATA["provider"].items()}
    if not diagnostic and edition == "vr":
        engine["AutotestFSMP.dll"] = pins[edition]["AutotestFSMP.dll"]
    providers = {**engine, **{name: pins[edition][name] for name in ("cbp.dll", "SkyrimWorldObserver.dll")},
                 **{name: pins[name] for name in ("AutotestCBPC.dll", "AutotestGeometryPass.dll")}}
    for name, sha in providers.items():
        require(files.get("skse/plugins/" + name.lower()) == sha, "Unexpected provider " + name)
    for file in [plugins / name for name in ("CBPCollisionConfig.txt", "CBPConfig.txt", "CBPCMasterConfig.txt",
                                            "CBPCPlayerCollisionEventConfig.txt", "hdtSkinnedMeshConfigs/defaultBBPs.xml")]:
        require(digest(file) == files.get(file.relative_to(exported).as_posix().lower()), "Changed input " + file.name)
    text = (plugins / "CBPCollisionConfig.txt").read_text(encoding="utf-8")
    sources = text.split("[ColliderNodes]\n")[1].split("\n[", 1)[0].splitlines()
    require(len(sources) == 1, "Only one CBPC probe is supported")
    snapshots = [row for row in steps if any(n["name"].startswith("MBWolf") for n in row.get("nodes", []))]
    report = dict(run=run.name, diagnostic=diagnostic)
    for species in BONES:
        spec = DATA[species]
        skeleton = exported / spec["folder"] / "skeleton.nif"
        xml = exported / SMP / f"MorphBench/MB{species}.xml"
        for file in (xml, skeleton):
            require(digest(file) == files.get(file.relative_to(exported).as_posix().lower()), "Changed " + file.name)
        for name, expected in [(spec["filename"], spec["mesh"]), ("skeleton.hkx", spec["hkx"][edition])]:
            require(digest(inputs[species]/name) == files.get((spec["folder"]+name).lower()) == expected, "Wrong " + name)
        reads = measured(steps, species, edition)
        require(reads["fsmp"][0]["fsmp"]["diagnostic"] is diagnostic, "Different FSMP observer")
        bench = MorphBench(Config(temp / f"{species}.json"))
        tri = inputs[species] / spec["triFile"] if "triFile" in spec else None
        if tri:
            require(digest(tri) == files.get((spec["folder"] + tri.name).lower()) == spec["tri"], "Wrong TRI")
        bench.open(inputs[species] / spec["filename"], tri or "", skeleton)
        bench.open_ragdoll(inputs[species] / "skeleton.hkx")
        require(bench.rig.ragdoll.source_sha256 == spec["hkx"][edition], "Wrong setup reference")
        if tri:
            bench.set_sliders(spec["morphs"], replace=True)
        surfaces = shell_check(bench, species, xml.read_text(encoding="utf-8"), reads["fsmp"])
        binding = bind(bench, species, reads["geometry"], surfaces)
        events = reads["cbpc"]
        until = next((i for i, data in enumerate(events) if data["cbpc"]["dropped"]), len(events))
        require(until >= 3 and all(r["cbpc"]["status"] == "partial" for r in events[until:]),
                "Incomplete CBPC delivery series")
        if sources[0] == ROOT:
            bench.physics_replace(parse_document("cbpc", text))
            require(bench.physics_export() == text and f"[{ROOT}]\n" in text, "Missing ground declaration")
            contacts = check_ground(run / "evidence/CBPC-Collision.log", events[:until], species)
            if browser:
                contacts["browser"] = ground_view(bench, browser, temp / species, species, skeleton,
                                                  inputs[species] / "skeleton.hkx", text)
        else:
            require(sources[0] == "NPC", "Unknown source")
            contacts = contact_check(bench, species, text, sources[0], snapshots, events[:until], compare_views=edition == "vr")
            if browser:
                contacts["browser"] = pose_view(bench, browser, temp / species, species, text,
                                                snapshots[-1], contacts["firstPerson"])
        contacts.update(excludedReads=len(events)-until, finalDrops=events[-1]["cbpc"]["dropped"])
        report[species] = dict(binding=binding, fsmp=surfaces, cbpc=contacts)
    return report


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        report = inspect(args.edition, args.receipt, args.export, {"wolf": args.wolf, "werewolf": args.werewolf},
                         Path(temp), args.browser)
    print(json.dumps(report, allow_nan=False, indent=2))
