"""Compare the wolf and werewolf NIFs with the Havok editor and optional game observations."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures/creatures.json"
PLUGIN = "test_CLAW_CreatureMotion.esp"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("species", choices=("wolf", "werewolf"))
    parser.add_argument("edition", choices=("se", "vr"))
    parser.add_argument("inputs", type=Path, help="NIF, skeleton.nif and skeleton.hkx, plus TRI for the managed werewolf")
    parser.add_argument("--browser", type=Path, help="Check the editor in a private Chromium using Node 22+")
    parser.add_argument("--application", type=Path, default=HERE.parents[1] / "main/application")
    parser.add_argument("--managed", type=Path, help="Check a completed Autotest creature motion receipt")
    parser.add_argument("--variant", choices=("paired", "lower-leg", "all"), help="Rebuild a pinned export from original files")
    parser.add_argument("--export", type=Path, help="Also save the verified NIF to a new file outside the game")
    args = parser.parse_args()
    if args.export and (not args.variant or args.export.suffix.lower() != ".nif"):
        parser.error("--export requires --variant and a new .nif path")
    sys.path[:0] = [str(args.application.resolve()), str(HERE)]
    import morphbench
    if not Path(morphbench.__file__).resolve().is_relative_to(args.application.resolve()):
        parser.error("Unexpected MorphBench installation")

from engines import axis_angle, require, rigid_rotation
from verify_hands import Config, MorphBench, digest, load_nifly, open_nif, world


def reverse_mapping(hkx):
    """Use the opposite HKX table to the one read by the editor, keeping duplicate pairs consistent."""
    from morphbench.physics.havok.ragdoll import _Packfile
    from pyn import havok_packfile as havok

    pack = _Packfile(hkx, hkx.read_bytes(), havok)
    rag, = [pack.ragdoll_skeleton(o) for o in pack.objects("hkaRagdollInstance")]
    anim, = [o for o in pack.objects("hkaSkeleton") if o != rag]
    tables = {(a, b): pairs for a, b, pairs in map(pack.mapper, pack.objects("hkaSkeletonMapper"))}
    names, bodies = pack.bones(anim), pack.bones(rag)
    forward = {(i, j) for i, j, _ in tables[anim, rag]}
    reverse = {}
    for j, i, transform in tables[rag, anim]:
        require((i, j) in forward and 0 <= i < len(names) and 0 <= j < len(bodies), "Unpaired HKX mapping")
        local = np.linalg.inv(transform)
        require(np.array_equal(local, reverse.setdefault(names[i], local)), "Conflicting reverse HKX offsets")
    require(len(reverse) == len(forward) == len(bodies), "Incomplete reverse HKX table")
    return reverse


def inspect_editor(bench, skeleton, count, *, hkx=None):
    """Compare raw NIF points and chained node transforms with the editor's full-precision payload."""
    source = open_nif(load_nifly(bench.cfg), skeleton)
    reverse = reverse_mapping(hkx or skeleton.with_suffix(".hkx"))
    payload = bench.collider_editor_payload()
    state = bench.ragdoll()
    require(state["state"] == "read" and not state["unmatched"], "Incomplete HKX mapping")
    local = {row["bone"]: row for row in payload["capsules"]}
    require(len(local) == len(payload["capsules"]) == len(bench.rig.bodies) == count
            and not bench.rig.unsupported, "Expected exactly one capsule per rigid body")
    expected, max_error, no_map = {}, 0., {}
    for name, row in local.items():
        node = source.nodes[name]
        shape = node.collision_object.body.shape
        require(type(shape).__name__ == "bhkCapsuleShape", "Expected a direct NIF capsule")
        raw = shape.properties
        require(0 < raw.radius1 == raw.radius2 == raw.bhkRadius, "Unequal source radii")
        points = np.array([list(raw.point1), list(raw.point2)])[:, :3] * 69.99125
        radius = raw.radius1 * 69.99125
        basis = world(node, np.vstack([np.zeros(3), np.eye(3)]))
        rotation = (basis[1:] - basis[0]).T
        require(np.allclose(rotation.T @ rotation, np.eye(3), rtol=0, atol=1e-5), "Scaled fixture")
        offset = reverse[name]
        xyz = world(node, points @ offset[:3, :3].T + offset[:3, 3])
        no_map[name] = float(np.linalg.norm(xyz - world(node, points), axis=1).max())
        frame = np.array(payload["bodyMatrices"][name])
        ends = np.array([row["p1"], row["p2"]])
        scene = ends @ frame[:3, :3].T + frame[:3, 3]
        size = row["radius"] * np.linalg.norm(frame[:3, 0])
        error = np.linalg.norm(np.vstack([ends - points, scene - xyz]), axis=1).max()
        require(error < .00005 and abs(size - radius) < .00005, f"Editor mismatch for {name}")
        max_error = max(max_error, float(error), abs(float(size - radius)))
        expected[name] = [*xyz.ravel().tolist(), radius]
    worst = max(no_map, key=no_map.get)
    return expected, dict(bodies=count, maxEditorGU=max_error, maxOmittedHkxGU=no_map[worst], worstBone=worst)


