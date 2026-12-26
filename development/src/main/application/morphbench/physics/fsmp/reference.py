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
    tree = TopologicalSorter({name: (rig.parents[name],) if name in rig.parents else ()
                              for name in rig.matrices})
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
    if info["matched"]:
        info["state"] = "ready"
        # An unmapped parent can anchor a mapped child. Keep that parent's NIF
        # matrix, but do not credit an unrelated NIF-only pair to this HKX.
        result["frames"] = {name: {"root": root, "local": "hkx" if name.casefold() in pose else "nif",
                                   "affected": affected, "matrix": matrix.tolist()}
                            for name, (matrix, root, affected) in world.items()}
    return result


def mesh_attachment(node, model, counts, rig, reference):
    """FSMP addArmor clones a new child under the matched skeleton node.

    Only recognize an explicit mesh root -> shared parent -> new child.
    A match by vertex weights or world proximity cannot establish this link.
    """
    if not reference or not reference["frames"] or len(node.parents) != 1 or node.local is None:
        return None
    parent = model.rest_nodes.get(node.parents[0])
    if (not parent or not parent.name or parent.parents != (model.scene_root,)
            or counts[parent.name.casefold()] != 1):
        return None
    root = model.rest_nodes.get(model.scene_root)
    source = reference["frames"].get(parent.name)
    if not root or root.parents or not source or node_matrix(node.local.tolist()) is None:
        return None
    with np.errstate(over="ignore", invalid="ignore"):
        rest = node_matrix((rig.matrices[parent.name] @ node.local).tolist())
        pose = node_matrix((np.asarray(source["matrix"]) @ node.local).tolist())
    if rest is None or pose is None:
        return None
    return {"parent": parent.name, "rest": rest, "setup": {**source, "local": "mesh", "matrix": pose}}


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


def project_setup(row, frames, reference, origin, rotation, *, out=None):
    """Return node-local calcFrame results before COM conversion and runtime scale."""
    if not reference or reference["info"]["state"] != "ready":
        return
    if out is None:
        out = row
    rest = out["rest_node_joint_frames"]
    a, b = (rest[side]["body"] for side in ("a", "b"))
    source = row["frame"].get("source")
    if a == b or source not in ("frameInA", "frameInB") or any(r["matrix"] is None for r in rest.values()):
        return
    setup = reference["frames"]
    if (a not in setup or b not in setup or setup[a]["root"] != setup[b]["root"]
            or not (setup[a]["affected"] or setup[b]["affected"])):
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
    out["setup_node_joint_frames"] = joint
    out["setup_on_nif"] = {"side": side, "origin": display[:3].tolist(),
                           "shift_gu": float(shift), "turn_deg": float(np.degrees(angle))}


def project_attachment(row, frames, reference, mesh, binding, origin, rotation):
    """Keep the conditional armor-merge estimate separate from both authored guides."""
    if not binding or not reference or reference["info"]["state"] != "ready":
        return
    rest, setup, parents = {}, {}, {}
    for body in (row["body_a"], row["body_b"]):
        if body in frames and body in reference["frames"]:
            rest[body], setup[body] = frames[body], reference["frames"][body]
        else:
            extra = mesh["frames"].get(body, {})
            mount = extra.get("attachment")
            if not mount:
                return
            rest[body], setup[body] = mount["rest"], mount["setup"]
            parents[body] = {"parent": mount["parent"], "block": extra["block"]}
    if not parents:
        return
    anchor = node_matrix(rest.get(row["frame"]["body"]))
    if anchor is None:
        return
    axes, centre = joint_frame(anchor, origin, rotation)
    trial = {"rest_node_joint_frames": local_frames(row, rest, axes, centre)}
    project_setup(row, rest, {"info": reference["info"], "frames": setup}, origin, rotation, out=trial)
    if "setup_on_nif" in trial:
        row["attachment_setup"] = dict(trial, parents=parents, nif_origin=centre,
                                       nifSha256=mesh["sha256"], binding=binding)
