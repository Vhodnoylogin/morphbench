"""Check a completed hand scene offline. No game files or profiles are written."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import dist, isclose, isfinite
from pathlib import Path

from engines import FingerSettings, axis_angle, check_engines, pose_window, project, require
from scenario import ACTORS, HANDS, PLUGIN, THIGH, NODES, REALM


def read(path):
    return json.loads(path.read_bytes())


def contacts(data):
    capture = data["physics"]["capture"]
    native = capture["native"]
    samples = data["physics"]["contacts"]["samples"]
    require(capture["available"] and native["windowComplete"] and not native["bodySelectionChanged"],
            "Missing or incomplete contact window")
    by_uid = {row["bodyUid"]: row for row in native["initialBodies"]}
    actor = data["actor"]["reference"]
    require(len(by_uid) == 18 and all(row["form"] == actor for row in by_uid.values()), "Capture body identity")
    last, nodes = 0, Counter()
    for sample in samples:
        require(sample["phase"] == "havok_contact_point_callback" and sample["sequence"] > last
                and native["startedNs"] <= sample["producerMonotonicNs"] < native["endNs"], "Stale callback")
        last = sample["sequence"]
        matches = [by_uid[k] for k in (sample["bodyA"], sample["bodyB"]) if k in by_uid]
        require(matches and all(row["worldId"] == sample["worldId"] for row in matches), "Unknown body or world")
        nodes.update(row["node"] for row in matches)
    return dict(actor=actor, callbacks=len(samples), handParticipations={n: nodes[n] for n in HANDS})


def check(managed, *, motion_only=False, fsmp_xml=None, fsmp_setup=None):
    receipt = read(managed)
    require(receipt["result"] == "passed" and receipt["restored"] is True
            and receipt["launchNoticeClosed"] is True, "Unfinished test or recovery")
    run = Path(receipt["run"])
    result = read(run / "result.json")
    require(result["id"] == run.name and result["result"] == "passed" and result["restored"] is True
            and result["admissionId"] == receipt["admissionId"] and result["collectionComplete"]
            and not result["restoreErrors"],
            "Mismatched run receipt")
    fixture = read(Path(__file__).parent / "fixtures/hand-physics/hands.json")["3BA"]
    steps = read(run / "scenario.json")["steps"]
    motion = None
    providers = {s["args"].get("extension") for s in steps} & {
        "autotest.havok", "autotest.geometry", "autotest.geometry-pass"}
    require(len(providers) == 1, "Expected one provider for all Havok snapshots")
    provider, = providers
    if provider != "autotest.havok" and any(
            s["args"]["request"]["targetFormId"] != 20 for s in steps if s["args"].get("extension") == provider):
        from verify_motion import HandMotion
        motion = HandMotion(fixture, read(managed.parent / "config.json"), result)
    require(not motion_only or motion is not None, "Motion comparison requires autotest.geometry")
    start = read(run / "step-000.json")
    cell = int(start["cell"]["formId"], 16)
    require(cell in (int(REALM, 16), 0x32AE7), "Unexpected cell")
    if cell == int(REALM, 16):
        require(result["saveCustody"]["status"] == "unchanged", "VR save custody")
    handles, scale, thighs, windows, readings = {}, {}, {}, [], []
    player = None
    membership = {local: Counter() for local in ACTORS}
    pose_reads, body_ids, processes = [], {}, set()
    sequence = time = poses = max_local = max_world = max_export = 0
    epoch = None
    for i, step in enumerate(steps):
        data = read(run / f"step-{i:03d}.json")
        if not motion_only and step["name"].startswith("Inspect callbacks "):
            windows.append(contacts(data))
        if step["args"].get("nodes"):
            poses += 1
            for local, info in zip(ACTORS, data["refs"], strict=True):
                identity = info["identity"]
                fid = int(identity["form"], 16)
                require(info["loaded3D"] and int(info["cellForm"], 16) == cell
                        and identity["sourcePlugin"] == PLUGIN and fid & 0xffffff == local
                        and int(info["baseForm"], 16) == (fid & 0xff000000) + 0x806 + local - 0x900,
                        "Wrong fixture")
                handle = identity["runtimeHandle"]
                require(handle and handles.setdefault(fid, handle) == handle, "Changed actor")
                scale[fid] = info["scale"]
                names = {node["name"] for node in data["nodes"] if node["status"] == "available"
                         and int(node["form"], 16) == fid and node["identity"]["runtimeHandle"] == handle}
                require(names == set(NODES), "Missing hand or skeleton node")
        if step["args"].get("extension") in ("autotest.fsmp", "autotest.cbpc"):
            readings.append((step["args"], data["result"]))
        if step["args"].get("extension") != provider:
            continue
        observed = data["result"]
        sample, actor = observed["sample"], observed["actor"]
        process = observed["process"]
        processes.add((process["pid"], process["createdFileTime100ns"]))
        require(process["identityAvailable"] and len(processes) == 1
                and observed["provider"] == provider.replace(".", "_").replace("-", "_")
                and observed["providerVersion"] == step["args"]["version"]
                and observed["lifecycleEpoch"] == sample["lifecycleEpoch"], "Havok provider changed")
        state_at_read = pose_window(observed)
        if epoch is None:
            epoch = sample["lifecycleEpoch"]
        require(epoch > 0 and sample["lifecycleEpoch"] == epoch and sample["sequence"] > sequence
                and sample["producerMonotonicNs"] > time, "Stale Havok frame")
        sequence, time = sample["sequence"], sample["producerMonotonicNs"]
        if "nativeStartupWitness" in observed:
            require(observed["nativeStartupWitness"]["cellFormId"] == cell, "Different startup cell")
        fid = step["args"]["request"]["targetFormId"]
        require(actor["form"] == fid and actor["cell"] == cell and observed["truncated"] is False
                and observed["bodyStatus"] == "available", "Incomplete actor sample")
        if fid == 20:
            require(actor["runtimeHandle"] and player in (None, actor["runtimeHandle"]), "Changed player")
            player = actor["runtimeHandle"]
            continue
        local = actor["localId"]
        require(actor["plugin"] == PLUGIN and fid & 0xffffff == local
                and handles[fid] == actor["runtimeHandle"], "Actor identity changed")
        bones = {row["node"]: row for row in observed["bodies"]}
        require(len(bones) == len(observed["bodies"]) == 18, "Unexpected body count")
        expected = motion.capsules[local] if motion else fixture["capsules"]
        if all(body["membership"] == "cell_world" for body in bones.values()):
            ids = {name: body["bodyUid"] for name, body in bones.items()}
            require(len(set(ids.values())) == 18 and body_ids.setdefault(fid, ids) == ids,
                    "Havok body selection changed")
            pose_reads.append(dict(step=i, localId=local, frame=observed["producerFrame"],
                                   axisAngleDeg=axis_angle(bones), knockState=state_at_read,
                                   poseWindow=observed.get("poseWindow")))
        radius = bones[THIGH]["shape"]["radiusGameUnits"]
        require(isclose(thighs.setdefault(local, radius), radius, abs_tol=.0001), "Thigh changed")
        for name in HANDS:
            body = bones[name]
            state, shape = body["membership"], body["shape"]
            require(state in ("detached", "cell_world") and shape["kind"] == "capsule"
                    and shape["status"] == "available", "Hand body unavailable")
            membership[local][state] += 1
            world = state == "cell_world"
            require(shape["space"] == ("world" if world else "body_local"), "Wrong space")
            require(isclose(shape["radiusGameUnits"], scale[fid]*expected[name]["radius"], abs_tol=.0001),
                    "Hand radius mismatch")
            for suffix, key in [("A", "p1"), ("B", "p2")]:
                point = shape["local"+suffix if world else suffix.lower()]
                exported = [x*scale[fid] for x in expected[name][key]]
                local_error = dist(point, exported)
                require(isfinite(local_error), "Invalid hand endpoint")
                max_local = max(max_local, local_error)
                if world:
                    measured = shape[suffix.lower()]
                    world_error = dist(project(body["bodyWorld"], point), measured)
                    export_error = dist(project(body["bodyWorld"], exported), measured)
                    require(isfinite(world_error) and isfinite(export_error), "Invalid world endpoint")
                    max_world = max(max_world, world_error)
                    max_export = max(max_export, export_error)
        if motion:
            motion.observe(i, step["args"]["request"]["selection"], observed, bones, scale[fid])
    settings = FingerSettings()
    if fsmp_xml is not None:
        require(readings and not motion_only, "No engine readings for the supplied XML")
        source = fsmp_xml.read_bytes()
        pin, = [p for p in result["preparedInputsAtDispatch"]["stagedPlugins"]
                if Path(p["destination"]).as_posix().endswith("/hdtSkinnedMeshConfigs/MorphBench/MBHand.xml")]
        require(sha256(source).hexdigest() == pin["sha256"], "Different XML at launch")
        settings = FingerSettings.from_xml(source)
    setup = None
    if fsmp_setup is not None:
        require(fsmp_xml and not handles, "Setup comparison needs the player-only run and its XML")
        envelope = read(fsmp_setup)
        envelope = envelope.get("envelopes", envelope)
        ref = envelope["fsmp_reference"]
        hkx, = [p for p in result["preparedInputsAtDispatch"]["stagedPlugins"]
                if Path(p["destination"]).as_posix().lower().endswith("/character assets/skeleton.hkx")]
        require(ref["state"] == "ready" and hkx["sha256"] == ref["sha256"], "Different animation reference")
        setup, = envelope["records"]
        require(setup["frame_supported"] and setup.get("setup_node_joint_frames"), "Missing setup frames")
    engines = check_engines(readings, {20: player, **handles}, cell, settings, setup) if readings and not motion_only else {}
    if motion:
        engines["motion"] = motion.report()
    if not handles and engines:
        return dict(run=run.name, **engines)
    require(max_local < .0001 and max(max_world, max_export) < .005, "Endpoint discrepancy")
    require(isclose(thighs[0x901], 3*thighs[0x900], abs_tol=.0001), "Missing marker")
    require(poses >= 10 and all(set(group) == {"cell_world", "detached"} for group in membership.values()),
            "No independent before/after observation")
    if cell == int(REALM, 16) and not motion_only:
        require({int(w["actor"], 16) for w in windows} == set(handles), "Missing VR capture")
    if motion_only:
        engines["scope"] = "geometry_only_no_contact_claims"
    return dict(run=run.name, poses=poses, handSamples=membership, maxEndpointError=max_local,
                maxWorldError=max_world, maxExportWorldError=max_export,
                thighRadii=thighs, observations=windows, attachedPoses=pose_reads, **engines)


def compare_controls(positive, negative):
    """Only the two designed physical controls may differ in the staged file set."""
    import controls

    expected = {"SKSE/Plugins/CBPCollisionConfig.txt": controls.cbpc,
                "SKSE/Plugins/hdtSkinnedMeshConfigs/MorphBench/MBHand.xml": controls.fsmp}
    pins, results, scenarios = [], [], []
    for active, path in ((True, positive), (False, negative)):
        result = check(path)
        config = read(path.parent / "config.json")
        files = {p["destination"]: p["sha256"] for p in config["staged_plugins"]}
        require(len(files) == len(config["staged_plugins"]), "Duplicate staged path")
        for key, make in expected.items():
            require(files.pop(key) == sha256(make(active).encode()).hexdigest(), "Unexpected stimulus")
        pins.append((config["game_edition"], config["test_extensions"], files))
        scenarios.append(read(Path(read(path)["run"]) / "scenario.json")["steps"])
        player = result["fsmp"]["0x14"]
        require(player["diagnostic"] and set(result["fsmp"]) == {"0x14"}, "Expected player control")
        require((result["cbpc"]["events"] > 0) == active and (player["points"] > 0) == active,
                "No contrast in the recorded contact windows")
        if active:
            require(player["minDistance"] < 0, "No negative signed distance")
        results.append(result)
    require(results[0]["run"] != results[1]["run"] and pins[0] == pins[1]
            and scenarios[0] == scenarios[1], "Controls are not comparable")
    return dict(edition=pins[0][0], positive=results[0], negative=results[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path, nargs="+")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--controls", action="store_true", help="Compare positive and negative player runs")
    mode.add_argument("--motion-only", action="store_true", help="Compare poses without certifying contact windows")
    mode.add_argument("--fsmp-xml", type=Path, help="Check an edited MBHand.xml against its dispatch hash and RF12 data")
    parser.add_argument("--fsmp-setup", type=Path, help="Check the paired MBHand frames from physics_envelopes")
    options = parser.parse_args()
    if options.fsmp_setup and not options.fsmp_xml:
        parser.error("--fsmp-setup requires --fsmp-xml")
    if options.controls:
        if len(options.receipts) != 2:
            parser.error("Expected two managed receipts in positive, negative order")
        print(json.dumps(compare_controls(*options.receipts), indent=2))
    else:
        for receipt in options.receipts:
            print(json.dumps(check(receipt, motion_only=options.motion_only, fsmp_xml=options.fsmp_xml,
                                   fsmp_setup=options.fsmp_setup), indent=2))