def browser_check(bench, chrome, tmp, expected, *, axes=None, fsmp=None, contacts=None, edits=None):
    from morphbench.gui.serve import WebServer
    from morphbench.journal import Journal

    bench.workspace_mode("colliders")
    bench.show_colliders(True, False)
    root = tmp / "models"
    root.mkdir()
    server = WebServer(bench, root=root, host="127.0.0.1", port=0, with_morphs=False, journal=Journal()).start()
    try:
        result = subprocess.run(["node", str(HERE / "verify_browser.mjs"), str(chrome), server.url, str(tmp)],
                                input=json.dumps(dict(creature=True, axes=axes, capsules=expected, fsmp=fsmp,
                                                      contacts=contacts, edits=edits)),
                                text=True, check=True, stdout=subprocess.PIPE, timeout=110)
        return json.loads(result.stdout)
    finally:
        server.stop()


def pose_check(bench, chrome, folder, observation):
    """Feed only captured body frames to a disposable editor. Game endpoints are the independent oracle."""
    from verify_motion import matrix

    root = observation["geometry"]["rootWorld"]
    centre = np.asarray(root["translation"])
    scale = root["scale"]
    original = bench.rig.body_matrices.copy()
    reference, axes = {}, {}
    try:
        for body in observation["bodies"]:
            name, shape = body["node"], body["shape"]
            require(body["membership"] == "cell_world" and name in original, "No world pose")
            # Subtract a common origin to preserve precision on the GPU. Keep Skyrim axes.
            pose = matrix(dict(body["bodyWorld"], scale=scale))
            pose[:3, 3] -= centre
            bench.rig.body_matrices[name] = pose.astype(np.float32)
            ends = np.asarray([shape["a"], shape["b"]]) - centre
            reference[name] = [*ends.ravel().tolist(), shape["radiusGameUnits"]]
            # A 0.012 GU axis at world Y = -17939 loses direction when float world endpoints are subtracted.
            delta = np.subtract(shape["localB"], shape["localA"])
            axes[name] = (rigid_rotation(body["bodyWorld"]["rotation"]) @ delta).tolist()
        folder.mkdir()
        return browser_check(bench, chrome, folder, reference, axes=axes)
    finally:
        bench.rig.body_matrices.update(original)


