"""Repeat the hand geometry check with local licensed assets, without a game or a profile."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

import numpy as np

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures/hand-physics"
APPLICATION = HERE.parents[1] / "main/application"

if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=("3BA", "HIMBO-SE", "HIMBO-VR"))
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--browser", type=Path, help="Also check a private headless Chromium with Node 22+")
    parser.add_argument("--application", type=Path, help="Test an extracted Morphbench/app with its own Python")
    args = parser.parse_args()
    if args.application:
        APPLICATION = args.application.resolve()
        if not (APPLICATION / "morphbench/__init__.py").is_file():
            parser.error("Expected an application directory containing morphbench/__init__.py")

sys.path.insert(0, str(APPLICATION))
from engines import RF11, RF12, require
from scenario import HANDS
from morphbench import Config, MorphBench
from morphbench.common.model import load_nifly, open_nif
from morphbench.physics.havok.ragdoll import _Packfile
from morphbench.physics.document import parse_document
from morphbench.physics.workspace import PhysicsWorkspace


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def transform(frame, points):
    rotation = np.array([list(row) for row in frame.rotation])
    return np.asarray(frame.translation) + frame.scale * (points @ rotation.T)


def world(node, points):
    seen = set()
    while node:
        require(node.id not in seen, "Cycle in skeleton")
        seen.add(node.id)
        points = transform(node.transform, points)
        node = node.parent
    return points


def finger_reference(hkx, cfg):
    """RF12 relative to RF11 in this fixture's animation skeleton, before actor scale."""
    load_nifly(cfg)
    from pyn import havok_packfile as havok
    pack = _Packfile(hkx, hkx.read_bytes(), havok)
    rag, = [pack.ragdoll_skeleton(obj) for obj in pack.objects("hkaRagdollInstance")]
    require(rag in pack.objects("hkaSkeleton"), "Missing ragdoll skeleton")
    anim, = [obj for obj in pack.objects("hkaSkeleton") if obj != rag]
    names = pack.bones(anim)
    require(names.count(RF11) == names.count(RF12) == 1, "Ambiguous or missing finger bones")
    # hk_2010: adjacent hkArrays of parents, bones and local hkQsTransforms.
    bones = anim + pack.at.skeleton_bones
    width = pack.at.ptr + 8
    parents, n = pack._array(bones - width)
    poses, m = pack._array(bones + width)
    require(parents is not None and poses is not None and n == len(names) == m,
            "Missing or incomplete animation reference pose")
    i = names.index(RF12)
    require(pack._i16(parents + 2*i) == names.index(RF11), "Unexpected RF12 animation parent")
    at = poses + 48*i
    require(abs(np.linalg.norm(pack._floats(at + 16, 4)) - 1) < 1e-5
            and np.allclose(pack._floats(at + 32, 3), 1, atol=1e-5, rtol=0),
            "Expected a unit finger rotation and scale")
    local = pack._transform(at)
    require(np.isfinite(local).all(), "Invalid RF12 reference transform")
    # The fixture uses rigid frames. Remove float32 scale noise from the rotation.
    local[:3, :3] /= np.linalg.norm(local[:3, :3], axis=0)
    return local


def finger_setup(bench, hkx, joint):
    """Compare the two predictions for MBHand.xml, leaving the displayed NIF pose intact."""
    rig = bench.rig
    parent = rig.parents[RF12]
    require(parent == RF11 or (rig.parents.get(parent) == RF11
                               and np.allclose(rig.matrices[parent], rig.matrices[RF11], atol=1e-5, rtol=0)),
            "Unexpected transform between the two NIF finger nodes")
    reference = finger_reference(hkx, bench.cfg)
    doc = PhysicsWorkspace(parse_document("fsmp", bench.physics_export("fsmp"), source_name="MBHand.xml"))
    predicted, = doc.envelopes({RF11: np.eye(4).tolist(), RF12: reference.tolist()})["records"]

    def local_a(row):
        frames = row["rest_node_joint_frames"]
        require(frames["a"]["body"] == RF11 and frames["b"]["body"] == RF12
                and np.allclose(frames["b"]["matrix"], np.eye(4), atol=1e-6),
                "Expected the MBHand identity frameInB")
        return np.asarray(frames["a"]["matrix"])

    nif, hk = local_a(joint), local_a(predicted)
    require(np.allclose(hk, reference, atol=1e-6, rtol=0), "Incorrect reference joint projection")
    rot = nif[:3, :3] / np.linalg.norm(nif[:3, :3], axis=0)
    turn = rot.T @ hk[:3, :3]
    sine = np.linalg.norm(turn - turn.T) / np.sqrt(8)
    return dict(nifA=nif.tolist(), hkxA=hk.tolist(), shiftGU=float(np.linalg.norm(hk[:3, 3] - nif[:3, 3])),
                turnDeg=float(np.degrees(np.arctan2(sine, (np.trace(turn) - 1) / 2))))


