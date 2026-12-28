"""Compare a 3BA pose and a separately qualified lighting palette with Havok."""
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from engines import pose_window, require
from scenario import ACTORS, HANDS
from verify_hands import Config, MorphBench, digest
from morphbench.common.frames import valid_skin_frames


def matrix(frame):
    require(np.shape(frame["rotation"]) == (3, 3) and np.shape(frame["translation"]) == (3,)
            and frame.get("scale", 1) > 0, "Invalid pose dimensions or scale")
    result = np.eye(4)
    result[:3, :3] = np.asarray(frame["rotation"]) * frame.get("scale", 1)
    result[:3, 3] = frame["translation"]
    require(np.isfinite(result).all(), "Nonfinite transform")
    return result


def topology(triangles):
    """Autotest triangle fingerprint, preserving winding and the original vertex IDs."""
    faces = []
    for face in triangles:
        a, b, c = map(int, face)
        faces.append(min((a, b, c), (b, c, a), (c, a, b)))
    value = 14695981039346656037
    for byte in np.asarray(sorted(faces), dtype="<u2").tobytes():
        value = ((value ^ byte) * 1099511628211) & 0xffffffffffffffff
    return f"{value:016x}"


def checked_window(data):
    g = data["geometry"]
    window = g["window"]
    inner = data["poseWindow"]
    state = pose_window(data)
    outer = pose_window(dict(data, poseWindow=window))
    require(g["sameFrameHavok"] is True and state is not None and state == outer
            and window["startNs"] <= inner["startNs"] < inner["endNs"] <= window["endNs"],
            "Separate pose or frame windows")
    return state


def skin_weights(shape, names):
    weights = np.zeros((len(shape.verts), len(names)))
    for j, name in enumerate(names):
        for i, w in shape.bones[name].weights.items():
            weights[i, j] = w
    return weights


def checked_palette(g, shape, names):
    """Require the exact NIF binding and leave missing transform slots out of the result."""
    bones = g["bones"]
    require(g["boneCount"] == len(bones) == len(names), "Different skin bone count")
    palette = {}
    missing = set(g.get("missingBoneNodes", ()))
    absent = missing | set(g.get("missingBoneWorldTransforms", ()))
    require(absent <= set(range(len(bones))) and g["skinStatus"] == ("partial" if absent else "available")
            and g.get("transformCount", len(bones)) == len(bones) - len(absent), "Invalid bone slots")
    for index, (name, b) in enumerate(zip(names, bones, strict=True)):
        require(b["index"] == index and b["name"] == (None if index in missing else name)
                and np.array_equal(matrix(b["skinToBone"]), shape.skin_to_bone[name]),
                "Different binding")
        if index in absent:
            require(b["world"] is None and b["skinToWorldRows"] is None, "Ambiguous bone owner")
            continue
        world = palette[name] = matrix(b["world"])
        expected = world[:3] @ shape.skin_to_bone[name]
        require(b["nodeWorldMatches"] is True and np.shape(b["skinToWorldRows"]) == (12,) and np.allclose(
            expected.ravel(), b["skinToWorldRows"], rtol=0, atol=.005), "Different skin frame")
    return palette


def check_stream(g, ids, raw, weights, signature):
    """Accept a single complete identity partition in the pinned fixtures."""
    match, = g["matches"]
    part, = g["partitions"]
    n = len(raw)
    require(match["skinned"] and not match["dynamic"]
            and g["topologyStatus"] == "available" and match["vertexCount"] == part["vertices"] == n
            and match["triangleCount"] == part["triangles"] == g["topology"]["triangleCount"]
            and g["topology"]["directFNV64"] == g["topology"]["mappedFNV64"] == signature
            and part["boneMap"] == list(range(weights.shape[1])) and part["selectedLocalRows"] == ids
            and g["stream"]["indexSpace"] == "runtime_global", "Different mesh topology or partition")
    rows = g["vertices"]
    require(g["vertexStatus"] == "available" and 0 < len(set(ids)) == len(ids) == g["vertexSamples"]
            and [r["index"] for r in rows] == ids and all(type(i) is int and 0 <= i < n for i in ids),
            "Missing or ambiguous vertex sample")
    require(np.array_equal(raw[ids], [r["cpuPosition"] for r in rows]), "Different vertex coordinates")
    live = np.zeros_like(weights[ids])
    for i, row in enumerate(rows):
        bits = row["halfBits"]
        require(len(bits) == len(row["boneIndices"]) == 4 and all(type(x) is int and 0 <= x < 65536 for x in bits),
                "Invalid packed skin sample")
        decoded = np.asarray(bits, dtype=np.uint16).view(np.float16)
        require(np.array_equal(decoded, row["weights"]) and np.isfinite(decoded).all()
                and (decoded >= 0).all() and decoded.sum() > 0, "Invalid packed weights")
        for index, weight in zip(row["boneIndices"], decoded, strict=True):
            if weight:
                require(type(index) is int and 0 <= index < live.shape[1] and not live[i, index],
                        "Invalid skin bone index")
                live[i, index] = weight
    require(np.array_equal(live, weights[ids]), "Different skin weights")