def observe_capsule(body, local, offset, scale):
    """Use the measured body pose to check shape fidelity, then test animation as a separate hypothesis."""
    shape = body["shape"]
    attached = body["membership"] == "cell_world"
    require((attached or body["membership"] == "detached") and shape["kind"] == "capsule"
            and shape["status"] == "available" and shape["space"] == ("world" if attached else "body_local")
            and np.isfinite(scale) and scale > 0, "Invalid primitive, membership or scale")
    authored = scale * np.asarray([local["p1"], local["p2"]], dtype=float)
    measured = np.asarray([shape[k] for k in (("localA", "localB") if attached else ("a", "b"))])
    radius = shape["radiusGameUnits"]
    require(measured.shape == authored.shape == (2, 3) and np.isfinite(measured).all()
            and np.isfinite(authored).all() and 0 < radius < np.inf, "Invalid local capsule")
    require(np.isfinite(local["radius"]) and local["radius"] > 0, "Invalid reference radius")
    errors = {"radius": abs(radius - scale * local["radius"]),
              "local": float(np.linalg.norm(authored - measured, axis=1).max())}
    if not attached:
        require(body["bodyWorld"] is None, "A detached body cannot prove world position")
        return errors

    actual = np.asarray([shape["a"], shape["b"]], dtype=float)
    require(actual.shape == (2, 3) and np.isfinite(actual).all(), "Invalid world endpoints")
    physical, node = body["bodyWorld"], body["nodeWorld"]
    require(all(np.shape(f["translation"]) == (3,) and np.isfinite(f["translation"]).all()
                for f in (physical, node)) and offset.shape == (4, 4)
            and np.isfinite(offset).all() and np.array_equal(offset[3], [0, 0, 0, 1]), "Invalid pose")
    motion = rigid_rotation(physical["rotation"])
    visual = rigid_rotation(node["rotation"])
    driven = visual @ rigid_rotation(offset[:3, :3])
    origin = node["translation"] + visual @ (scale * offset[:3, 3])
    for key, points in (
        ("observed", measured @ motion.T + physical["translation"]),
        ("world", authored @ motion.T + physical["translation"]),
        ("nodeOnly", authored @ visual.T + node["translation"]),
        ("mapped", authored @ driven.T + origin),
        ("moveOrigin", authored @ driven.T + physical["translation"]),
        ("rotate", authored @ motion.T + origin),
    ):
        require(points.shape == actual.shape and np.isfinite(points).all(), "Invalid placement")
        errors[key] = float(np.linalg.norm(actual - points, axis=1).max())
    return errors


def verified_run(receipt, edition):
    record = json.loads(receipt.read_bytes())
    require(record["result"] == "passed" and record["restored"] is True and record["launchNoticeClosed"] is True,
            "Incomplete game run or recovery")
    run = Path(record["run"])
    result = json.loads((run / "result.json").read_bytes())
    require(run.name == result["id"] and result["admissionId"] == record["admissionId"]
            and result["result"] == "passed" and result["collectionComplete"] and result["restored"]
            and not result["restoreErrors"] and not result["collectionErrors"]
            and result["gameTermination"]["kind"] == "normal_close", "Mismatched game receipt")
    if edition == "vr" or result.get("saveCustody") is not None:
        require(result["saveCustody"]["status"] == "unchanged", "Unexpected save change")
    observed = result[edition + "SkseDispatch"]["prelaunchVfs"]["observation"]["files"]
    files = {item["path"].replace("\\", "/").lower(): item["sha256"] for item in observed
             if item["status"] == "verified"}
    return run, files


def load_run(receipt, edition, fixture):
    run, files = verified_run(receipt, edition)
    for file, digest_value in [(fixture["filename"], fixture["mesh"]), ("skeleton.nif", fixture["skeleton"]),
                               ("skeleton.hkx", fixture["hkx"][edition])]:
        require(files.get((fixture["folder"] + file).lower()) == digest_value, "Unexpected VFS file " + file)
    if "triFile" in fixture:
        require(files.get((fixture["folder"] + fixture["triFile"]).lower()) == fixture["tri"], "Unexpected TRI")
    require(files.get(PLUGIN.lower()) == fixture["plugin"][edition], "Unexpected scene plugin")
    return run


def morph_readback(run, steps, channels, expected):
    """Qualify optional GetBodyMorph control blocks on both sides of the push."""
    calls = [(i, step["args"]["args"]) for i, step in enumerate(steps)
             if step.get("args", {}).get("function") == "GetBodyMorph"]
    if not calls:
        return None
    push, = [i for i, step in enumerate(steps) if step["name"] == "Push werewolf"]
    values = {False: {}, True: {}}
    target = None
    for i, (actor, name, key) in calls:
        form = int(actor["form"], 16)
        returned = json.loads((run / f"step-{i:03}.json").read_bytes())
        found = values[i > push]
        require(target in (None, form) and key == "CLAW.Distribution" and name not in found
                and returned["called"] is True and returned["returnedType"] == "float",
                "Inconsistent distribution readback")
        target = form
        found[name] = returned["returned"]
    wanted = {name: expected.get(name, 0.) for name in channels}
    require(expected.keys() <= wanted.keys() and values[False] == values[True] == wanted,
            "Morphs differ from the fixture")
    return target, calls[0][0]