def skin(shape, nodes):
    """Direct weighted sums on the raw shape, independent of the preview palette."""
    raw = np.asarray(shape.verts, dtype=float)
    result, totals = np.zeros_like(raw), np.zeros(len(raw))
    indices = {}
    for name, entries in shape.bone_weights.items():
        if not entries:
            continue
        ids, weights = zip(*entries)
        idx = indices[name] = np.asarray(ids)
        local = transform(shape.get_shape_skin_to_bone(name), raw[idx])
        np.add.at(result, idx, world(nodes[name], local) * np.asarray(weights)[:, None])
        np.add.at(totals, idx, weights)
    require((totals > 0).all(), "Unweighted vertices in hand fixture")
    return result / totals[:, None], indices


def browser_check(chrome, tmp, mesh, rig, plan, files, points, vertices, pivot):
    """Repeat the hand oracle through the browser, using a temporary plugin and private files."""
    import subprocess
    from zipfile import ZipFile
    from morphbench.gui.serve import WebServer
    from morphbench.journal import Journal

    plugins = tmp / "plugins"
    plugins.mkdir()
    with ZipFile(plugins / "sdk-check.zip", "x") as archive:
        for path in (HERE.parent / "integration/fixtures/sdk-check").iterdir():
            archive.write(path, path.name)
    root = tmp / "models"
    root.mkdir()
    source = root / mesh.name
    shutil.copyfile(mesh, source)
    cfg = Config(tmp / "browser.json")
    cfg.set("addonDirectory", str(plugins))
    cfg.set("collidersFollowParts", True)
    bench = MorphBench(cfg)
    bench.open(source, "", rig)
    bench.workspace_mode("colliders")
    actions = [dict(method="collider_set", args=[name, 0, plan["capsules"][name]]) for name in HANDS]
    exports = {"cbpc": "CBPCollisionConfig.txt", "fsmp": "MBHand.xml"}
    for kind, name in exports.items():
        doc = parse_document(kind, files[kind].read_bytes().decode(), source_name=name)
        actions.append(dict(method="physics_replace", args=[doc]))
    actions.extend([dict(method="physics_weight", args=[100]), dict(method="workspace_mode", args=["physics"])])
    workspace = dict(format="morphbench-workspace", version=1, source=bench.workspace_source(), actions=actions,
                     physicsView=dict(kind="fsmp", layers=dict(havok=True, cbpc=True, fsmp=True)))
    (tmp / "hands.json").write_text(json.dumps(workspace), encoding="utf-8")
    reference = dict(vertices=vertices, cbpc=points, pivot=pivot.tolist(), capsules=plan["restCapsules"])
    server = WebServer(bench, root=root, host="127.0.0.1", port=0, with_morphs=False, journal=Journal()).start()
    try:
        result = subprocess.run(["node", str(HERE / "verify_browser.mjs"), str(chrome), server.url, str(tmp)],
                                input=json.dumps(reference), text=True, check=True, stdout=subprocess.PIPE, timeout=110)
    finally:
        server.stop()
    out = tmp / "out"
    require(digest(out / "morphbench-skeleton.nif") == plan["outputSkeletonSha256"], "Browser NIF mismatch")
    recipe = json.loads((out / "morphbench-workspace.json").read_bytes())
    fresh = MorphBench(cfg)
    fresh.open(source, "", rig)
    fresh.workspace_replay(fresh.workspace_actions(recipe, require_source=True))
    for kind, name in exports.items():
        require(fresh.physics_export(kind).encode() == (out / name).read_bytes() == files[kind].read_bytes(), name)
    return json.loads(result.stdout)


