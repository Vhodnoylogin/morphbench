"""Independent checks on the native Havok, CBPC and FSMP readouts of the hand scene."""
from collections import defaultdict
from math import acos, degrees, dist, hypot, isclose, isfinite, sumprod
from typing import NamedTuple
from xml.etree import ElementTree

RF11, RF12, RF22 = "NPC R Finger11 [RF11]", "NPC R Finger12 [RF12]", "NPC R Finger22 [RF22]"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pose_window(observed):
    """Attribute knock state only within one complete, stable traversal and outer frame."""
    data = observed.get("poseWindow")
    if data is None:
        require(observed["providerVersion"] == "1.0.0", "Missing pose window")
        return None
    before, after = data["knockStateBefore"], data["knockStateAfter"]
    start, end = data["frameBefore"], data["frameAfter"]
    require(data["source"] == "ActorState::GetKnockState" and data["clock"] == "steady_clock"
            and all(type(x) is int and x >= 0 for x in (before, after, data["startNs"], data["endNs"]))
            and all(x is None or type(x) is int and x > 0 for x in (start, end)), "Invalid pose boundary")
    stable = start is not None and start == end
    complete = bool(observed["bodies"]) and not observed["truncated"]
    consistent = stable and complete and before == after and 0 < data["startNs"] < data["endNs"]
    require(data["frameStable"] is stable and data["knockStateStable"] is (before == after)
            and data["traversalComplete"] is complete and data["consistent"] is consistent
            and (type(data["knockState"]) is int and data["knockState"] == before
                 if consistent else data["knockState"] is None), "Inconsistent pose report")
    if not consistent or observed["producerFrame"] != start:
        return None
    require(data["endNs"] <= observed["sample"]["producerMonotonicNs"], "Pose reported before traversal")
    return before


def axis_angle(bones, nodes=("NPC Head [Head]", "NPC COM [COM ]")):
    """Compare COM-to-head directions independently of hand shapes and global translation."""
    def axis(field):
        head, centre = (bones[node][field]["translation"] for node in nodes)
        vector = [a - b for a, b in zip(head, centre, strict=True)]
        length = hypot(*vector)
        require(len(vector) == 3 and isfinite(length) and length > 0, "Invalid body axis")
        return [v / length for v in vector]

    cosine = sumprod(axis("nodeWorld"), axis("bodyWorld"))
    return degrees(acos(max(-1, min(1, cosine))))


def cbpc(reads, *, actor=20, nodes=("NPC L Finger12 [LF12]",)):
    """Check cumulative delivery windows. No pose or solver timestamp is supplied."""
    require(len(reads) >= 3, "No fresh CBPC observations")
    require(type(actor) is int and actor > 0 and not isinstance(nodes, str) and nodes
            and all(isinstance(n, str) and n for n in nodes)
            and all(r["actor"]["form"] == actor for r in reads), "Different CBPC target")
    start = reads[0]["cbpc"]["windowStartNs"]
    events, end = [], 0
    for i, data in enumerate(reads):
        row, sample = data["cbpc"], data["sample"]
        current, until = row["events"], row["windowEndNs"]
        produced = sample["producerMonotonicNs"]
        require(sample["clock"] == "steady_clock" and row["windowStartNs"] == start
                and all(type(t) is int for t in (row["windowStartNs"], until, produced))
                and end < until <= produced, "Inconsistent CBPC timestamps")
        if i == 0:
            require(start == until and not current, "Expected an empty CBPC window at arming")
            status = "armed"
        else:
            status = "observed" if current else "no_matching_events"
        require(row["moduleLoaded"] and row["sinkReady"] and row["status"] == status
                and row["count"] == row["sequence"] == len(current) and current[:len(events)] == events
                and not (row["dropped"] or row["contentionDropsSinceLoad"] or row["unattributed"]),
                "Incomplete CBPC window")
        for key, event in enumerate(current[len(events):], len(events) + 1):
            require(event["sequence"] == key and type(event["observedNs"]) is int
                    and start <= event["observedNs"] <= until
                    and event["senderForm"] == actor
                    and type(event["callbackFrame"]) is int and event["callbackFrame"] > 0
                    and event["stringArg"] in nodes and isfinite(event["numberArg"])
                    and event["name"].startswith("CBPCPlayerCollision"), "Unattributed or stale CBPC event")
        events, end = current, until
    times = [e["observedNs"] for e in events]
    return dict(scope="callback_delivery", events=len(events), frames=len({e["callbackFrame"] for e in events}),
                windowStartNs=start, windowEndNs=end, windowMs=(end-start)/1e6,
                firstDeliveryNs=min(times, default=None), lastDeliveryNs=max(times, default=None))


