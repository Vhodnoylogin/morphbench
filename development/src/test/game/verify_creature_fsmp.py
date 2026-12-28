"""Replay the two WerewolfBeast FSMP frame fixtures with the installed editor."""
import argparse
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import numpy as np

HERE = Path(__file__).resolve().parent

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=("female", "male"))
    parser.add_argument("profile", type=Path, help="The pinned mod containing Meshes/ and SKSE/")
    parser.add_argument("skeleton", type=Path, help="Folder containing the pinned SE skeleton.nif and skeleton.hkx")
    parser.add_argument("managed", type=Path, help="Managed frame-observer receipt")
    parser.add_argument("--browser", type=Path, help="Verify the overlay with a private Chromium")
    parser.add_argument("--application", type=Path, default=HERE.parents[1] / "main/application")
    args = parser.parse_args()
    sys.path[:0] = [str(args.application.resolve()), str(HERE)]
    import morphbench
    if not Path(morphbench.__file__).resolve().is_relative_to(args.application.resolve()):
        parser.error("Unexpected MorphBench installation")

from engines import constraint_scales, post_centres, require, turn_error
from verify_creatures import FIXTURES, browser_check, inspect_editor, verified_run
from verify_hands import Config, MorphBench, digest, parse_document


def unprefix(name):
    return re.sub(r"^hdtSSEPhysics_AutoRename_Armor_[0-9a-fA-F]{8} ", "", name)


def frame_errors(observed, expected, centre, scale):
    """The fixture has identity COM basis and uniform actor scale."""
    node = np.asarray(expected, dtype=float)
    actual = np.asarray(observed["translation"], dtype=float)
    require(node.shape == (4, 4) and np.array_equal(node[3], [0, 0, 0, 1]) and np.isfinite(node).all()
            and actual.shape == np.shape(centre) == (3,) and np.isfinite([actual, centre]).all(), "Bad frame")
    angle = turn_error(observed["rotation"], node[:3, :3])
    delta = node[:3, 3] * scale - actual
    return dict(beforeCOM=float(np.linalg.norm(delta)), offsetGU=float(np.linalg.norm(delta - scale * centre)),
                rotationDeg=angle)


def centres(xml):
    result = {}
    for bone in ElementTree.parse(xml).findall("bone"):
        com = bone.find("centerOfMassTransform")
        centre = np.zeros(3)
        if com is not None:
            require([float(com.find("basis").attrib[c]) for c in "xyzw"] == [0, 0, 0, 1],
                    "Unsupported COM basis in fixture")
            centre = np.array([float(com.find("origin").attrib[c]) for c in "xyz"])
        name = bone.attrib["name"]
        require(name not in result and np.isfinite(centre).all(), "Ambiguous centre")
        result[name] = centre
    return result


def verify_joint(link, bodies, prediction, offsets, handle, scale, *, actor=20, springs=True):
    require(link["type"] == 12 and link["enabled"] and not prediction.get("disabled"), "Inactive constraint")
    binding = prediction.get("attachment_setup") or prediction
    errors = {}
    for side in "ab":
        part = link[side]
        body = bodies[part["bodyIndex"]]
        name = prediction["body_" + side]
        frame = binding["setup_node_joint_frames"][side]
        require(part["node"] == body["node"] and unprefix(body["node"]) == frame["body"] == name
                and body["runtimeHandle"] == part["runtimeHandle"] == handle
                and body["actor"] == part["actor"] == actor, "Different link or actor")
        for key, value in frame_errors(link["frameOffset" + side.upper()], frame["matrix"], offsets[name], scale).items():
            errors[key] = max(value, errors.get(key, 0.))
    limits = prediction["linear"] + prediction["angular"]
    for key, linear, angular in constraint_scales(scale):
        if not springs and key in ("stiffness", "damping"):
            continue  # The shell fixture declares no spring coefficients.
        values = ([v[key] for v in limits] if key in ("lower", "upper")
                  else prediction["declared_linear_" + key] + prediction["declared_angular_" + key])
        require(len(link[key]) == len(values) == 6, "Missing axes")
        expected = np.multiply(values, [linear] * 3 + [angular] * 3)
        delta = np.subtract(link[key], expected)
        require(np.isfinite(delta).all() and np.allclose(link[key], expected, rtol=2e-7, atol=1e-6),
                "Different solver field " + key)
        errors[key] = float(np.max(abs(delta)))
    require(errors["offsetGU"] < .005 and errors["rotationDeg"] < .15, "Different setup")
    # A constraint being enabled does not guarantee containment of post-step positions.
    excess = post_centres(link, bodies)["axisExcessGU"]
    errors["maxPostLinearExcessGU"] = max(excess)
    return errors