def capsule_samples(vertices, ends, radius):
    """Signed distances and closest positions along the segment, from 0 to 1."""
    a, b = ends
    v = b - a
    require(0 < v @ v < np.inf and 0 < radius < np.inf and len(vertices)
            and np.isfinite(vertices).all(), "Invalid capsule geometry")
    diff = vertices - a
    position = np.clip((diff @ v) / (v @ v), 0, 1)
    return np.linalg.norm(diff - np.outer(position, v), axis=1) - radius, position


def median_gap(vertices, ends, radius):
    distances, _ = capsule_samples(vertices, ends, radius)
    return float(np.median(distances))


def hand_gaps(points, body, offset, scale):
    """Change only the origin or only the orientation, keeping the very same palm and shape."""
    node = body["nodeWorld"]
    placement = matrix(dict(node, scale=scale)) @ offset
    shape = body["shape"]
    local = np.asarray([shape["localA"], shape["localB"]])  # already scaled by the actor
    bound = local @ (placement[:3, :3] / scale).T + placement[:3, 3]
    actual = np.asarray([shape["a"], shape["b"]])
    shift = np.asarray(body["bodyWorld"]["translation"]) - placement[:3, 3]
    cases = dict(bound=bound, translationOnly=bound + shift, rotationOnly=actual - shift, measured=actual)
    return dict(originDelta=float(np.linalg.norm(shift)),
                **{key: median_gap(points, ends, shape["radiusGameUnits"]) for key, ends in cases.items()})


def arm_offsets(rig, bodies, hand, scale):
    """Compare origins along the arm and the shoulder pivot in the chest's own frame."""
    side = hand.split()[1]
    spine = "NPC Spine2 [Spn2]"
    upper = f"NPC {side} UpperArm [{side}Uar]"
    elbow = f"NPC {side} Forearm [{side}Lar]"
    scene, live, delta = {}, {}, {}
    for key in (spine, upper, elbow, hand):
        # The 3BA hands have a visual child scale, whereas the rigid bodies use actor scale.
        node = matrix(dict(bodies[key]["nodeWorld"], scale=scale))
        scene[key] = node @ rig.ragdoll.offset(key)
        live[key] = matrix(bodies[key]["bodyWorld"])
        delta[key] = live[key][:3, 3] - scene[key][:3, 3]

    def relative(chest, arm):
        return chest[:3, :3].T @ (arm[:3, 3] - chest[:3, 3])

    reference = relative(rig.body_matrix(spine), rig.body_matrix(upper)) * scale
    physical = relative(live[spine], live[upper])
    animated = relative(scene[spine], scene[upper]) / scale
    return dict(chestDelta=float(np.linalg.norm(delta[spine])),
                upperArmDelta=float(np.linalg.norm(delta[upper])),
                forearmDelta=float(np.linalg.norm(delta[elbow])),
                wristAfterUpperArmShift=float(np.linalg.norm(delta[hand] - delta[upper])),
                physicalShoulderFromRest=float(np.linalg.norm(physical - reference)),
                animatedShoulderFromRest=float(np.linalg.norm(animated - reference)),
                shoulderDifference=float(np.linalg.norm(physical - animated)))


def pass_palette(event, arm, pose, observation):
    """A readback belongs to the preceding arm on this same mesh and actor."""
    frame = pose["window"]["frameBefore"]
    mesh, = pose["matches"]
    current, = observation["matches"]
    require(event["id"] == arm["armedId"] and event["id"] > 0 and event["armedFrame"] == arm["armedFrame"] == frame
            and all(current[k] == mesh[k] for k in ("name", "path", "vertexCount", "triangleCount"))
            and event["source"] == "BSLightingShader.SetupGeometry..RestoreGeometry"
            and event["stage"] == "end_of_lighting_pass", "Wrong lighting ticket")
    if not all(event[key] is True for key in ("pipelineActivity", "sameFrameHavok", "paletteMatchesCache")):
        return None
    ia, stats, vs = event["ia"], event["stats"], event["palette"]
    require(event["status"] == "pass_observed" and event["clock"] == "steady_clock"
            and event["sameFrameAsArm"] is True and pose["sameFrameHavok"] is True
            and frame == pose["window"]["frameAfter"] == event["frameBefore"] == event["frameAfter"] == vs["cacheFrame"]
            and pose["window"]["endNs"] <= event["armedNs"] <= event["startNs"] < event["endNs"]
            <= observation["window"]["startNs"], "Different lighting frame")
    count = len(pose["bones"])
    require(ia["vertexMatch"] is True and ia["indexMatch"] is True and ia["stride"] == pose["stream"]["stride"]
            and ia["topology"] == 4 and ia["indexOffset"] == ia["vertexOffset"] == 0
            and stats["status"] == vs["status"] == "available" and stats["vsInvocations"] > 0
            and type(event["stereoEnabled"]) is bool and event["view"] == ("stereo" if event["stereoEnabled"] else "mono")
            and stats["iaPrimitives"] == mesh["triangleCount"] * (2 if event["stereoEnabled"] else 1)
            and stats["iaVertices"] == 3 * stats["iaPrimitives"]
            and vs["source"] == "VSGetConstantBuffers1" and vs["slot"] == 10 and vs["offset16"] >= 0
            and vs["length16"] >= 3 * count and 16 * (vs["offset16"] + 3 * count) <= vs["bufferBytes"],
            "Missing lighting inputs")
    palette = np.asarray(vs["rawFloat12"], dtype=float)
    require(palette.shape == (count, 12) and np.isfinite(palette).all(), "Invalid pass palette")
    return palette.reshape(-1, 3, 4)