def cbpc_probe_window(samples, callbacks, *, actor, node, event_name):
    """Separate sampled gaps from node deliveries in (first, last] on one probe clock."""
    samples = list(samples)
    require(samples and all(type(t) is int and isfinite(gap) for t, gap in samples)
            and all(a[0] < b[0] for a, b in zip(samples, samples[1:])), "Invalid CBPC probe samples")
    start, end = samples[0][0], samples[-1][0]
    deliveries = []
    for stamp, sender, name, target in callbacks:
        require(type(stamp) is int and type(sender) is int, "Invalid CBPC delivery")
        if start < stamp <= end and (sender, name, target) == (actor, event_name, node):
            deliveries.append(stamp)
    # A callback carries neither the probe slot nor the solver time. Never pair it to a pose.
    return dict(overlapSampleUs=[t for t, gap in samples if gap <= 0], deliveryUs=deliveries)


def cbpc_coverage(vertices, geometry, node_world, *, world_scale=None):
    """Check one equal-radius primitive and its skin support in the same captured pose."""
    import numpy as np

    points, shape, frame = (np.asarray(x, dtype=np.float64) for x in (vertices, geometry, node_world))
    require(points.ndim == 2 and points.shape[1] == 3 and len(points) and shape.shape == (7,)
            and shape[6] > 0 and frame.shape == (3, 4)
            and all(np.isfinite(x).all() for x in (points, shape, frame)), "Invalid CBPC geometry")
    basis, origin = frame[:, :3], frame[:, 3]
    determinant = np.linalg.det(basis)
    require(isfinite(determinant) and determinant > 0, "Invalid CBPC receiver frame")
    ends = shape[:6].reshape(2, 3)

    def gap(samples, endpoints, radius):
        a, b = endpoints
        offset, axis = samples - a, b - a
        length2 = axis @ axis
        if length2:
            t = np.clip((offset @ axis) / length2, 0, 1)
            offset -= t[:, None] * axis
        result = float(np.linalg.norm(offset, axis=1).max() - radius)
        require(isfinite(result), "Nonfinite CBPC separation")
        return result

    local = (points - origin) @ np.linalg.inv(basis).T
    result = dict(localMaxGap=gap(local, ends, shape[6]), scaleSource="unavailable",
                  worldRadius=None, worldMaxGap=None)
    if world_scale is not None:
        # The basis already includes scale. VRIK can change its column lengths independently.
        require(isinstance(world_scale, (int, float, np.floating)) and not isinstance(world_scale, bool)
                and isfinite(world_scale) and world_scale > 0,
                "Invalid CBPC node scale")
        radius = float(shape[6] * world_scale)
        result.update(scaleSource="node.world.scale", worldRadius=radius,
                      worldMaxGap=gap(points, ends @ basis.T + origin, radius))
    return result


def body_key(body):
    return body["actor"], body["runtimeHandle"], body["perspective"], body["node"]


def project(frame, point):
    """Rigid transform. Both observers already include actor scale in local lengths."""
    require(len(point) == len(frame["translation"]) == len(frame["rotation"]) == 3, "Wrong dimension")
    return [t + sumprod(row, point) for t, row in zip(frame["translation"], frame["rotation"], strict=True)]


def rigid_rotation(value):
    import numpy as np

    r = np.asarray(value, dtype=float)
    require(r.shape == (3, 3) and np.isfinite(r).all() and np.linalg.det(r) > 0
            and np.max(abs(r.T @ r - np.eye(3))) < 1e-5, "Invalid joint rotation")
    return r


def constraint_scales(scale):
    """Stock FSMP has separate scale powers for lengths, linear and angular springs."""
    require(isfinite(scale) and scale > 0, "Invalid FSMP scale")
    return (("lower", scale, 1), ("upper", scale, 1),
            ("stiffness", scale**3, scale**5), ("damping", 1, 1))


