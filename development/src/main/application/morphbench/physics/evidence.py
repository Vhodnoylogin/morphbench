"""Deterministic authoring evidence with optional reference to an external observation."""
from __future__ import annotations

import os
from hashlib import file_digest, sha256

import numpy as np

from ..common.i18n import t


_STAGES = ("provider-read", "provider-write", "scene-observer", "mixed")
_ANIMATION = ("running", "paused", "mixed")


def _file_reference(path, digest):
    return {"path": os.path.abspath(path), "sha256": digest}


def _loaded_file(owner):
    return None if owner is None else _file_reference(owner.path, owner.source_sha256)


def _external_observation(path, stage, animation):
    if (stage is not None and stage not in _STAGES
            or animation is not None and animation not in _ANIMATION
            or path is None and (stage is not None or animation is not None)):
        raise ValueError(t("physicsw.evidenceObservation"))
    if path is None:
        return None
    with open(path, "rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    return {"source": _file_reference(path, digest), "stage": stage, "animation": animation,
            "scope": "external_reference"}


def _rest_frames(rig):
    if rig is None:
        return {}
    matrices = {name: matrix for name, matrix in rig.matrices.items()
                if matrix.shape == (4, 4) and np.isfinite(matrix).all()}
    result = {}
    for name in sorted(rig.matrices.keys() | rig.parents.keys()):
        parent = rig.parents.get(name)
        world = matrices.get(name)
        local = None
        if world is not None and parent in matrices:
            try:
                relative = np.linalg.solve(matrices[parent], world)
            except np.linalg.LinAlgError:
                pass
            else:
                if np.isfinite(relative).all():
                    local = relative.tolist()
        result[name] = {"parent": parent, "restWorld": None if world is None else world.tolist(),
                        "restParentRelative": local}
    return result


def _shape_morph(shape, morph, value):
    if morph is None:
        return {"status": "missing", "vertices": 0, "deltaSha256": None}
    indices = morph.indices
    keep = (indices >= 0) & (indices < shape.vertex_count)
    digest = sha256(indices.astype("<i4", copy=False).tobytes())
    digest.update(morph.offsets.astype("<f4", copy=False).tobytes())
    max_offset = abs(value) * float(morph.lengths(mask=keep).max(initial=0.0))
    if not np.isfinite(max_offset):
        raise ValueError(t("core.sliderGeometry"))
    return {"status": "present", "vertices": int(np.count_nonzero(keep)),
            "outOfRangeVertices": int(np.count_nonzero(~keep)), "deltaSha256": digest.hexdigest(),
            "maxOffsetAtValue": max_offset}


def _shape_evidence(shape, morphs, sliders, visible, ambiguous):
    # Block keys are local to the source NIF, with the shape block and file hash
    # supplied by their enclosing records. Retain readout-only bones as unknown IDs.
    bones = (shape.skin_bones or shape.bones).values()
    return {
        "name": shape.name, "block": shape.block, "vertices": shape.vertex_count,
        "triangles": shape.triangle_count, "fileVisibility": shape.file_visibility["state"],
        "includedInPreview": visible, "ambiguousShapeName": ambiguous,
        "bones": [
            {"name": bone.name, "block": bone.block, "nodeName": bone.node_name,
             "wrapperLabels": list(bone.wrapper_labels),
             "nameDiscrepancy": any(label != bone.node_name for label in bone.wrapper_labels)
             if bone.node_name is not None and bone.wrapper_labels else None,
             "weights": sorted(bone.weights.items())}
            for bone in bones
        ],
        "morphs": {name: _shape_morph(shape, morphs.get(name), value) for name, value in sliders.items()},
    }


def _mesh_nodes(model):
    return None if model is None else {
        "rootBlock": model.scene_root, "graphIssues": list(model.scene_graph_issues),
        "nodes": [
            {"block": block, "name": node.name, "parentBlocks": list(node.parents),
             "restParentRelative": None if node.local is None else node.local.tolist(),
             "restWorld": None if node.world is None else node.world.tolist()}
            for block, node in sorted(model.rest_nodes.items())
        ],
    }


def _physics_document(state, exported):
    if state["kind"] is None:
        return None
    sourced = state["text"]
    result = {"kind": state["kind"], "sourceName": state.get("sourceName"),
              "sourceMesh": state.get("sourceMesh"), "currentMesh": state["nifIdentity"],
              "nifFsmpBindings": state["nifFsmpBindings"],
              "source": {"text": sourced, "sha256": sha256(sourced.encode("utf-8")).hexdigest()},
              "export": {"sha256": sha256(exported.encode("utf-8")).hexdigest()}}
    if exported != sourced:
        result["export"]["text"] = exported
    return result


def report(model, morph_set, rig, sliders, visible, state, exported, envelopes, *,
           runtime_evidence=None, runtime_stage=None, runtime_animation=None):
    runtime = _external_observation(runtime_evidence, runtime_stage, runtime_animation)
    shapes = [] if model is None else [
        _shape_evidence(model.shape(name), {} if morph_set is None else morph_set.by_shape.get(name, {}),
                        sliders, name in visible, name in model.duplicate_shape_names)
        for name in model.shape_names()
    ]
    runtime_checks = {"animationWriteback": "unverified"}
    offline_checks = {}
    reference = envelopes.get("fsmp_reference")
    inputs = {"nif": _loaded_file(model), "tri": _loaded_file(morph_set), "skeleton": _loaded_file(rig)}
    if reference:
        offline_checks["fsmpReference"] = reference
        if reference["sha256"]:
            inputs["hkx"] = _loaded_file(rig.ragdoll)
        if any("setup_node_joint_frames" in row for row in envelopes["records"]):
            runtime_checks.update(animationGraph="unverified", fsmpFrameOffsets="unverified")
    if state["kind"] == "cbpc":
        resolved = any(row["type"] == "contact" and row["status"] == "resolved"
                       for row in envelopes["records"])
        offline_checks["cbpcSpatialFit"] = "authored_rest_preview" if resolved else "no_resolved_geometry"
        runtime_checks.update(affectedNodeRegistration="unverified", handContact="unverified",
                              cbpcEventPoseAlignment="unverified")
    return {
        "format": "morphbench-physics-evidence", "version": 1,
        "scope": "offline_authoring", "offlineChecks": offline_checks,
        "runtimeObservation": runtime, "runtimeChecks": runtime_checks,
        "inputs": inputs,
        "preview": {"morphValues": list(sliders.items()), "physicsWeight": state["previewWeight"],
                    "shapes": shapes},
        "skeleton": {"scope": "authored_rest", "translationUnits": "nif_units",
                     "matrixConvention": "row_major_column_vectors", "nodes": _rest_frames(rig),
                     "meshGraph": _mesh_nodes(model)},
        "physics": {"document": _physics_document(state, exported), "groups": state["groups"],
                    "fields": state["fields"], "records": envelopes["records"],
                    "warnings": envelopes["warnings"]},
    }
