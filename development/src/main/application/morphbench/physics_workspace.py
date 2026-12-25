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
import struct

from .i18n import t

_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z", re.ASCII)
_PROVIDER_FLOAT_MAX = float.fromhex("0x1.fffffep+127")
_PROVIDER_FLOAT = struct.Struct("<f")
_AXES = ("x", "y", "z")
_SPRING_VECTORS = tuple((f"{kind}_{parameter}", kind + parameter.capitalize())
                        for kind in ("linear", "angular")
                        for parameter in ("stiffness", "damping", "equilibrium"))
_CONTACT_CONTEXT_HOLDS = ("actor_specific_config", "nondefault_scale_weight", "ambiguous_role",
                          "undeclared_node", "late_role_declaration")


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(t("physicsw.finite"))
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ValueError(t("physicsw.finite")) from None
    if not math.isfinite(result):
        raise ValueError(t("physicsw.finite"))
    return result


def _float32(value):
    try:
        return _PROVIDER_FLOAT.unpack(_PROVIDER_FLOAT.pack(value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def _cbpc_component(low, high, weight, mix, *, radius):
    """Evaluate the public CBPC offset/radius formulas in literal Float32 order."""
    low, high = _float32(low), _float32(high)
    if radius and weight in (0.0, 100.0):
        return low if weight == 0.0 else high
    return _float32(low + _float32(_float32(high - low) * mix))


def _number_text(value):
    """Shortest decimal with the browser's fixed/scientific notation thresholds."""
    result = repr(value)
    if "e" in result:
        mantissa, exponent_text = result.split("e")
        exponent = int(exponent_text)
        if -6 <= exponent < 21:
            sign = "-" if mantissa.startswith("-") else ""
            mantissa = mantissa.lstrip("-")
            digits = mantissa.replace(".", "")
            point = (mantissa.index(".") if "." in mantissa else len(mantissa)) + exponent
            if point <= 0:
                return sign + "0." + "0" * -point + digits
            if point >= len(digits):
                return sign + digits + "0" * (point - len(digits))
            return sign + digits[:point] + "." + digits[point:]
        return mantissa + "e" + ("+" if exponent >= 0 else "-") + str(abs(exponent))
    return result[:-2] if result.endswith(".0") else result


def node_matrix(frame):
    """A finite affine row-major 4x4 node frame (never a Havok body frame)."""
    if isinstance(frame, dict):
        if frame.get("source", "node") in ("ragdoll", "havok", "body"):
            return None
        frame = frame.get("matrix")
    try:
        rows = [[_finite(value) for value in row] for row in frame]
    except (TypeError, ValueError):
        return None
    if len(rows) != 4 or any(len(row) != 4 for row in rows):
        return None
    if rows[3] != [0.0, 0.0, 0.0, 1.0]:
        return None
    # A sheared/nonuniform/singular node frame has no unambiguous angular glyph.
    columns = [[rows[row][col] for row in range(3)] for col in range(3)]
    lengths = [math.sqrt(sum(value * value for value in col)) for col in columns]
    if not all(math.isfinite(size) and size > 0 for size in lengths):
        return None
    epsilon = 1e-6  # Numerical equality, not a physical/configurable threshold.
    if max(lengths) - min(lengths) > epsilon * max(lengths):
        return None
    for a, b in itertools.combinations(range(3), 2):
        if abs(sum(x * y for x, y in zip(columns[a], columns[b]))) > epsilon * lengths[a] * lengths[b]:
            return None
    determinant = (rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1])
                   - rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0])
                   + rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0]))
    return rows if determinant > 0 else None


def _rotate(quaternion):
    x, y, z, w = quaternion
    size = math.sqrt(sum(value * value for value in quaternion))
    if not math.isfinite(size) or size == 0:
        return None
    x, y, z, w = [value / size for value in quaternion]
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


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