class HandMotion:
    def __init__(self, fixture, config, result):
        pins = result["preparedInputsAtDispatch"]["stagedPlugins"]

        def staged(filename):
            item, = [x for x in config["staged_plugins"] if x["destination"].endswith("/" + filename)]
            pin, = [x for x in pins if Path(x["destination"]) == Path(config["overwrite"]) / item["destination"]]
            path = Path(item["source"])
            require(pin["sha256"] == item["sha256"] == digest(path), "Staged input changed")
            return path

        mesh = staged("femalehands_1.nif")
        require(digest(mesh) in (fixture["handsSha256"][1], fixture["boundSha256"][1]), "Unknown 3BA hands")
        self.capsules, self.rigs, self.rows, self.starts = {}, {}, [], {}
        self.pending = {}
        for actor, variant in zip(ACTORS, ("control", "marker"), strict=True):
            skeleton = staged(variant + "/skeleton_female.nif")
            hkx = staged(variant + "/skeleton_female.hkx")
            require(digest(hkx) == fixture["hkxSha256"], "Wrong HKX for this rig")
            with TemporaryDirectory() as scratch:
                bench = MorphBench(Config(Path(scratch) / "morphbench.json"))
                bench.open(mesh, "", skeleton)
                bench.open_ragdoll(hkx)
            rig = self.rigs[actor] = bench.rig
            require(rig.ragdoll is not None, "Missing HKX offsets")
            self.capsules[actor] = fixture["capsules"]
            if variant == "marker":
                require(digest(skeleton) == fixture["markerSkeletonSha256"], "Wrong marker skeleton")
            if variant == "control":
                self.original = digest(skeleton) == fixture["skeletonSha256"]
                require(self.original or digest(skeleton) == fixture["outputSkeletonSha256"],
                        "Unknown control skeleton")
                if self.original:
                    self.capsules[actor] = {n: dict(p1=c.p1.tolist(), p2=c.p2.tolist(), radius=c.radius)
                                            for n in HANDS for c in rig.bodies[n].capsules}
        self.shape = bench.model.shape("Hands")
        self.names = list(self.shape.skin_to_bone)
        self.signature = topology(self.shape.tris)
        self.weights = skin_weights(self.shape, self.names)
        pure = np.count_nonzero(self.weights, axis=1) == 1
        self.palms = {n: np.flatnonzero(pure & (self.weights[:, self.names.index(n)] == 1)) for n in HANDS}
        require(all(len(palm) == 33 for palm in self.palms.values()), "Different palm selection")

    def replay(self, g):
        palette = checked_palette(g, self.shape, self.names)
        if len(palette) != len(self.names):
            # Keep the full-palette API strict. Only evaluate vertices entirely owned
            # by an observed hand. Missing finger slots cannot contribute to these.
            require(all(n in palette for n in self.palms)
                    and valid_skin_frames(np.asarray(list(palette.values()))), "Missing or invalid palm transform")
            vertices = np.full_like(self.shape.verts, np.nan, dtype=float)
            for name, indices in self.palms.items():
                frame = palette[name] @ self.shape.skin_to_bone[name]
                vertices[indices] = self.shape.verts[indices] @ frame[:3, :3].T + frame[:3, 3]
        else:
            require(self.shape.pose_map(palette) is not None, "Incomplete skin palette")
            vertices = self.shape.posed(self.shape.verts, palette)
        witness = [r for r in g["vertices"] if np.isfinite(vertices[r["index"]]).all()]
        expected = np.asarray([r["predictedWorld"] for r in witness], dtype=float)
        require(expected.shape == (len(witness), 3) and np.isfinite(expected).all(), "Missing skin prediction")
        error = np.linalg.norm(vertices[[r["index"] for r in witness]] - expected, axis=1).max()
        return palette, vertices, len(witness), float(error)

    def observe(self, step, selection, data, bodies, scale):
        local = data["actor"]["localId"]
        g = data["geometry"]
        state = checked_window(data)
        identity = data["actor"]["form"] - ACTORS[0] + 0x802
        require(g["status"] == "available" and g["matchCount"] == 1
                and g["matches"][0]["triangleCount"] == len(self.shape.tris)
                and g["perspective"] == "third-person" and g["origin"] == "engine_world"
                and g["units"] == "skyrim_engine_units" and g["rotationConvention"] == "row_major_times_column"
                and f"(00000D6C)[1]/ ({identity:08X}) [100%]" in g["matches"][0]["name"],
                "Wrong shape or space")
        ids = selection["indices"]
        require(all(set(i).issubset(ids) for i in self.palms.values()), "Incomplete palm sample")
        check_stream(g, ids, self.shape.verts, self.weights, self.signature)
        palette, vertices, count, error = self.replay(g)
        frame = data["producerFrame"]
        age = g["skinFrameID"]
        row = dict(step=step, actor=local, frame=frame, state=state, vertexSamples=len(ids),
                   checkedPredictions=count, cpuSkin=g["skinStatus"], transforms=len(palette),
                   cacheAge=None if age in (None, 0xffffffff) else frame - age, maxSkinError=error)
        self.rows.append(row)
        if "lighting" in g:
            self.lighting(row, g, bodies)
        height = g["rootWorld"]["translation"][2]
        if abs(height - self.starts.setdefault(local, height)) > 150:
            row["excluded"] = "outside_scene_height"
            return
        require(error < .01, "Skin reprojection differs from normalized CPU prediction")
        if any(b["membership"] != "cell_world" for b in bodies.values()):
            return
        rig = self.rigs[local]
        row["hands"] = {}
        for name, palm in self.palms.items():
            require(np.array_equal(palette[name], matrix(bodies[name]["nodeWorld"])), "Different hand frame")
            row["hands"][name] = hand_gaps(vertices[palm], bodies[name], rig.ragdoll.offset(name), scale)
            row["hands"][name].update(arm_offsets(rig, bodies, name, scale))

    def lighting(self, row, g, bodies):
        lighting = g["lighting"]
        prior = self.pending.pop(row["actor"], None)
        if lighting.get("armedId") is not None:
            self.pending[row["actor"]] = row, g, bodies
        event = lighting.get("previous")
        if event is None:
            return
        require(prior is not None, "Unpaired lighting event")
        sample, pose, previous_bodies = prior
        palette = pass_palette(event, pose["lighting"], pose, g)
        sample["lighting"] = dict(status=event["status"], readAtStep=row["step"], qualified=palette is not None)
        if palette is None:
            return
        changed = [name for name, b, m in zip(self.names, pose["bones"], palette, strict=True)
                   if b["skinToWorldRows"] is not None and not np.array_equal(b["skinToWorldRows"], m.ravel())]
        sample["lighting"].update(view=event["view"], changed=changed, passEnum=event["passEnum"],
                                  psInvocations=event["stats"]["psInvocations"])
        for name, item in sample.get("hands", {}).items():
            i = self.names.index(name)
            if name in changed:
                continue
            # Unit weights: no assumptions about renormalization of half-float blends.
            raw = self.shape.verts[self.palms[name]]
            palm = raw @ palette[i, :, :3].T + palette[i, :, 3]
            cap = previous_bodies[name]["shape"]
            item["vsInputGap"] = median_gap(palm, np.asarray([cap["a"], cap["b"]]), cap["radiusGameUnits"])

    def report(self):
        require({r["actor"] for r in self.rows if "hands" in r} == set(ACTORS), "No attached CPU comparison")
        # Keep missing render observations distinct from a genuine zero gap.
        pairs = [hand for row in self.rows if row.get("lighting", {}).get("qualified")
                 for hand in row.get("hands", {}).values() if "vsInputGap" in hand]
        summary = None
        if pairs:
            gaps = [h["vsInputGap"] for h in pairs]
            errors = {key: [abs(h["vsInputGap"] - h[key]) for h in pairs]
                      for key in ("bound", "rotationOnly", "translationOnly", "measured")}
            summary = dict(palms=len(pairs), minGapGU=min(gaps), maxGapGU=max(gaps),
                           maxCpuVsInputGU=max(errors["measured"]),
                           medianErrorGU={key: float(np.median(v)) for key, v in errors.items()})
        return dict(source="cpu_pose_reconstruction", lightingSource="vertex_shader_inputs_when_qualified",
                    pixelVisibilityProven=False, originalControl=self.original, samples=self.rows,
                    lightingComparison=summary)