def turn_error(observed, expected):
    """Compare rigid rotations in degrees after removing float32 drift."""
    import numpy as np

    relative = rigid_rotation(observed).T @ rigid_rotation(expected)
    u, _, vt = np.linalg.svd(relative)
    return degrees(acos(float(np.clip((np.trace(u @ vt) - 1) / 2, -1, 1))))


def setup_error(joint, bodies, expected):
    """Measure engine frame offsets in each body's own local coordinates."""
    import numpy as np

    errors, turns, without_hkx = [], [], []
    for side, name in (("a", RF11), ("b", RF12)):
        body = bodies[joint[side]["bodyIndex"]]
        require(body["node"] == name, "Wrong body in the reference comparison")
        scale = np.asarray(body["shape"]["localScaling"], dtype=float)
        require(scale.shape == (3,) and np.isfinite(scale).all() and scale[0] > 0
                and np.allclose(scale, scale[0], rtol=0, atol=1e-6), "Expected uniform positive body scale")
        actual = joint["frameOffset" + side.upper()]
        local = np.asarray(actual["translation"], dtype=float)
        require(local.shape == (3,) and np.isfinite(local).all(), "Invalid frame offset")
        for key, samples in (("rest_node_joint_frames", without_hkx), ("setup_node_joint_frames", errors)):
            frame = expected[key][side]
            pose = np.asarray(frame["matrix"], dtype=float)
            require(frame["body"] == name and pose.shape == (4, 4) and np.isfinite(pose).all()
                    and np.array_equal(pose[3], [0, 0, 0, 1]), "Wrong reference frame")
            samples.append(dist(local, scale[0] * pose[:3, 3]))
        turns.append(turn_error(actual["rotation"], pose[:3, :3]))
    require(max(errors) < .005 and max(turns) < .15, "Disagreement with the HKX joint setup")
    return dict(setupGU=max(errors), rotationDegrees=max(turns), nifOnlyGU=max(without_hkx))


def post_centres(joint, bodies):
    """Bullet Spring2 measures B relative to the joint frame on A, after scaling."""
    import numpy as np

    if not any(k in joint for k in ("frameSource", "frameOffsetA", "frameOffsetB")):
        return None
    require(joint["type"] == 12 and joint.get("frameSource") == "hdtSMP64.PostStep.btGeneric6DofSpring2Constraint"
            and joint.get("linearLimited") == [True]*3 and "frameOffsetA" in joint and "frameOffsetB" in joint,
            "Expected two measured PostStep offsets and three limited axes")
    def anchor(side):
        body = bodies[joint[side]["bodyIndex"]]["post"]
        local = joint["frameOffset" + side.upper()]
        basis = np.eye(3)
        for frame in (body, local):
            require(isinstance(frame, dict), "Missing joint transform")
            basis = basis @ rigid_rotation(frame.get("rotation"))
        return np.asarray(project(body, local["translation"])), basis

    (a, axes), (b, _) = anchor("a"), anchor("b")
    lower, upper = (np.asarray(joint[k][:3], dtype=float) for k in ("lower", "upper"))
    require(lower.shape == upper.shape == (3,) and np.isfinite([lower, upper]).all()
            and (lower <= upper).all(), "Invalid linear bounds")
    local = np.linalg.solve(axes, b - a)
    distance = float(np.linalg.norm(b - a))
    radius = hypot(*np.maximum(abs(lower), abs(upper)))
    require(isfinite(distance) and isfinite(radius) and np.isfinite(local).all(), "Nonfinite joint geometry")
    return dict(centreDistanceGU=distance, outerRadiusGU=radius, radialExcessGU=distance - radius,
                displacementInAGU=local.tolist(), axisExcessGU=np.abs(local - local.clip(lower, upper)).tolist())


