"""FSMP 4.1.1 creates joints in a temporary animation reference pose.

Only matching local transforms change. Keep the NIF hierarchy (including helper
nodes) and never put this pose in display, skin, CBPC or Havok body matrices.
"""
import math
from collections import Counter
from graphlib import CycleError, TopologicalSorter

import numpy as np

from ...common.frames import node_matrix, transform_point


def reference_source(rig):
    """Resolve the animation HKX on the selected NIF, once per viewer payload."""
    if rig is None:
        return None
    hkx = rig.ragdoll
    info = {"state": rig.ragdoll_state["state"], "file": None, "sha256": None,
            "scope": "animation_reference_if_loaded", "matched": 0}
    result = {"info": info, "frames": {}}
    if hkx is None:
        return result
    info.update(state="invalid_pose", file=hkx.path.name, sha256=hkx.source_sha256)
    if not hkx.animation_pose:
        return result

    info.update(state="unmatched", bones=len(hkx.animation_pose))
    pose = {name.casefold(): local for name, local in hkx.animation_pose.items()}
    counts = Counter(name.casefold() for name in rig.matrices)
    if len(pose) != info["bones"]:
        return result
    tree = TopologicalSorter()
    for name in rig.matrices:
        tree.add(name, *([rig.parents[name]] if name in rig.parents else []))
    try:
        order = tuple(tree.static_order())
    except CycleError:
        return result

    world = {}
    for name in order:
        parent = rig.parents.get(name)
        key = name.casefold()
        if counts[key] != 1 or name not in rig.matrices or (parent is not None and parent not in world):
            continue
        local = pose.get(key)
        if local is None:
            local = rig.node_locals.get(name)
        if local is None:  # In-memory rigs may only supply NIF world frames.
            try:
                local = (rig.matrices[name] if parent is None else
                         np.linalg.solve(rig.matrices[parent], rig.matrices[name]))
            except np.linalg.LinAlgError:
                continue
        with np.errstate(over="ignore", invalid="ignore"):
            matrix = local if parent is None else world[parent][0] @ local
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            continue
        root = name if parent is None else world[parent][1]
        mapped = key in pose
        inherited = parent is not None and world[parent][2]
        world[name] = matrix, root, mapped or inherited
        if mapped:
            info["matched"] += 1
        if mapped or inherited:
            result["frames"][name] = {"root": root, "local": "hkx" if mapped else "nif",
                                      "matrix": matrix.tolist()}
    if info["matched"]:
        info["state"] = "ready"
    return result


def joint_frame(node, origin, rotation):
    axes = [[sum(node[row][k] * rotation[k][col] for k in range(3))
             for col in range(3)] for row in range(3)]
    return axes, transform_point(node, [axis[3] for axis in node[:3]], origin)


def _rest_node_joint_frame(frame, axes, centre):
    """Inverse supplied rest-node frame times the authored common rest joint frame.

    These are affine node coordinates, not observed provider/Havok body frames. Inversion
    uses the same supported positive uniform-scale, orthogonal frames as the rest glyph.
    """
    node = node_matrix(frame)
    if node is None:
        return None
    columns = [[node[row][col] for row in range(3)] for col in range(3)]
    cofactors = []
    for row in range(3):
        a, b = columns[(row + 1) % 3], columns[(row + 2) % 3]
        cofactors.append([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]])
    determinant = sum(value * cofactor for value, cofactor in zip(columns[0], cofactors[0]))
    if not math.isfinite(determinant) or determinant <= 0:
        return None
    inverse = [[value / determinant for value in row] for row in cofactors]
    result = [[sum(inverse[row][k] * axes[k][col] for k in range(3))
               for col in range(3)] +
              [sum(inverse[row][k] * (centre[k] - node[k][3]) for k in range(3))]
              for row in range(3)] + [[0.0, 0.0, 0.0, 1.0]]
    return result if all(math.isfinite(value) for row in result for value in row) else None


def local_frames(record, frames, axes, centre):
    return {side: {"body": record.get("body_" + side, ""),
                   "matrix": _rest_node_joint_frame(frames.get(record.get("body_" + side)), axes, centre)}
            for side in ("a", "b")}


def _rotation(matrix):
    axes = np.asarray(matrix)[:3, :3]
    return axes / np.linalg.norm(axes, axis=0)


def project_setup(row, frames, reference, origin, rotation):
    """Return node-local calcFrame results before COM conversion and runtime scale."""
    if not reference or reference["info"]["state"] != "ready":
        return
    rest = row["rest_node_joint_frames"]
    a, b = (rest[side]["body"] for side in ("a", "b"))
    source = row["frame"].get("source")
    if a == b or source not in ("frameInA", "frameInB") or any(r["matrix"] is None for r in rest.values()):
        return
    setup = reference["frames"]
    if a not in setup or b not in setup or setup[a]["root"] != setup[b]["root"]:
        return
    side = "b" if source == "frameInA" else "a"
    anchor = a if side == "b" else b
    if row["frame"]["body"] != anchor:
        return
    node = node_matrix(setup[anchor])
    if node is None:
        return
    joint = local_frames(row, setup, *joint_frame(node, origin, rotation))
    for item in joint.values():
        matrix = item["matrix"]
        if matrix is None or node_matrix(matrix) is None:
            return
        # btQsTransform::asTransform drops the scale ratio, not the scaled translation.
        rigid = np.asarray(matrix)
        rigid[:3, :3] = _rotation(rigid)
        item.update(matrix=rigid.tolist(), local_source=setup[item["body"]]["local"])
    old, new = np.asarray(rest[side]["matrix"]), np.asarray(joint[side]["matrix"])
    delta = _rotation(old).T @ new[:3, :3]
    angle = np.arctan2(np.linalg.norm(delta - delta.T) / np.sqrt(8), (np.trace(delta) - 1) / 2)
    display = np.asarray(node_matrix(frames[joint[side]["body"]])) @ new[:, 3]
    shift = np.linalg.norm(new[:3, 3] - old[:3, 3])
    if not np.isfinite([*display, shift, angle]).all():
        return
    row["setup_node_joint_frames"] = joint
    row["setup_on_nif"] = {"side": side, "origin": display[:3].tolist(),
                           "shift_gu": float(shift), "turn_deg": float(np.degrees(angle))}