def source_vertices(shape, predicted, mesh, ids, *, entry):
    """An initial read before distribution may still carry the original NIF."""
    if entry and np.array_equal(shape.verts[ids], [v["cpuPosition"] for v in mesh["vertices"]]):
        return shape.verts
    return predicted


def skin_sample(mesh, bodies, shape, names, ids, raw, weights):
    from verify_motion import checked_palette, matrix

    palette = checked_palette(mesh, shape, names)
    for name in palette.keys() & bodies.keys():
        require(np.array_equal(palette[name], matrix(bodies[name]["nodeWorld"])), "Different node pose")
    present = np.array([n in palette for n in names])
    valid = np.flatnonzero(~np.any(weights[ids][:, ~present] > 0, axis=1))
    require(len(valid), "No vertices with complete weights")
    selected = np.asarray(ids)[valid]
    blend = weights[selected] / weights[selected].sum(axis=1, keepdims=True)
    points = np.column_stack((raw[selected], np.ones(len(valid))))
    rows = np.asarray([palette[n][:3] @ shape.skin_to_bone[n] for n in names if n in palette])
    forecast = np.einsum("ij,jmn,in->im", blend[:, present], rows, points)
    observed = np.asarray([mesh["vertices"][k]["predictedWorld"] for k in valid], dtype=float)
    require(observed.shape == forecast.shape, "Missing normalized CPU prediction")
    error = float(np.linalg.norm(observed - forecast, axis=1).max())
    require(error < .005, "Different CPU pose")
    return dict(mesh=mesh, blend=blend, points=points, forecast=forecast, error=error)


def lighting_error(prior, current):
    from verify_motion import pass_palette

    event = (current.get("lighting") or {}).get("previous")
    if event is None or prior is None:
        return None
    mesh = prior["mesh"]
    palette = pass_palette(event, mesh["lighting"], mesh, current)
    if palette is None:
        return None
    require(all(np.array_equal(row["skinToWorldRows"], matrix.ravel())
                for row, matrix in zip(mesh["bones"], palette, strict=True) if row["world"] is not None),
            "Different lighting pose")
    vertices = np.einsum("ij,jmn,in->im", prior["blend"], palette, prior["points"])
    error = float(np.linalg.norm(vertices - prior["forecast"], axis=1).max())
    require(error < .005, "Different normalized lighting reconstruction")
    return error