def check(family, inputs, tmp, browser=None):
    plan = json.loads((FIXTURES / "hands.json").read_bytes())[family]
    female = family == "3BA"
    rig = inputs / ("skeleton_female.nif" if female else "skeleton.nif")
    hkx = rig.with_suffix(".hkx")
    meshes = [inputs / (("female" if female else "male") + f"hands_{i}.nif") for i in (0, 1)]
    require(digest(rig) == plan["skeletonSha256"] and digest(hkx) == plan["hkxSha256"], "Wrong NIF/HKX pair")
    hashes = list(map(digest, meshes))
    require(hashes in (plan["handsSha256"], plan["boundSha256"]), "Wrong or mixed hand meshes")
    cfg = Config(tmp / "morphbench.json")
    reader = load_nifly(cfg)
    skeleton = open_nif(reader, rig)
    nodes = skeleton.nodes
    errors = {}

    def compare(label, measured, expected):
        measured, expected = np.asarray(measured), np.asarray(expected)
        require(measured.shape == expected.shape, label)
        error = float(np.max(np.abs(measured - expected)))
        require(error < 0.00005, f"{label} error {error} GU")
        errors[label] = max(error, errors.get(label, 0.0))

    centres = []
    bench = MorphBench(cfg)
    for path in meshes:
        bench.open(path, "", rig)
        source = open_nif(reader, path)
        shape, = [sh for sh in source.shapes if sh.verts]
        vertices, indices = skin(shape, nodes)
        compare("skin", bench.skin_vertices(shape.name), vertices)
        centres.append({n: vertices[ids].mean(axis=0) for n, ids in indices.items()})

    for name in HANDS:
        bench.collider_set(name, 0, plan["capsules"][name])
    output = tmp / rig.name
    bench.collider_save(output)
    require(digest(output) == plan["outputSkeletonSha256"], "Edited skeleton bytes differ")
    shutil.copyfile(hkx, output.with_suffix(".hkx"))
    bench.open(meshes[1], "", output)
    for name in HANDS:
        cap, = [c for c in bench.rig.world_capsules() if c.bone == name]
        compare("havok", np.r_[cap.p1, cap.p2, cap.radius], plan["restCapsules"][name])

    files = {"fsmp": FIXTURES / "MBHand.xml", "cbpc": FIXTURES / f"CBPCollisionConfig-{family.split('-')[0]}.txt"}
    for kind, file in files.items():
        bench.physics_replace(parse_document(kind, file.read_bytes().decode(), source_name=file.name))
    for kind, file in files.items():
        require(bench.physics_export(kind).encode() == file.read_bytes(), file.name)

    pivot = world(nodes[RF12], np.zeros(3))
    preview = bench.physics_envelopes("fsmp")
    joint, = preview["records"]
    setup = finger_setup(bench, hkx, joint)
    info = preview["fsmp_reference"]
    require(info["state"] == "ready" and info["sha256"] == digest(hkx), "Unverified HKX input")
    # Cross-check the public API against the separately decoded RF12 local, not the
    # displayed rest pivot. The fixture has an identity helper and identity frameInB.
    actual = joint["setup_node_joint_frames"]
    compare("setupA", actual["a"]["matrix"], setup["hkxA"])
    compare("setupB", actual["b"]["matrix"], np.eye(4))
    marker = joint["setup_on_nif"]
    require(marker["side"] == "a", "Expected the derived marker in RF11")
    compare("setupMarker", marker["origin"], world(nodes[RF11], np.asarray(setup["hkxA"])[:3, 3]))
    compare("setupShift", marker["shift_gu"], setup["shiftGU"])
    require(abs(marker["turn_deg"] - setup["turnDeg"]) < .00005, "Wrong setup rotation")
    compare("fsmp", joint["world_origin"], pivot)
    for side in ("a", "b"):
        ref = joint["rest_node_joint_frames"][side]
        compare("fsmp", world(nodes[ref["body"]], np.array(ref["matrix"])[:3, 3]), pivot)
    require(np.linalg.norm(vertices[indices[RF12]] - pivot, axis=1).min() < 2.5, "FSMP pivot off hand")

    pairs = re.findall(r"\[(NPC [^\]]+\])\]\s+([-\d,.]+) \| ([-\d,.]+)", files["cbpc"].read_text(encoding="utf-8"))
    require(len(pairs) == 12, "Expected twelve CBPC spheres")
    points = {}
    for t in (0, .5, 1):
        points[int(100 * t)] = []
        bench.physics_weight(100 * t)
        contacts = bench.physics_envelopes("cbpc")["records"]
        require(len(contacts) == len(pairs), "Missing CBPC records")
        for row, (name, lo, hi) in zip(contacts, pairs, strict=True):
            require(row["node"] == name and row["status"] == "resolved", name)
            local = (1 - t) * np.fromstring(lo, sep=",") + t * np.fromstring(hi, sep=",")
            centre = world(nodes[name], local[:3])
            points[int(100 * t)].append(centre.tolist())
            radius = np.linalg.norm(world(nodes[name], local[:3] + [local[3], 0, 0]) - centre)
            compare("cbpc", row["world_endpoints"][0], np.r_[centre, radius])
            compare("mesh", centre, (1 - t) * centres[0][name] + t * centres[1][name])
    evidence = bench.physics_evidence()
    require(evidence["offlineChecks"]["cbpcSpatialFit"] == "authored_rest_preview"
            and all(evidence["runtimeChecks"][k] == "unverified"
                    for k in ("affectedNodeRegistration", "handContact", "cbpcEventPoseAlignment")),
            "The file preview cannot confirm in-game activation or event timing")
    report = dict(family=family, bound=hashes == plan["boundSha256"], maxErrorGU=errors, fsmpSetup=setup)
    if browser:
        report["browser"] = browser_check(browser, tmp, meshes[1], rig, plan, files, points,
                                          {shape.name: vertices.ravel().tolist()}, pivot)
    require(digest(rig) == plan["skeletonSha256"] and digest(hkx) == plan["hkxSha256"]
            and list(map(digest, meshes)) == hashes, "Input changed")
    return report


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(check(args.family, args.inputs.resolve(), Path(folder), args.browser), indent=2))