class FingerSettings(NamedTuple):
    """Expected RF11–RF12 control, before the game scales distances and mass."""
    radius: float = .98
    mass: float = .055
    lower: tuple = (-.28, -.28, -.28, -.12, -.12, -.12)
    upper: tuple = (.28, .28, .28, .12, .12, .12)
    stiffness: tuple = (1., 1., 1., .5, .5, .5)
    damping: tuple = (.45,) * 6
    inertia: tuple = (.1,) * 3
    body_damping: tuple = (.45, .45)

    @classmethod
    def from_xml(cls, source):
        # Use an independent reader for this particular hand fixture.
        root = ElementTree.fromstring(source)
        body, = root.findall(f"./bone[@name='{RF12}']")
        joint, = root.findall(f"./generic-constraint[@bodyA='{RF11}'][@bodyB='{RF12}']")

        def vector(node, name):
            value, = node.findall(name)
            return tuple(float(value.attrib[axis]) for axis in "xyz")

        def axes(name):
            return vector(joint, "linear" + name) + vector(joint, "angular" + name)

        ref = cls(float(body.findtext("shape/radius")), float(body.findtext("mass")),
                  axes("LowerLimit"), axes("UpperLimit"), axes("Stiffness"), axes("Damping"),
                  vector(body, "inertia"), (float(body.findtext("linearDamping")), float(body.findtext("angularDamping"))))
        require(min(ref.radius, ref.mass, *ref.inertia) > 0 and isfinite(ref.radius) and isfinite(ref.mass)
                and all(isfinite(v) for values in ref[2:] for v in values),
                "Invalid RF12 witness")
        return ref


def inspect_constraint(frame, actor, settings=FingerSettings(), setup=None):
    subject = actor["form"], actor["runtimeHandle"], "third-person"
    bodies = {b["bodyIndex"]: b for b in frame["bodies"]}
    require(len(bodies) == frame["bodyCount"], "Unexpected FSMP body count")
    joints = [c for c in frame["constraints"] if body_key(c["a"]) == subject + (RF11,)
              and body_key(c["b"]) == subject + (RF12,)]
    require(len(joints) == 1 and joints[0]["enabled"], "Expected one active finger constraint")
    joint = joints[0]
    for endpoint in (joint["a"], joint["b"]):
        require(body_key(bodies[endpoint["bodyIndex"]]) == body_key(endpoint), "Wrong constraint body")
    body = bodies[joint["b"]["bodyIndex"]]
    shape = body["shape"]
    scale = shape["localScaling"][0]
    require(isfinite(scale) and scale > 0 and shape["kind"] == "sphere"
            and len(shape["localScaling"]) == 3 and all(isclose(x, scale, abs_tol=1e-5) for x in shape["localScaling"])
            and isclose(shape["radius"], settings.radius*scale, abs_tol=1e-5)
            and isclose(body["mass"], settings.mass*scale**3, abs_tol=1e-5), "Different RF12 mass or radius")
    require(joint["springEnabled"] == [True]*6, "Inactive RF11–RF12 springs")
    for field, linear, angular in constraint_scales(scale):
        expected = [v * (linear if i < 3 else angular) for i, v in enumerate(getattr(settings, field))]
        require(all(isclose(a, b, abs_tol=1e-5) for a, b in zip(joint[field], expected, strict=True)),
                f"Different joint {field}")
    require(all(isclose(a * b * scale**5, 1, abs_tol=1e-5) for a, b in
                zip(body["inverseLocalInertia"], settings.inertia, strict=True)), "Different local inertia")
    require(all(isclose(body[k], value, abs_tol=1e-5) for k, value in
                zip(("linearDamping", "angularDamping"), settings.body_damping, strict=True)), "Different RF12 damping")
    travel = dist(body["pre"]["translation"], body["post"]["translation"])
    require(isfinite(travel), "Nonfinite finger displacement")
    centres = post_centres(joint, bodies)
    if setup is not None:
        require(centres is not None, "Missing fsmp-frame observation")
        centres["setupError"] = setup_error(joint, bodies, setup)
    return shape["radius"], body["mass"], travel, centres