def compare_run(bench, receipt, edition, fixture):
    from verify_motion import check_stream, checked_window, skin_weights, topology

    run = load_run(receipt, edition, fixture)
    steps = json.loads((run / "scenario.json").read_bytes())["steps"]
    shape = bench.model.shape(fixture["shape"])
    signature = topology(shape.tris)
    predicted = bench.deformed(shape.name)
    names = list(shape.skin_to_bone)
    weights = skin_weights(shape, names)
    original_selection = prior = readback = None
    observations = {}
    if "tri" in fixture:
        require(bench.morph_set.source_sha256 == fixture["tri"], "No matching TRI applied")
        readback = morph_readback(run, steps, bench.morph_set.by_shape[shape.name], fixture["morphs"])
    local = {r["bone"]: r for r in bench.collider_edit_state()["capsules"]}
    identity = uids = None
    previous = (0, 0, 0)
    counts, samples, excluded = {}, [], []
    for i, step in enumerate(steps):
        args = step.get("args", {})
        if args.get("extension") not in ("autotest.geometry-pass", "autotest.geometry"):
            continue
        request = args["request"]
        target = request["targetFormId"]
        selection = request.get("selection", {})
        if target & 0xFFFFFF != fixture["localId"] or not selection.get("indices"):
            continue
        data = json.loads((run / f"step-{i:03}.json").read_bytes())["result"]
        actor, sample, mesh = data["actor"], data["sample"], data["geometry"]
        require(actor["form"] == target and actor["plugin"] == PLUGIN and actor["localId"] == fixture["localId"]
                and actor["runtimeHandle"] and sample["lifecycleEpoch"] > 0, "Wrong game actor")
        key = (actor["form"], actor["runtimeHandle"], sample["lifecycleEpoch"], actor["cell"])
        require(identity in (None, key), "Changed actor or world")
        identity = key
        require(data["bodyStatus"] == "available" and not data["truncated"], "Incomplete Havok sample")
        bones = {b["node"]: b for b in data["bodies"]}
        require(bones.keys() == local.keys() and len(bones) == len(data["bodies"]), "Different body set")
        if not mesh["sameFrameHavok"] or not mesh["window"]["consistent"] or not data["poseWindow"]["consistent"]:
            prior = None
            excluded.append(i)
            continue
        state = checked_window(data)
        tick = sample["sequence"], sample["producerMonotonicNs"], data["producerFrame"]
        require(all(x > y for x, y in zip(tick, previous)), "Stale observation")
        previous = tick
        match, = mesh["matches"]
        require(mesh["status"] == "available" and mesh["perspective"] == "third-person"
                and mesh["origin"] == "engine_world" and mesh["units"] == "skyrim_engine_units"
                and mesh["rotationConvention"] == "row_major_times_column"
                and match["name"].casefold() == shape.name.casefold() and match["triangleCount"] == len(shape.tris),
                "Different mesh")
        ids = selection["indices"]
        require(original_selection in (None, ids) and len(ids) == fixture["vertexSamples"], "Changed selection")
        entry = bool(readback and i < readback[1] and not samples and state == 0 and step["name"] == "Actor at entry")
        if readback:
            require(readback[0] == target, "Different morph recipient")
        raw = source_vertices(shape, predicted, mesh, ids, entry=entry)
        check_stream(mesh, ids, raw, weights, signature)
        skin = skin_sample(mesh, bones, shape, names, ids, raw, weights)
        observations[i] = dict(checked=len(skin["points"]), maxCpuGU=skin["error"],
                               beforeDistribution=entry and raw is shape.verts)
        light = lighting_error(prior, mesh)
        if light is not None:
            observations[prior["step"]]["maxVsGU"] = light
        prior = dict(skin, step=i)
        original_selection = ids
        if "tri" in fixture:
            require(not np.array_equal(predicted[ids], shape.verts[ids]), "Missing morph control")
        scale = mesh["rootWorld"]["scale"]
        require(np.isclose(data["gameUnitsPerHavokUnit"], 69.99125, rtol=0, atol=.00001)
                and (not samples or scale == samples[0]["scale"]), "Changed units or actor scale")
        attached = {n: b["bodyUid"] for n, b in bones.items() if b["membership"] == "cell_world"}
        if attached:
            require(all(type(value) is int and value > 0 for value in attached.values())
                    and len(attached) == len(set(attached.values())) == len(local)
                    and uids in (None, attached), "Havok body set changed")
            uids = attached
        tilt = axis_angle(bones, fixture["axis"]) if attached else None
        for name, body in bones.items():
            error = observe_capsule(body, local[name], bench.rig.ragdoll.offset(name), scale)
            samples.append(dict(step=i, frame=tick[2], state=state, bone=name, scale=scale, axis=tilt, **error))
        counts["attached" if attached else "detached"] = counts.get("attached" if attached else "detached", 0) + 1
    require(samples and identity and counts.get("attached", 0) > 1 and counts.get("detached", 0)
            and any("world" in row and row["state"] != 0 for row in samples), "Insufficient world observations")
    check_geometry(samples)
    return run.name, identity, counts, samples, excluded, observations


def check_geometry(samples):
    for row in samples:
        require(max(row["local"], row["radius"]) < .0001, "Shape or scale differs from editor")
        if "world" in row:
            require(row["observed"] < .005, "Inconsistent observer transformation")
            require(row["world"] < .005, "Editor endpoints differ in physical pose")


def summarize(samples):
    def summary(field):
        rows = [r for r in samples if field in r]
        peak = max(rows, key=lambda row: row[field])
        return dict(maxGU=peak[field], medianGU=float(np.median([x[field] for x in rows])),
                    bone=peak["bone"], step=peak["step"], frame=peak["frame"])
    keys = ("local", "radius", "observed", "world", "nodeOnly", "mapped", "moveOrigin", "rotate")
    return {k: summary(k) for k in keys}


