"""Independent checks on the native Havok, CBPC and FSMP readouts of the hand scene."""
from collections import defaultdict
from math import acos, degrees, dist, hypot, isclose, isfinite, sumprod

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


def axis_angle(bones):
    """Compare COM-to-head directions independently of hand shapes and global translation."""
    def axis(field):
        head, centre = (bones[node][field]["translation"] for node in ("NPC Head [Head]", "NPC COM [COM ]"))
        vector = [a - b for a, b in zip(head, centre, strict=True)]
        length = hypot(*vector)
        require(len(vector) == 3 and isfinite(length) and length > 0, "Invalid body axis")
        return [v / length for v in vector]

    cosine = sumprod(axis("nodeWorld"), axis("bodyWorld"))
    return degrees(acos(max(-1, min(1, cosine))))


def cbpc(reads):
    events = {}
    start = reads[0]["cbpc"]["windowStartNs"]
    require(len(reads) >= 3 and reads[0]["cbpc"]["status"] == "armed"
            and all(d["cbpc"]["status"] in ("observed", "no_matching_events") for d in reads[1:]),
            "No fresh CBPC observations")
    end = 0
    for data in reads:
        row = data["cbpc"]
        require(row["moduleLoaded"] and row["sinkReady"] and row["windowStartNs"] == start
                and row["count"] == len(row["events"]) and row["windowEndNs"] > end
                and not (row["dropped"] or row["contentionDropsSinceLoad"] or row["unattributed"]),
                "Incomplete CBPC window")
        end = row["windowEndNs"]
        previous = 0
        for event in row["events"]:
            key = event["sequence"]
            require(previous < key <= row["sequence"] and start <= event["observedNs"] <= end
                    and event["senderForm"] == data["actor"]["form"] == 20 and event["callbackFrame"] > 0
                    and event["stringArg"] == "NPC L Finger12 [LF12]" and isfinite(event["numberArg"])
                    and event["name"].startswith("CBPCPlayerCollision")
                    and event == events.setdefault(key, event), "Unattributed or stale CBPC event")
            previous = key
    return dict(events=len(events), frames=len({e["callbackFrame"] for e in events.values()}),
                windowMs=(end-start)/1e6)


def body_key(body):
    return body["actor"], body["runtimeHandle"], body["perspective"], body["node"]


def inspect_constraint(frame, actor):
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
    require(scale > 0 and shape["kind"] == "sphere" and isclose(shape["radius"], .98*scale, abs_tol=1e-5)
            and isclose(body["mass"], .055*scale**3, abs_tol=1e-5), "Different RF12 mass or radius")
    for field, sign in (("lower", -1), ("upper", 1)):
        expected = [.28*scale]*3 + [.12]*3
        require(all(isclose(a, sign*b, abs_tol=1e-5) for a, b in zip(joint[field], expected, strict=True)),
                "Different joint limits")
    return shape["radius"], body["mass"], dist(body["pre"]["translation"], body["post"]["translation"])


def fsmp(reads):
    results, contacts = [], []
    actor = reads[0]["actor"]
    last = 0
    diagnostic = reads[0]["fsmp"]["diagnostic"]
    for data in reads:
        row = data["fsmp"]
        require(row["ready"] and row["diagnostic"] == diagnostic
                and not (row["truncated"] or row["droppedCallbacks"]
                         or row.get("contactsDropped")), "Incomplete FSMP snapshot")
        if row["status"] == "armed":
            continue
        require(row["status"] == "observed" and not row["unresolvedBodies"] and row["step"] > last,
                f'FSMP {actor["form"]}: {row["status"]}')
        last = row["step"]
        require(0 < row["pre"]["observedNs"] <= row["post"]["observedNs"]
                <= data["sample"]["producerMonotonicNs"], "Invalid pre/post interval")
        if diagnostic:
            require(row["contactStatus"] in ("observed", "no_matching_points")
                    and isinstance(row["contacts"], list) and row["substeps"] > 0, "Inactive FSMP contact probe")
        results.append(inspect_constraint(row, actor))
        for pair in row["contacts"] or ():
            a, b = pair["a"], pair["b"]
            if {a["node"], b["node"]} != {RF12, RF22}:
                continue
            require(diagnostic and 0 < pair["substep"] <= row["substeps"]
                    and all(body_key(side)[:3] == (actor["form"], actor["runtimeHandle"], "third-person")
                            for side in (a, b)), "Unattributed FSMP point")
            for key in ("pointA", "pointB", "normalOnB"):
                require(len(pair[key]) == 3 and all(map(isfinite, pair[key])), "Invalid FSMP point")
            require(isfinite(pair["signedDistance"]), "Invalid signed distance")
            contacts.append(pair["signedDistance"])
    require(len(results) >= 2, "Need multiple independent FSMP samples")
    return dict(samples=len(results), radius=results[0][0], mass=results[0][1],
                maxMotion=max(r[2] for r in results), diagnostic=diagnostic,
                points=len(contacts) if diagnostic else None, minDistance=min(contacts, default=None))


def check_engines(snapshots, handles, cell):
    streams = defaultdict(list)
    last = defaultdict(lambda: (0, 0))
    epochs = {}
    process = None
    for args, data in snapshots:
        engine = args["extension"].split(".")[-1]
        actor, sample = data["actor"], data["sample"]
        fid = args["request"]["targetFormId"]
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
    return dict(cbpc=cbpc(streams["cbpc", 20]), fsmp={hex(fid): fsmp(streams["fsmp", fid]) for fid in handles})