def fsmp_steps(reads, nodes, *, independent=False):
    """Independent, fresh pairs cannot establish continuity across missed callbacks."""
    wanted = set(nodes)
    require(reads and len(nodes) == len(wanted) == 2, "Expected an FSMP pair")
    actor = reads[0]["actor"]
    last = missed = 0
    diagnostic = reads[0]["fsmp"]["diagnostic"]
    for data in reads:
        row = data["fsmp"]
        require(data["actor"] == actor and row["ready"] and row["diagnostic"] == diagnostic
                and not row["truncated"] and not row.get("contactsDropped")
                and type(row["droppedCallbacks"]) is int and row["droppedCallbacks"] >= missed
                and (independent or not row["droppedCallbacks"]), "Incomplete FSMP snapshot")
        missed = row["droppedCallbacks"]
        if row["status"] == "armed":
            require(not last, "Rearmed after sampling")
            continue
        require(row["status"] == "observed" and not row["unresolvedBodies"] and row["step"] > last,
                f'FSMP {actor["form"]}: {row["status"]}')
        last = row["step"]
        require(0 < row["pre"]["observedNs"] <= row["post"]["observedNs"]
                <= data["sample"]["producerMonotonicNs"], "Invalid pre/post interval")
        if independent:
            require(data["sample"]["producerMonotonicNs"] - row["post"]["observedNs"] <= 500_000_000
                    and 0 < row["pre"]["timeStep"] == row["post"]["timeStep"] < 1
                    and row["pre"]["observedNs"] < row["post"]["observedNs"], "Stale or mixed FSMP pair")
        if diagnostic:
            require(row["contactStatus"] in ("observed", "no_matching_points")
                    and isinstance(row["contacts"], list) and row["substeps"] > 0, "Inactive FSMP contact probe")
            if independent:
                require(row.get("contactsDropped") == 0 and
                        bool(row["contacts"]) == (row["contactStatus"] == "observed"), "Incomplete contact buffer")
        matches = []
        for pair in row["contacts"] or ():
            a, b = pair["a"], pair["b"]
            if {a["node"], b["node"]} != wanted:
                continue
            require(diagnostic and 0 < pair["substep"] <= row["substeps"]
                    and all(body_key(side)[:3] == (actor["form"], actor["runtimeHandle"], "third-person")
                            for side in (a, b)), "Unattributed FSMP point")
            for key in ("pointA", "pointB", "normalOnB"):
                require(len(pair[key]) == 3 and all(map(isfinite, pair[key])), "Invalid FSMP point")
            require(isfinite(pair["signedDistance"]), "Invalid signed distance")
            matches.append(pair)
        yield row, matches


def fsmp(reads, settings=FingerSettings(), setup=None):
    results, contacts = [], []
    for row, matches in fsmp_steps(reads, (RF12, RF22)):
        results.append(inspect_constraint(row, reads[0]["actor"], settings, setup))
        contacts.extend(pair["signedDistance"] for pair in matches)
    require(len(results) >= 2, "Need multiple independent FSMP samples")
    diagnostic = reads[0]["fsmp"]["diagnostic"]
    result = dict(samples=len(results), radius=results[0][0], mass=results[0][1],
                  maxMotion=max(r[2] for r in results), diagnostic=diagnostic,
                  points=len(contacts) if diagnostic else None, minDistance=min(contacts, default=None))
    centres = [r[3] for r in results if r[3] is not None]
    if centres:
        require(len(centres) == len(results), "Missing joint frame in the series")
        result["postStepCentres"] = centres
    return result


def check_engines(snapshots, handles, cell, settings=FingerSettings(), setup=None):
    streams = defaultdict(list)
    last = defaultdict(lambda: (0, 0))
    epochs = {}
    process = None
    for args, data in snapshots:
        engine = args["extension"].split(".")[-1]
        actor, sample = data["actor"], data["sample"]
        fid = args["request"]["targetFormId"]
        require(data["provider"] == args["extension"].replace(".", "_")
                and data["providerVersion"] == args["version"], "Engine provider mismatch")
        require(fid == actor["form"] and handles[fid] == actor["runtimeHandle"] and actor["cell"] == cell,
                "Engine actor mismatch")
        if process is None:
            process = data["process"]
        require(process["identityAvailable"] and data["process"] == process and sample["lifecycleEpoch"] > 0
                and sample["lifecycleEpoch"] == epochs.setdefault(engine, sample["lifecycleEpoch"]),
                "Different game instance")
        seq, time = sample["sequence"], sample["producerMonotonicNs"]
        require(seq > last[engine][0] and time > last[engine][1], "Stale engine sample")
        last[engine] = seq, time
        streams[engine, fid].append(data)
    require(set(streams) == {("cbpc", 20)} | {("fsmp", fid) for fid in handles}, "Engine stream missing")
    return dict(cbpc=cbpc(streams["cbpc", 20]),
                fsmp={hex(fid): fsmp(streams["fsmp", fid], settings, setup) for fid in handles})