def replay(run, bench, offsets):
    envelopes = bench.physics_envelopes("fsmp")
    records = envelopes["records"]
    predicted = {(r["body_a"], r["body_b"]): r for r in records}
    require(len(predicted) == len(records) > 0 and envelopes["fsmp_reference"]["state"] == "ready", "Unknown setup")
    previous, identity, observed = (0, 0, 0), None, []
    geometry, scale = 0, None
    for i, step in enumerate(json.loads((run / "scenario.json").read_bytes())["steps"]):
        args = step.get("args", {})
        if args.get("extension") not in ("autotest.geometry", "autotest.fsmp"):
            continue
        data = json.loads((run / f"step-{i:03}.json").read_bytes())["result"]
        actor, sample = data["actor"], data["sample"]
        key = actor["runtimeHandle"], actor["cell"], sample["lifecycleEpoch"]
        require(args["request"]["targetFormId"] == actor["form"] == 20 and all(key)
                and identity in (None, key), "Unexpected actor or epoch")
        identity = key
        if args["extension"] == "autotest.geometry":
            actual = data["geometry"]["rootWorld"]["scale"]
            require(scale in (None, actual) and np.isfinite(actual) and actual > 0., "Unstable actor scale")
            scale = actual
            geometry += 1
            continue
        fs = data["fsmp"]
        require(args["version"] == data["providerVersion"] == "1.0.1" and fs["ready"], "Wrong provider")
        if fs["status"] == "armed" and not observed:
            continue
        require(fs["status"] == "observed" and not (fs["truncated"] or fs["droppedCallbacks"]
                or fs["unresolvedBodies"] or fs["diagnostic"]), "Incomplete stock-engine observation")
        tick = (sample["sequence"], sample["producerMonotonicNs"], fs["step"])
        require(all(x > y for x, y in zip(tick, previous)), "Stale solver window")
        previous = tick
        bodies = {b["bodyIndex"]: b for b in fs["bodies"]}
        links = {(unprefix(j["a"]["node"]), unprefix(j["b"]["node"])): j for j in fs["constraints"]}
        require(len(bodies) == len(fs["bodies"]) == len(offsets) == fs["bodyCount"]
                and {unprefix(b["node"]) for b in bodies.values()} == offsets.keys()
                and len(links) == len(fs["constraints"]) and links.keys() == predicted.keys(), "Different bindings")
        require(scale is not None and all(b["shape"]["kind"] == "empty" and
                (b["shape"]["localScaling"] == [scale]*3 or
                 scale == 1 and b["shape"]["localScaling"] == [0]*3) for b in bodies.values()), "Body scale")
        observed.extend(verify_joint(j, bodies, predicted[k], offsets, key[0], scale) for k, j in links.items())
    require(geometry > 1 and len(observed) == 11 * len(predicted), "Incomplete fixture")
    return dict(run=run.name, scale=scale, joints=len(predicted), observations=len(observed),
                maxima={k: max(row[k] for row in observed) for k in observed[0]})


def frame_view(bench, browser, folder, nif, count, *, hkx=None, contacts=None):
    bench.cfg.set("collidersFollowParts", False)
    expected, _ = inspect_editor(bench, nif, count, hkx=hkx)
    rows = bench.physics_envelopes("fsmp")["records"]
    model = [{"origin": r.get("world_origin") or r["mesh_guide"]["origin"],
              "frames": (r.get("attachment_setup") or r)["setup_node_joint_frames"]} for r in rows]
    return browser_check(bench, browser, folder, expected, fsmp=model, contacts=contacts)


def check(variant, profile, skeleton, receipt, browser=None):
    plan = json.loads(FIXTURES.read_bytes())
    run, pins = verified_run(receipt, "se")
    fixture, option = plan["werewolf"], plan["fsmp"][variant]
    for path, pin in plan["provider"].items():
        require(pins.get(path.lower()) == pin, "Unexpected provider or engine")
    xml, mesh = profile / option["xmlPath"], profile / option["meshPath"]
    nif, hkx = skeleton / "skeleton.nif", skeleton / "skeleton.hkx"
    for file, path, pin in ((nif, fixture["folder"] + nif.name, fixture["skeleton"]),
                            (hkx, fixture["folder"] + hkx.name, fixture["hkx"]["se"]),
                            (xml, option["xmlPath"], option["xml"]), (mesh, option["meshPath"], option["mesh"])):
        require(digest(file) == pins.get(path.lower()) == pin, "Different input " + path)
    with TemporaryDirectory() as temp:
        bench = MorphBench(Config(Path(temp) / "settings.json"))
        bench.open(mesh, "", nif)
        require(bench.rig.ragdoll.source_sha256 == digest(hkx) and bench.rig.source_sha256 == digest(nif)
                and bench.model.source_sha256 == digest(mesh), "Unexpected editor sources")
        bench.physics_replace(parse_document("fsmp", xml.read_bytes().decode("utf8"), source_name=xml.name))
        require(bench.physics_export("fsmp").encode() == xml.read_bytes(), "Lossy export")
        result = dict(profile=mesh.name, **replay(run, bench, centres(xml)))
        if browser:
            result["hiddenByPartFilter"] = sorted(set(bench.rig.bodies) - set(bench.visible_collider_bones()))
            result["browser"] = frame_view(bench, browser, Path(temp), nif, fixture["count"])
        return result


if __name__ == "__main__":
    print(json.dumps(check(args.variant, args.profile, args.skeleton, args.managed, args.browser), indent=2))