def _contact_wire(endpoints, segments):
    """Wire curves on the convex hull of one or two spheres, including unequal radii.

    Capsule side rings and generators use the common tangent cone, not a cylinder with an
    averaged radius. When one sphere contains the other their hull is the containing sphere.
    All coordinates here remain in the source node's local frame.
    """
    lines = []

    def curve(points, axis):
        lines.extend({"axis": axis, "a": a, "b": b} for a, b in itertools.pairwise(points))

    def sphere(endpoint):
        centre, radius = endpoint[:3], endpoint[3]
        for axis in range(3):
            points = []
            for step in range(segments + 1):
                angle = math.tau * step / segments
                point = list(centre)
                point[(axis + 1) % 3] += radius * math.cos(angle)
                point[(axis + 2) % 3] += radius * math.sin(angle)
                points.append(point)
            curve(points, _AXES[axis])

    if len(endpoints) == 1:
        sphere(endpoints[0])
        return lines
    a, b = endpoints
    delta = [b[index] - a[index] for index in range(3)]
    length = math.sqrt(sum(value * value for value in delta))
    if not math.isfinite(length):
        return None
    if length <= abs(a[3] - b[3]):
        sphere(a if a[3] >= b[3] else b)
        return lines
    u = [value / length for value in delta]
    reference = [0.0, 0.0, 0.0]
    reference[min(range(3), key=lambda index: abs(u[index]))] = 1.0

    def cross(left, right):
        return [left[1] * right[2] - left[2] * right[1],
                left[2] * right[0] - left[0] * right[2],
                left[0] * right[1] - left[1] * right[0]]

    v = cross(u, reference)
    vlength = math.sqrt(sum(value * value for value in v))
    v = [value / vlength for value in v]
    w = cross(u, v)
    cosine = (a[3] - b[3]) / length
    sine = math.sqrt(max(0.0, 1.0 - cosine * cosine))
    rings = [[], []]
    for step in range(segments + 1):
        angle = math.tau * step / segments
        normal = [cosine * u[index] + sine * (math.cos(angle) * v[index] + math.sin(angle) * w[index])
                  for index in range(3)]
        for ring, endpoint in zip(rings, endpoints):
            ring.append([endpoint[index] + endpoint[3] * normal[index] for index in range(3)])
    for ring in rings:
        curve(ring, "surface")
    for index in range(segments):
        lines.append({"axis": "surface", "a": rings[0][index], "b": rings[1][index]})
    tangent = math.acos(max(-1.0, min(1.0, cosine)))
    for endpoint, lower, upper in ((a, tangent, math.pi), (b, 0.0, tangent)):
        for direction in (v, w, [-value for value in v], [-value for value in w]):
            points = []
            for step in range(segments + 1):
                angle = lower + (upper - lower) * step / segments
                points.append([endpoint[index] + endpoint[3] * (math.cos(angle) * u[index]
                                                               + math.sin(angle) * direction[index])
                               for index in range(3)])
            curve(points, "surface")
    return lines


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
                    or not _NUMBER.fullmatch(source[start:end])):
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
                for name, tag in _SPRING_VECTORS:
                    binding = item.get(name + "_fields")
                    if binding is None:
                        continue
                    if not isinstance(binding, list) or len(binding) != 3:
                        raise ValueError(t("physicsw.document"))
                    for axis, ident in zip(_AXES, binding, strict=True):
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
                if item.get("contact_context") not in (None, "source_snippet", "declared", *_CONTACT_CONTEXT_HOLDS):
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
            if self._document["kind"] in ("fsmp", "cbpc") and abs(value) > _PROVIDER_FLOAT_MAX:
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
        edits = [(field["start"], field["end"], _number_text(self._edits[field["id"]]))
                 for field in self._document["fields"] if field["id"] in self._edits]
        parts, cursor = [], 0
        for start, end, replacement in sorted(edits):
            parts.extend((source[cursor:start], replacement))
            cursor = end
        parts.append(source[cursor:])
        return "".join(parts)

    def envelopes(self, frames=None, *, mesh_source=None, angular_radius=1.0, angular_segments=24,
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
        contact_weight = _float32(weight)
        contact_mix = _float32(contact_weight * _float32(0.01))
        # CBPC stores one final scale per node. Resolve this at preview time so
        # saved recipes with per-section context also respect a later override.
        contact_contexts = {row["node"]: row.get("contact_context")
                            for row in state["records"] if row["type"] == "contact"}
        result = {"mode": "configured_limits", "weight": weight, "records": [], "lines": [],
                  "warnings": copy.deepcopy(state["warnings"])}
        frames = frames or {}
        mesh_binding = None
        if (mesh_source and state["kind"] == "fsmp" and state.get("sourceMesh") == mesh_source["identity"]
                and state.get("sourceMeshSha256") == mesh_source["sha256"]):
            mesh_binding = mesh_source["bindings"].get(state.get("sourceName", "").lower())

        def vector(items, size):
            if not isinstance(items, list) or len(items) != size:
                return None
            out = []
            for item in items:
                if isinstance(item, str):
                    item = self._value(item) if item in self._fields else None
                if type(item) not in (int, float) or not -_PROVIDER_FLOAT_MAX <= item <= _PROVIDER_FLOAT_MAX:
                    return None
                out.append(float(item))
            return out

        def warning(code, message, record):
            result["warnings"].append({"code": code, "message": message, "record": record})

        for record in state["records"]:
            row = copy.deepcopy(record)
            result["records"].append(row)
            if record.get("type") == "contact":
                row.update(weight=weight, status="invalid_geometry", local_endpoints=None, world_endpoints=None)
                geometry = record["geometry"]
                low = [vector(endpoint, 4) for endpoint in geometry["low"]]
                high = [vector(endpoint, 4) for endpoint in geometry["high"]]
                if any(endpoint is None or endpoint[3] < 0 for endpoint in low + high):
                    warning("invalid_contact", t("physicsw.invalidContact"), record.get("id"))
                    continue
                ends = [[_cbpc_component(lo, hi, contact_weight, contact_mix, radius=index == 3)
                         for index, (lo, hi) in enumerate(zip(a, b))] for a, b in zip(low, high)]
                if not all(math.isfinite(value) for endpoint in ends for value in endpoint):
                    warning("invalid_contact", t("physicsw.invalidContact"), record.get("id"))
                    continue
                row["local_endpoints"] = ends
                name = record["node"]
                context = record.get("contact_context")
                if context not in _CONTACT_CONTEXT_HOLDS and contact_contexts[name] == "nondefault_scale_weight":
                    context = "nondefault_scale_weight"
                if context in _CONTACT_CONTEXT_HOLDS:
                    row.update(status="withheld_configured_context", contact_context=context)
                    warning("contact_context_withheld", t("physicsw.contactContextWithheld"), record.get("id"))
                    continue
                node = node_matrix(frames.get(name))
                if node is None:
                    row["status"] = "unresolved_node" if name not in frames else "unsupported_frame"
                    warning("missing_frame", t("physicsw.unresolvedContact", name=name), record.get("id"))
                    continue
                scale = math.sqrt(sum(node[index][0] ** 2 for index in range(3)))

                def contact_world(point):
                    return [node[rowno][3] + sum(node[rowno][index] * point[index] for index in range(3))
                            for rowno in range(3)]

                world_ends = [contact_world(endpoint) + [endpoint[3] * scale] for endpoint in ends]
                local_lines = _contact_wire(ends, contact_segments)
                world_lines = [] if local_lines is None else [
                    {"kind": "contact_" + record["shape"], "record": record["id"], "axis": line["axis"],
                     "a": contact_world(line["a"]), "b": contact_world(line["b"])} for line in local_lines]
                if (local_lines is None or not all(math.isfinite(value) for endpoint in world_ends for value in endpoint)
                        or not all(math.isfinite(value) for line in world_lines for key in ("a", "b") for value in line[key])):
                    warning("invalid_contact", t("physicsw.invalidContact"), record.get("id"))
                    continue
                row.update(status="resolved", world_endpoints=world_ends)
                result["lines"].extend(world_lines)
                continue
            row["linear"], row["angular"] = None, None
            if record.get("type") != "limits":
                continue
            for name, _ in _SPRING_VECTORS:
                binding = name + "_fields"
                if binding in row:
                    row["declared_" + name] = vector(row.pop(binding), 3)
            if not record.get("range_supported", False):
                continue
            for kind in ("linear", "angular"):
                bounds = record.get(kind) or {}
                lower, upper = vector(bounds.get("lower"), 3), vector(bounds.get("upper"), 3)
                if lower is None or upper is None:
                    warning("missing_limits", t("physicsw.missingLimits", kind=kind), record.get("id"))
                    continue
                lower, upper = list(map(_float32, lower)), list(map(_float32, upper))
                row[kind] = [{"axis": axis, "lower": lo, "upper": hi,
                              "status": "unconstrained" if lo > hi else "locked" if lo == hi else "limited"}
                             for axis, lo, hi in zip(_AXES, lower, upper)]
            frame = record.get("frame") or {}
            name = frame.get("body")
            driver = mesh_source["frames"].get(name) if mesh_binding and name not in frames else None
            node = node_matrix(driver or frames.get(name))
            origin, basis = vector(frame.get("origin"), 3), vector(frame.get("basis"), 4)
            origin = list(map(_float32, origin)) if origin is not None else None
            rotation = _rotate(list(map(_float32, basis))) if basis is not None else None
            if not record.get("frame_supported", False) or node is None or origin is None or rotation is None:
                warning("missing_frame", t("physicsw.missingFrame", name=frame.get("body", "")), record.get("id"))
                continue
            axes = [[sum(node[rowno][k] * rotation[k][col] for k in range(3))
                     for col in range(3)] for rowno in range(3)]
            centre = [node[rowno][3] + sum(node[rowno][k] * origin[k] for k in range(3))
                      for rowno in range(3)]
            if not all(math.isfinite(value) for row in axes for value in row) or not all(math.isfinite(value) for value in centre):
                warning("missing_frame", t("physicsw.missingFrame", name=frame.get("body", "")), record.get("id"))
                continue

            def world(point):
                return [centre[rowno] + sum(axes[rowno][k] * point[k] for k in range(3))
                        for rowno in range(3)]

            axis_vectors = [[axes[rowno][col] for rowno in range(3)] for col in range(3)]
            if driver:
                # A mesh node can have a different bind pose from the skeleton.
                # Keep its guide out of the skeleton WORLD and joint-frame arrays.
                row["mesh_guide"] = {"block": driver["block"], "nifSha256": mesh_source["sha256"],
                                     "binding": mesh_binding, "origin": centre, "axes": axis_vectors}
                warning("missing_frame", t("physicsw.meshGuide", name=name), record["id"])
                lines = result.setdefault("mesh_lines", [])
            else:
                row["world_origin"] = centre
                row["world_axes"] = axis_vectors
                row["rest_node_joint_frames"] = {
                    side: {"body": record.get("body_" + side, ""),
                           "matrix": _rest_node_joint_frame(frames.get(record.get("body_" + side)), axes, centre)}
                    for side in ("a", "b")}
                lines = result["lines"]

            def line(kind, axis, a, b):
                points = world(a), world(b)
                if all(math.isfinite(value) for point in points for value in point):
                    lines.append({"kind": kind, "record": record.get("id"), "axis": axis,
                                  "a": points[0], "b": points[1]})

            if row["linear"] is not None:
                for index, limit in enumerate(row["linear"]):
                    if limit["status"] == "unconstrained":
                        continue
                    a, b = [0.0] * 3, [0.0] * 3
                    a[index], b[index] = limit["lower"], limit["upper"]
                    line("linear_axis", _AXES[index], a, b)
                if all(limit["status"] != "unconstrained" for limit in row["linear"]):
                    corners = list(itertools.product(*[(limit["lower"], limit["upper"])
                                                       for limit in row["linear"]]))
                    for a_index, a in enumerate(corners):
                        for axis in range(3):
                            b_index = a_index ^ (1 << (2 - axis))
                            if a_index < b_index:
                                line("linear_box", _AXES[axis], a, corners[b_index])
            if row["angular"] is not None:
                row["angular_glyph_radius"] = radius
                for index, limit in enumerate(row["angular"]):
                    if limit["status"] == "unconstrained":
                        continue
                    lower, upper = limit["lower"], limit["upper"]
                    # A displayed arc longer than one revolution falsely suggests extra reach.
                    if upper - lower > math.tau:
                        warning("angular_revolution", t("physicsw.angularRevolution"), record.get("id"))
                        continue
                    points = []
                    for step in range(angular_segments + 1):
                        angle = lower + (upper - lower) * step / angular_segments
                        point = [0.0] * 3
                        point[(index + 1) % 3] = radius * math.cos(angle)
                        point[(index + 2) % 3] = radius * math.sin(angle)
                        points.append(point)
                    for a, b in itertools.pairwise(points):
                        line("angular_glyph", _AXES[index], a, b)
        return result


def ppb_value(value):
    value = _finite(value)
    if abs(value) > _PROVIDER_FLOAT_MAX or value != 0 and _float32(value) == 0:
        raise ValueError(t("ppbw.float"))
    return value


class PpbDocument(PhysicsWorkspace):
    """Bind source IDs once. Staged edits share only the unchanged source and indices."""

    def _validate(self, document):
        source, fields, radii = super()._validate(document)
        for field in fields.values():
            ppb_value(field["value"])
        capsules = source.get("capsules")
        if not isinstance(capsules, list):
            raise ValueError(t("physicsw.document"))
        groups = {group["id"] for group in source["groups"]}
        bindings = {}
        for cap in capsules:
            if (not isinstance(cap, dict) or not isinstance(cap.get("id"), str)
                    or cap["id"] in bindings or cap["id"] not in groups
                    or type(cap.get("geometry_supported")) is not bool
                    or not isinstance(cap.get("fields"), dict) or not isinstance(cap.get("geometry"), dict)):
                raise ValueError(t("physicsw.document"))
            active = cap["fields"].values()
            if any(not isinstance(key, str) or key not in fields
                   or fields[key].get("group") != cap["id"] or fields[key].get("active") is not True
                   for key in active):
                raise ValueError(t("physicsw.document"))
            geometry = cap["geometry"]
            if any(not isinstance(geometry.get(key), list) or len(geometry[key]) != 3 for key in ("p1", "p2")):
                raise ValueError(t("physicsw.document"))
            bindings[cap["id"]] = None
            if cap["geometry_supported"]:
                ids = (*geometry["p1"], *geometry["p2"], geometry.get("radius"), geometry.get("enabled"))
                if any(not isinstance(key, str) or key not in active for key in ids) or len(set(ids)) != 8:
                    raise ValueError(t("physicsw.document"))
                if cap.get("frame") == "body-local" and all(fields[key].get("editable") is not False for key in ids[:-1]):
                    bindings[cap["id"]] = ids[:-1]
        self._bindings = bindings
        return source, fields, radii

    def state(self):
        result = super().state()
        for cap in result.get("capsules", ()):
            cap["transfer_supported"] = cap["geometry_supported"] and self._value(cap["geometry"]["radius"]) > 0
        return result

    def geometry(self, capsule_id):
        """Use only active, editable fields in the requested body-local frame."""
        ids = self._bindings.get(capsule_id) if self._document and isinstance(capsule_id, str) else None
        if ids is None:
            raise ValueError(t("ppbw.transfer"))
        values = [self._value(key) for key in ids]
        if values[-1] <= 0:
            raise ValueError(t("ppbw.transfer"))
        return ids, {"p1": values[:3], "p2": values[3:6], "radius": values[6]}
