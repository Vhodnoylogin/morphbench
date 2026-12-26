"""A source-preserving numeric workspace and nominal constraint geometry.

Format readers live above this layer. They supply numeric source spans and a small generic
record vocabulary; this owner validates/copies that data, applies finite edits, and computes
static geometry. No provider solver is run. In particular a raw clamp is never promoted to a
displacement or angle prediction. Source positions always address the original text, so changing
one value cannot reserialize comments, unknown blocks or surrounding whitespace.
"""
from __future__ import annotations

import copy
import itertools
import math
import re

from ..common.i18n import t
from ..common.numbers import FLOAT_MAX, NUMBER, finite_number as _finite, number_text
from . import cbpc, fsmp


def validate_source_name(name: str) -> str:
    """Accept only a display basename, never a filesystem or virtual path."""
    if (type(name) is not str or name in (".", "..") or not name.strip()
            or not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]{1,255}', name)):
        raise ValueError(t("physicsw.document"))
    return name


class PhysicsWorkspace:
    """Own one normalized document. Returned values are copied and JSON-safe.

    ``limits`` records use lower/upper vectors of field IDs, ``frame`` with body/origin/basis,
    and ``range_supported``. An optional ``linear_equilibrium_fields`` vector records authored
    values only. Missing vector entries withhold the associated values. ``raw`` records have
    no geometric interpretation. ``contact`` records describe sphere/capsule endpoint vectors
    at actor weights 0 and 100 in a named node's local frame. Origins/bases can contain numeric
    literals for known defaults.
    """

    def __init__(self, document=None, *, max_chars=2_000_000, max_fields=20_000):
        if type(max_chars) is not int or type(max_fields) is not int or max_chars <= 0 or max_fields <= 0:
            raise ValueError(t("physicsw.size"))
        self._max_chars, self._max_fields = max_chars, max_fields
        self._document = None
        self._fields = {}
        self._edits = {}
        self._contact_radii = set()
        if document is not None:
            self.replace(document)

    def replace(self, document):
        """Atomically accept a normalized, JSON-safe document from a format adapter."""
        self._document, self._fields, self._contact_radii = self._validate(document)
        self._edits = {}
        return self.state()

    def _validate(self, document):
        if not isinstance(document, dict) or not isinstance(document.get("text"), str):
            raise ValueError(t("physicsw.document"))
        candidate = copy.deepcopy(document)
        fields = candidate.get("fields")
        if (candidate.get("kind") not in ("fsmp", "cbpc", "ppb") or not isinstance(fields, list)
                or not isinstance(candidate.get("records", []), list)
                or not isinstance(candidate.get("warnings", []), list)
                or not isinstance(candidate.get("groups", []), list)):
            raise ValueError(t("physicsw.document"))
        if len(candidate["text"]) > self._max_chars or len(fields) > self._max_fields:
            raise ValueError(t("physicsw.size"))
        if "sourceName" in candidate:
            validate_source_name(candidate["sourceName"])
        source_mesh = candidate.get("sourceMesh")
        if "sourceMeshSha256" in candidate and (
                not isinstance(candidate["sourceMeshSha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", candidate["sourceMeshSha256"])):
            raise ValueError(t("physicsw.document"))
        if source_mesh is not None:
            if (not isinstance(source_mesh, dict) or set(source_mesh) != {"id", "name"}
                    or type(source_mesh["id"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", source_mesh["id"])):
                raise ValueError(t("physicsw.document"))
            validate_source_name(source_mesh["name"])
        fields_by_id, spans = {}, []
        source = candidate["text"]
        for field in fields:
            if not isinstance(field, dict):
                raise ValueError(t("physicsw.document"))
            ident, start, end = field.get("id"), field.get("start"), field.get("end")
            if (not isinstance(ident, str) or not ident or ident in fields_by_id
                    or type(start) is not int or type(end) is not int
                    or not 0 <= start < end <= len(source)
                    or not NUMBER.fullmatch(source[start:end])):
                raise ValueError(t("physicsw.document"))
            value = _finite(field.get("value"))
            if "minimum" in field:
                field["minimum"] = _finite(field["minimum"])
            if value != float(source[start:end]):
                raise ValueError(t("physicsw.document"))
            field["value"] = value
            fields_by_id[ident] = field
            spans.append((start, end))
        spans.sort()
        if any(left[1] > right[0] for left, right in itertools.pairwise(spans)):
            raise ValueError(t("physicsw.document"))
        # JSON has no tuples, custom objects, infinity or non-string dictionary keys.
        def plain(value):
            if value is None or type(value) in (str, bool):
                return True
            if type(value) in (int, float):
                try:
                    return math.isfinite(value)
                except OverflowError:
                    return False
            if isinstance(value, list):
                return all(plain(item) for item in value)
            if isinstance(value, dict):
                return all(type(key) is str and plain(item) for key, item in value.items())
            return False
        if not plain(candidate):
            raise ValueError(t("physicsw.document"))
        groups = candidate.setdefault("groups", [])
        group_ids = set()
        for item in groups:
            if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                    or item["id"] in group_ids):
                raise ValueError(t("physicsw.document"))
            if "fsmpMesh" in item:
                settings = item["fsmpMesh"]
                if (candidate["kind"] != "fsmp" or item.get("tag") not in ("per-vertex-shape", "per-triangle-shape")
                        or not isinstance(item.get("name"), str) or not isinstance(settings, dict)
                        or set(settings) != {"tag", "shared", "can-collide-with-tag", "no-collide-with-tag"}
                        or any(not isinstance(values, list) or any(not isinstance(v, str) for v in values)
                               for values in settings.values())):
                    raise ValueError(t("physicsw.document"))
            group_ids.add(item["id"])
        record_ids, contact_radii, contact_coordinates = set(), set(), set()
        for item in candidate.setdefault("records", []):
            if (not isinstance(item, dict) or item.get("type") not in ("raw", "limits", "contact")
                    or not isinstance(item.get("id"), str) or item["id"] in record_ids):
                raise ValueError(t("physicsw.document"))
            record_ids.add(item["id"])
            # Derived frames belong to the current inputs, never a replayed document.
            for key in ("setup_node_joint_frames", "setup_on_nif", "rest_node_joint_frames",
                        "world_origin", "world_axes", "mesh_guide", "attachment_setup"):
                item.pop(key, None)
            if item["type"] == "limits":
                if (type(item.get("range_supported")) is not bool
                        or type(item.get("frame_supported")) is not bool
                        or not isinstance(item.get("frame"), dict)
                        or not isinstance(item["frame"].get("body", ""), str)
                        or any(not isinstance(item.get("body_" + side, ""), str) for side in ("a", "b"))
                        or any(not isinstance(item.get(kind), dict) for kind in ("linear", "angular"))):
                    raise ValueError(t("physicsw.document"))
                requested = item.get("requested_linear_reference", item.get("linear_reference"))
                if requested is not None and requested not in ("A", "B"):
                    raise ValueError(t("physicsw.document"))
                for name, tag in fsmp.SPRING_VECTORS:
                    binding = item.get(name + "_fields")
                    if binding is None:
                        continue
                    if not isinstance(binding, list) or len(binding) != 3:
                        raise ValueError(t("physicsw.document"))
                    for axis, ident in zip(fsmp.AXES, binding, strict=True):
                        if ident is None:
                            continue
                        field = fields_by_id.get(ident) if isinstance(ident, str) else None
                        if (field is None or field.get("label") != f"{tag}.{axis}"
                                or field.get("group") != item.get("group")):
                            raise ValueError(t("physicsw.document"))
                # Migrate old saved documents: the legacy alias never established an
                # effective provider reference. No installed provider is identified here.
                item.update(linear_reference=requested, requested_linear_reference=requested,
                            effective_linear_reference=None, linear_reference_scope="source_request_only")
            if item["type"] == "contact":
                if item.get("contact_context") not in (None, "source_snippet", "declared", *cbpc.CONTEXT_HOLDS):
                    raise ValueError(t("physicsw.document"))
                shape = item.get("shape")
                count = {"sphere": 1, "capsule": 2}.get(shape) if isinstance(shape, str) else None
                geometry = item.get("geometry")
                if (count is None or not isinstance(item.get("node"), str) or not item["node"]
                        or not isinstance(geometry, dict) or type(item.get("weighted")) is not bool):
                    raise ValueError(t("physicsw.document"))
                for side in ("low", "high"):
                    ends = geometry.get(side)
                    if (not isinstance(ends, list) or len(ends) != count
                            or any(not isinstance(end, list) or len(end) != 4
                                   or any(value is not None and (not isinstance(value, str) or value not in fields_by_id)
                                          for value in end) for end in ends)):
                        raise ValueError(t("physicsw.document"))
                    bound = [ident for end in ends for ident in end if ident is not None]
                    if len(set(bound)) != len(bound):
                        raise ValueError(t("physicsw.document"))
                    for end in ends:
                        contact_coordinates.update(ident for ident in end[:3] if ident is not None)
                        if end[3] is not None:
                            contact_radii.add(end[3])
                if not item["weighted"] and geometry["low"] != geometry["high"]:
                    raise ValueError(t("physicsw.document"))
        # Radius semantics come from contact endpoint bindings, never optional field metadata.
        # Original negative source radii are retained for repair, but no edit may create one.
        if contact_radii & contact_coordinates or any(
                "minimum" in fields_by_id[ident] and fields_by_id[ident]["minimum"] != 0
                for ident in contact_radii):
            raise ValueError(t("physicsw.document"))
        if any(not isinstance(item, dict) for item in candidate.setdefault("warnings", [])):
            raise ValueError(t("physicsw.document"))
        return candidate, fields_by_id, contact_radii

    def _stage(self, edits=()):
        """Share validated source and indices until replace(). Only numeric edits mutate."""
        candidate = copy.copy(self)
        candidate._edits = self._edits.copy()
        for key, value in edits:
            candidate._edit(key, value)
        return candidate

    def set(self, field_id, value):
        """Edit an existing numeric field; invalid changes leave the document untouched."""
        self._edit(field_id, value)
        return self.state()

    def _edit(self, field_id, value):
        value = _finite(value)
        if self._document is None:
            raise ValueError(t("physicsw.empty"))
        field = self._fields.get(field_id) if isinstance(field_id, str) else None
        if field is None:
            raise ValueError(t("physicsw.field", field=field_id))
        if field.get("editable", True) is False:
            raise ValueError(t("physicsw.readonly", field=field_id))
        if (field_id in self._contact_radii and value < 0
                or "minimum" in field and value < field["minimum"]):
            raise ValueError(t("physicsw.contactRadius"))
        if value == field["value"]:
            self._edits.pop(field_id, None)
        else:
            # Preserve an original token from an older source, even if it falls outside
            # the provider's finite float range. Never introduce a new out-of-range edit.
            if self._document["kind"] in ("fsmp", "cbpc") and abs(value) > FLOAT_MAX:
                raise ValueError(t("physicsw.providerFloat"))
            self._edits[field_id] = value

    def mesh_groups(self):
        """Return just the detached mesh declarations in document order."""
        if self._document and self._document["kind"] == "fsmp":
            for group in self._document["groups"]:
                if "fsmpMesh" in group:
                    yield copy.deepcopy(group)

    def edits(self):
        return self._edits.copy()

    def recipe_size(self):
        """Setup plus numeric edits, without copying the source document."""
        return 0 if self._document is None else 1 + len(self._edits)

    def _value(self, key):
        return self._edits.get(key, self._fields[key]["value"])

    def source(self):
        """Return only the replay inputs. Avoid a second expanded field list for hidden layers."""
        return {"document": copy.deepcopy(self._document), "edits": self.edits()}

    def state(self):
        if self._document is None:
            return {"kind": None, "text": "", "fields": [], "groups": [], "records": [],
                    "warnings": [], "dirty": False, "document": None, "edits": {}}
        result = copy.deepcopy(self._document)
        for field in result["fields"]:
            field["value"] = self._edits.get(field["id"], field["value"])
            field["changed"] = field["id"] in self._edits
        result["dirty"] = bool(self._edits)
        result.update(self.source())
        return result

    def export_text(self, *, if_loaded=False):
        if self._document is None:
            if if_loaded:
                return None
            raise ValueError(t("physicsw.empty"))
        source = self._document["text"]
        edits = [(field["start"], field["end"], number_text(self._edits[field["id"]]))
                 for field in self._document["fields"] if field["id"] in self._edits]
        parts, cursor = [], 0
        for start, end, replacement in sorted(edits):
            parts.extend((source[cursor:start], replacement))
            cursor = end
        parts.append(source[cursor:])
        return "".join(parts)

    def envelopes(self, frames=None, *, mesh_source=None, reference=None, angular_radius=1.0, angular_segments=24,
                  weight=0.0, contact_segments=24):
        """Configured nominal ranges at the supplied rest node frames, never simulated motion.

        Angular arcs are a unit glyph in radians; their radius is visual only. An unconstrained
        axis has no finite bound. A partial box is not closed with invented limits.
        """
        radius, weight = _finite(angular_radius), _finite(weight)
        if not 0 <= weight <= 100:
            raise ValueError(t("physicsw.contactWeight"))
        if (radius <= 0 or type(angular_segments) is not int or not 1 <= angular_segments <= 256
                or type(contact_segments) is not int or not 3 <= contact_segments <= 256):
            raise ValueError(t("physicsw.geometry"))
        # Only returned records and warnings need detached copies. The original
        # spans and the field index stay immutable for the lifetime of a document.
        state = self._document or {"kind": None, "records": [], "warnings": []}
        preview = _Preview(self, frames or {}, weight, state["warnings"])
        preview.reference = reference if state["kind"] == "fsmp" else None
        if preview.reference is not None:
            preview.result["fsmp_reference"] = dict(reference["info"])
        # The last CBPC declaration for a node can override earlier sections.
        contexts = {r["node"]: r.get("contact_context") for r in state["records"] if r["type"] == "contact"}
        mesh_binding = None
        if (mesh_source and state["kind"] == "fsmp" and state.get("sourceMesh") == mesh_source["identity"]
                and state.get("sourceMeshSha256") == mesh_source["sha256"]):
            mesh_binding = mesh_source["bindings"].get(state.get("sourceName", "").lower())
        for record in state["records"]:
            row = copy.deepcopy(record)
            preview.result["records"].append(row)
            if row["type"] == "contact":
                cbpc.project_contact(preview, row, contexts[row["node"]], contact_segments)
            else:
                row["linear"], row["angular"] = None, None
                if row["type"] == "limits":
                    fsmp.project_limits(preview, record, row, mesh_source, mesh_binding, radius, angular_segments)
        return preview.result


class _Preview:
    """Read current field values, write only to this detached preview."""

    def __init__(self, workspace, frames, weight, warnings):
        self.workspace = workspace
        self.frames = frames
        self.result = {"mode": "configured_limits", "weight": weight, "records": [], "lines": [],
                       "warnings": copy.deepcopy(warnings)}

    def vector(self, items, size):
        if not isinstance(items, list) or len(items) != size:
            return None
        out = []
        for item in items:
            if isinstance(item, str):
                item = self.workspace._value(item) if item in self.workspace._fields else None
            if type(item) not in (int, float) or not -FLOAT_MAX <= item <= FLOAT_MAX:
                return None
            out.append(float(item))
        return out

    def warning(self, code, message, record):
        self.result["warnings"].append({"code": code, "message": message, "record": record})