def phases(rows):
    groups = {}
    for row in rows:
        if "world" in row:
            groups.setdefault(row["state"], []).append(row)
    return {code: dict(frames=len({v["frame"] for v in group}), maxAxisDeg=max(v["axis"] for v in group),
                       maxNodeGU=max(v["mapped"] for v in group), maxWorldGU=max(v["world"] for v in group))
            for code, group in groups.items()}


def capsule_values(bench):
    return {v["bone"]: [*v["p1"], *v["p2"], v["radius"]] for v in bench.collider_edit_state()["capsules"]}


def all_edits(previous, exports):
    """Keep the first controls. Translate and shrink remaining capsules inside their initial volume."""
    values = dict(exports["paired"]["capsules"])
    values.update(exports.get("lower-leg", {}).get("capsules", {}))
    for i, name in enumerate(sorted(previous)):
        if name not in values:
            delta = [(-d if i & (1 << k) else d) for k, d in enumerate((.375, .25, .125))]
            values[name] = [round(v + d, 5) for v, d in zip(previous[name], [*delta, *delta, -.5], strict=True)]
    return values


def check_delta(layout, output, blocks, edited):
    require(len(layout.raw) == len(output), "Unexpected NIF size change")
    changed = {i for i, (a, b) in enumerate(zip(layout.raw, output)) if a != b}
    for bone in edited:
        start = layout.offsets[blocks[bone]]
        fields = {start + i for i in (*range(4, 8), *range(16, 48))}
        require(changed & fields, "Missing change to " + bone)
        changed -= fields
    require(not changed, "Unexpected changes outside capsule coordinates and radii")


def check_individually(editor, config, layout, previous, blocks, tmp):
    """A combined edit can hide a stray write to a second capsule or a per-bone refusal."""
    for i, bone in enumerate(blocks):
        editor.collider_reset()
        require(capsule_values(editor) == previous, "Incomplete reset")
        values = np.asarray(previous[bone]) + [.75, -.25, .125, -.125, .5, -.75, .625]
        editor.collider_set(bone, 0, p1=values[:3].tolist(), p2=values[3:6].tolist(), radius=float(values[6]))
        target = tmp / f"single-{i}.nif"
        editor.collider_save(target)
        check_delta(layout, target.read_bytes(), blocks, [bone])
        other = MorphBench(config)
        other.open_skeleton(target)
        actual = capsule_values(other)
        require(np.allclose(actual.pop(bone), values, atol=.00001, rtol=0)
                and actual == {k: v for k, v in previous.items() if k != bone}, "Single edit failed on " + bone)
    editor.collider_reset()


def author(config, fixture, variant, skeleton, tmp):
    exports = fixture["exports"]
    require(variant in exports and digest(skeleton) == fixture["skeleton"], "Unexpected source or export variant")
    editor = MorphBench(config)
    editor.open_skeleton(skeleton)
    previous = capsule_values(editor)
    changes = (all_edits(previous, exports) if variant == "all"
               else exports["paired"]["capsules"] | exports[variant]["capsules"])
    blocks = {row["bone"]: row["sourceBlock"] for row in editor.collider_edit_state()["capsules"]}
    if variant == "all":
        require(len(blocks) == fixture["count"] and blocks.keys() == changes.keys(), "Missing capsule")
        check_individually(editor, config, editor.rig._source_layout(skeleton), previous, blocks, tmp)
    for bone, values in changes.items():
        delta = np.subtract(values, previous[bone])
        require(np.linalg.norm(delta[:3]) > .4 and np.linalg.norm(delta[3:6]) > .4 and abs(delta[6]) > .2,
                "Weak negative control for " + bone)
        editor.collider_set(bone, 0, p1=values[:3], p2=values[3:6], radius=values[6])
    target = tmp / "skeleton.nif"
    editor.collider_save(target)
    check_delta(editor.rig._source_layout(skeleton), target.read_bytes(), blocks, changes)
    require(digest(skeleton) == fixture["skeleton"] and digest(target) == exports[variant]["sha256"],
            "Unexpected edit or modified source")
    shutil.copyfile(skeleton.with_suffix(".hkx"), target.with_suffix(".hkx"))
    return target, previous | changes, changes


def check(species, edition, inputs, tmp, browser=None, managed=None, variant=None, export=None):
    plan = json.loads(FIXTURES.read_bytes())
    fixture = dict(plan[species], plugin=plan["plugin"])
    mesh, skeleton, hkx = (inputs / name for name in (fixture["filename"], "skeleton.nif", "skeleton.hkx"))
    fingerprints = [fixture["mesh"], fixture["skeleton"], fixture["hkx"][edition]]
    actual = [digest(p) for p in (mesh, skeleton, hkx)]
    if edition == "vr" and actual[1] == fixture.get("archiveSkeletonVR"):
        # Keep both variants pinned. VFS must match the exact input lineage used in the editor.
        fixture["skeleton"] = fingerprints[1] = fixture["archiveSkeletonVR"]
        fixture["exports"] = {k: dict(v, sha256=v["archiveSha256VR"]) for k, v in fixture["exports"].items()}
    require(actual == fingerprints, "Unexpected inputs or edition")
    config = Config(tmp / "settings.json")
    config.set("addonDirectory", str(tmp / "plugins"))
    config.set("collidersFollowParts", False)
    if variant:
        skeleton, planned, edits = author(config, fixture, variant, skeleton, tmp)
        fixture["skeleton"] = fingerprints[1] = fixture["exports"][variant]["sha256"]
    bench = MorphBench(config)
    tri = inputs / fixture["triFile"] if managed and "triFile" in fixture else None
    if tri:
        require(digest(tri) == fixture["tri"], "Unexpected TRI")
    bench.open(mesh, tri or "", skeleton)
    if tri:
        bench.set_sliders(fixture["morphs"], replace=True)
    require([bench.model.source_sha256, bench.rig.source_sha256, bench.rig.ragdoll.source_sha256] == fingerprints,
            "Loaded inputs differ from fixture")
    expected, result = inspect_editor(bench, skeleton, fixture["count"])
    result["skeleton"] = fingerprints[1]
    if variant:
        actual = capsule_values(bench)
        require(actual.keys() == planned.keys() and all(
            np.allclose(values, actual[k], atol=.00001, rtol=0) for k, values in planned.items()),
            "Reopened capsules differ from requested edits")
        result["variant"] = variant
        result["edited"] = edits
        if browser:
            # Repeat the edits on the original NIF via the UI, then compare with the
            # pinned file from collider_save that was mounted into the game.
            source = MorphBench(config)
            source.open(mesh, tri or "", inputs / "skeleton.nif")
            if tri:
                source.set_sliders(fixture["morphs"], replace=True)
            folder = tmp / "author"
            folder.mkdir()
            ui = browser_check(source, browser, folder, {}, edits=dict(havok=edits))
            saved = folder / "out/morphbench-skeleton.nif"
            require(ui["edits"]["havok"] == len(edits) and saved.read_bytes() == skeleton.read_bytes(),
                    "Browser and API produced different skeletons")
            result["browserExport"] = digest(saved)
    if browser:
        result["browser"] = browser_check(bench, browser, tmp, expected)
    if managed:
        run, actor, counts, samples, excluded, skin = compare_run(bench, managed, edition, fixture)
        errors = summarize(samples)
        result["game"] = dict(run=run, actor=actor, poses=counts, excluded=excluded,
                              phases=phases(samples), errors=errors, skin=skin)
        if variant:
            result["game"]["edited"] = {k: summarize([s for s in samples if s["bone"] == k]) for k in edits}
        if browser:
            peak = errors["mapped"]
            step = load_run(managed, edition, fixture) / f"step-{peak['step']:03}.json"
            data = json.loads(step.read_bytes())["result"]
            require(data["producerFrame"] == peak["frame"] and data["actor"]["form"] == actor[0]
                    and data["actor"]["runtimeHandle"] == actor[1], "Changed replay")
            result["game"]["posedBrowser"] = pose_check(bench, browser, tmp / "posed", data)
    if export:
        require(variant and export.suffix.lower() == ".nif", "Expected an export variant and NIF path")
        with export.open("xb") as stream:
            stream.write(skeleton.read_bytes())
    return dict(species=species, edition=edition, **result)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(check(args.species, args.edition, args.inputs, Path(folder), args.browser, args.managed,
                               args.variant, args.export), indent=2))
