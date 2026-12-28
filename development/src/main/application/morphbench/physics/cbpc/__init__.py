"""Read, project and export CBPC settings for bone chains.

CBPC swings bones by groups of settings, and the bone it swings is named outright: a line
`Bone=Group[=Condition]` in the `[ConfigMap]` section of `CBPCMasterConfig*.txt` puts the bone
into a group, the numbers of the group live in `CBPConfig*.txt` as `Group.parameter value`
lines, and the collisions live in `CBPCollisionConfig*.txt`: the bone is listed under
`[AffectedNodes]`, and beneath a `[Bone]` heading come its shapes in the space of that bone,
in game units - a sphere `x,y,z,r | x,y,z,r`, a capsule `x,y,z,r & x,y,z,r | x,y,z,r & x,y,z,r`,
two halves separated by `|`, one for weight 0 and one for weight 100. CBPC advises bracketing
the links of one chain in `<` and `>`: then they are worked out in order rather than in
whatever order they happen to fall.

Generated files use `chain_capsules(engine="cbpc")` and the selected chains.
Imported files retain their source spans. The preview interpolates endpoints
in the local node frame before applying the node transform.
"""
from __future__ import annotations

import math
import re

from ...common.frames import node_matrix, projected_segments, transform_point
from ...common.i18n import t

from ...common import text as _text
from ...common.numbers import DECIMAL, FLOAT_MAX, NUMBERS, float32, numeric_tokens
from ..common.chains import selected

#: How CBPC spells its own knobs: (name in the file, settings key). The order is the live file's.
_GROUP_SCALARS = (
    ("stiffness", "cbpcStiffness"),
    ("stiffness2", "cbpcStiffness2"),
    ("damping", "cbpcDamping"),
)
_COLLISION_SCALARS = (
    ("collisionFriction", "cbpcCollisionFriction"),
    ("collisionPenetration", "cbpcCollisionPenetration"),
    ("collisionMultipler", "cbpcCollisionMultiplier"),        # CBPC itself spells it that way
    ("collisionMultiplerRot", "cbpcCollisionMultiplierRot"),
    ("collisionElastic", "cbpcCollisionElastic"),
)
_AXES = "XYZ"


def alias(stem: str) -> str:
    """The name of the settings group from the stem of a chain: `NPC EarL [EarL]Bone` -> `MBEarLBone`.
    The tag in brackets can sit in the middle of a bone name as well - the whole tag is dropped."""
    core = re.sub(r"^\s*NPC\s+", "", re.sub(r"\[[^\]]*\]", "", stem))
    return "MB" + re.sub(r"[^A-Za-z0-9]", "", core)


def _num(value) -> str:
    return ("%.3f" % float(value)).rstrip("0").rstrip(".") or "0"


def capsule_line(cap: dict) -> str:
    """One capsule line: the ends with the radius separated by `&`, the weight 0 and weight 100
    halves separated by `|`. The halves are the same: the capsule was fitted to one body."""
    half = "%s & %s" % (",".join(_num(v) for v in (*cap["p1"], cap["radius"])),
                        ",".join(_num(v) for v in (*cap["p2"], cap["radius"])))
    return "%s | %s" % (half, half)


def group_lines(name: str, cfg) -> list[str]:
    """The `Group.parameter value` lines for CBPConfig - the numbers out of the settings."""
    out = ["%s.%s %g" % (name, key, float(cfg[cfgkey])) for key, cfgkey in _GROUP_SCALARS]
    offset = float(cfg["cbpcMaxOffset"])
    for axis in _AXES:
        out.append("%s.%smaxoffset %g" % (name, axis, offset))
        out.append("%s.%sminoffset %g" % (name, axis, -offset))
    out.append("%s.timetick %g" % (name, float(cfg["cbpcTimeTick"])))
    for axis, v in zip(_AXES, cfg["cbpcLinear"]):
        out.append("%s.linear%s %g" % (name, axis, float(v)))
    spread = float(cfg["cbpcSpreadForce"])
    for axis in _AXES:
        for other in _AXES:
            if other != axis:
                out.append("%s.linear%sspreadforce%s %g" % (name, axis, other, spread))
    for axis, v in zip(_AXES, cfg["cbpcRotational"]):
        out.append("%s.rotational%s %g" % (name, axis, float(v)))
    for axis, row in zip(_AXES, cfg["cbpcLinearRotation"]):
        for other, v in zip(_AXES, row):
            out.append("%s.linear%srotation%s %g" % (name, axis, other, float(v)))
    out.append("%s.timeStep %g" % (name, float(cfg["cbpcTimeStep"])))
    for key, cfgkey in _COLLISION_SCALARS:
        out.append("%s.%s %g" % (name, key, float(cfg[cfgkey])))
    push = float(cfg["cbpcCollisionOffset"])
    for axis in _AXES:
        out.append("%s.collision%smaxOffset %g" % (name, axis, push))
        out.append("%s.collision%sminOffset %g" % (name, axis, -push))
    return out


def text(rows: list[dict], chains: list[dict], cfg, title: str | None = None) -> str:
    """The CBPC settings text for the chains given to it.

    `rows` is `MorphBench.chain_capsules("cbpc")`, `chains` is the whole of
    `MorphBench.chains()` (purely for the header: who was given to whom), `cfg` the
    settings with the `cbpc*` numbers. Three sections - three CBPC files; each goes into its own.
    """
    head = ["# " + (t("cbpc.titleFor", title=title) if title else t("cbpc.title")),
            "# " + t("cbpc.chains")]
    head += ["#   " + line for line in _text.assignments(chains, "cbpc")]
    head += ["# " + line for line in t("cbpc.note").splitlines()]
    wanted = selected(rows)
    if not wanted:
        return "\n".join(head + ["# " + t("cbpc.nothing")]) + "\n"

    out = list(head)
    out += ["", "# ---- %s ----" % t("cbpc.partMaster"), "[ConfigMap]"]
    for r in wanted:
        out.append("<")
        out += ["%s=%s" % (l["bone"], alias(r["chain"])) for l in r["links"]]
        out.append(">")

    out += ["", "# ---- %s ----" % t("cbpc.partConfig")]
    for r in wanted:
        out.append("# %s" % r["chain"])
        out += group_lines(alias(r["chain"]), cfg)
        out.append("")

    out += ["# ---- %s ----" % t("cbpc.partCollision"), "[AffectedNodes]"]
    bare = []
    for r in wanted:
        for l in r["links"]:
            if l["capsule"] is None:
                bare.append("# " + t("cbpc.noCapsule", bone=l["bone"], points=l["points"]))
            else:
                out.append(l["bone"])
    out += bare
    for r in wanted:
        for l in r["links"]:
            if l["capsule"] is not None:
                out += ["", "[%s]" % l["bone"], capsule_line(l["capsule"])]
    return "\n".join(out) + "\n"

# ---- checking a ready file ---------------------------------------------------------------------
_KNOWN_SECTIONS = {"options", "settings", "extraoptions", "playernodes", "affectednodes",
                   "collidernodes", "configmap", "playercollisioneventnodes"}
#: Sections whose lines DECLARE names rather than point at the skeleton. The player's own nodes
#: are made by CBPC, and the nodes a collision event may fire from are chosen by the user - in VR
#: those are `LeftWandNode` and `RightWandNode`, which no skeleton file contains. Checking them
#: against the skeleton would report the two wands on every install; the price is that a typo
#: inside these two sections goes unnoticed, and that is the cheaper of the two mistakes.
_DECLARING_SECTIONS = ("playernodes", "playercollisioneventnodes")
_HEADER = re.compile(r"^\[(?P<name>.+)\]\s*(?::\s*[\d.]+)?$")
_NODE_LINE = re.compile(r"^(?P<name>.*?)\s*(?:\((?P<refs>[^)]*)\))?\s*$")


def _numbers(chunk: str) -> bool:
    try:
        [float(x) for x in chunk.split(",")]
        return True
    except ValueError:
        return False


def check(text_in: str, bones) -> list[dict]:
    """Does the CBPC file point at bones the skeleton has, and do the shapes parse.

    One pass reads all three files: the nodes under `[AffectedNodes]` and `[ColliderNodes]`,
    the `[Bone]` headings with their spheres and capsules, the `Bone=Group` lines under
    `[ConfigMap]` (the `<` and `>` brackets are skipped over). A sphere is four numbers per
    half, a capsule twice four separated by `&`, the halves separated by `|`. One finding
    per line: kind, name, where, what is wrong.
    """
    known = set(bones)
    out: list[dict] = []
    section = None
    for no, raw in enumerate(text_in.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line or line in ("<", ">"):
            continue
        head = _HEADER.match(line)
        if head:
            section = head.group("name").strip()        # `[Bone] : 0.5` - with a weight
            if section.lower() not in _KNOWN_SECTIONS and section not in known:
                out.append({"kind": "bone", "name": section,
                            "where": t("cbpc.atSection", line=no, section=section),
                            "problem": t("cbpc.noBone")})
            continue
        low = (section or "").lower()
        if low in _DECLARING_SECTIONS:
            known.add(line)                              # these nodes are not skeleton bones
        elif low in ("affectednodes", "collidernodes"):
            m = _NODE_LINE.match(line)
            names = [m.group("name")] + [r.strip().lstrip("@") for r in (m.group("refs") or "").split(",") if r.strip()]
            for name in names:
                if name and name not in known:
                    out.append({"kind": "bone", "name": name,
                                "where": t("cbpc.atSection", line=no, section=section),
                                "problem": t("cbpc.noBone")})
        elif low == "configmap":
            if "=" not in line:
                continue                    # CBPConfig group lines inside one common text
            bone = line.split("=", 1)[0].strip()
            if bone not in known:
                out.append({"kind": "bone", "name": bone,
                            "where": t("cbpc.atSection", line=no, section="ConfigMap"),
                            "problem": t("cbpc.noBone")})
        elif section and low not in _KNOWN_SECTIONS:
            if "=" in line and "," not in line:
                continue                    # a line of settings, not a shape
            node = _NODE_LINE.match(line)
            declared = node.group("name") if node else ""
            if declared in known:
                # A bone's own section holds shapes, so a line naming another bone is not a
                # broken shape - it is a node declaration that has drifted out of its section.
                # Files assembled out of two configs lose the `[AffectedNodes]` heading between
                # the halves, and then everything after it is registered nowhere.
                out.append({"kind": "node", "name": declared,
                            "where": t("cbpc.atSection", line=no, section=section),
                            "problem": t("cbpc.strayNode")})
                continue
            halves = [h.strip() for h in line.split("|")]
            for half in halves:
                pieces = [p.strip() for p in half.split("&")]
                if len(pieces) not in (1, 2) or not all(_numbers(p) and p.count(",") == 3 for p in pieces):
                    out.append({"kind": "shape", "name": section,
                                "where": t("cbpc.atLine", line=no),
                                "problem": t("cbpc.badShape", line=line)})
                    break
    return out


def _cbpc(text, result, group, field):
    owner = group(t("physicsw.file"), section="")
    section, group_ids, records, cursor = "", {}, {}, 0
    role_sections = {name.lower(): name for name in ("AffectedNodes", "ColliderNodes", "PlayerNodes")}
    non_geometry = set(role_sections) | {"configmap", "options", "extraoptions"}
    declared, scoped, actor_specific = {}, False, False
    shape_contexts = []
    scale_weight = 1.0
    sphere = r"\s*" + r"\s*,\s*".join([DECIMAL] * 4) + r"\s*"
    contact = re.compile(sphere + r"(?:&" + sphere + r")?(?:\|" + sphere + r"(?:&" + sphere + r")?)?\Z", re.ASCII)
    header = re.compile(r"\s*\[(.+)\]\s*(?::\s*(" + DECIMAL + r"))?\s*", re.ASCII)
    for number, raw in enumerate(text.splitlines(keepends=True), 1):
        # CBPC uses # comments. Semicolon-only lines are also preserved as comments.
        line = raw.split("#", 1)[0]
        if line.lstrip().startswith(";"):
            cursor += len(raw)
            continue
        # A node name commonly contains its own [Tag]. Match the final outer bracket.
        header_line = line[1:] if cursor == 0 and line.startswith("\ufeff") else line
        head = header.fullmatch(header_line)
        if head:
            depth = 0
            for character in head.group(1):
                depth += 1 if character == "[" else -1 if character == "]" else 0
                if depth < 0:
                    break
            if depth != 0:
                head = None
        if head:
            section = head.group(1).strip()
            scoped = scoped or section.lower() in role_sections
            actor_specific = actor_specific or section.lower() == "options"
            if head.group(2) is not None:
                # Base CBPC carries the most recent explicit scale across sections.
                scale = float(head.group(2))
                scale_weight = None
                if math.isfinite(scale) and abs(scale) <= FLOAT_MAX:
                    scale_weight = max(0.0, min(1.0, scale))
            owner = group(section, section=section)
            group_ids = {}
            cursor += len(raw)
            continue
        if header_line.lstrip().startswith("["):
            # A malformed header must not attach following shapes to the preceding node.
            section = ""
            cursor += len(raw)
            continue
        if section.lower() in role_sections:
            name = line.strip()
            if section.lower() == "affectednodes":
                name = re.split(r"[,()]", name, maxsplit=1)[0].strip()
            if name and section == role_sections[section.lower()]:
                declared.setdefault(name, []).append((number, section))
            cursor += len(raw)
            continue
        if section and section.lower() not in non_geometry and contact.fullmatch(line):
            parts = line.split("|")
            counts = [part.count("&") + 1 for part in parts]
            # Endpoint topology must match at both actor weights.
            if len(set(counts)) == 1:
                geometry, offset = [], 0
                for weight_index, part in enumerate(parts):
                    ends, end_offset = [], 0
                    for endpoint, chunk in enumerate(part.split("&")):
                        ids = []
                        for component, token in enumerate(NUMBERS.finditer(chunk)):
                            extra = {"component": component, "endpoint": endpoint,
                                     "weight_endpoint": weight_index * 100}
                            if component == 3:
                                extra["minimum"] = 0
                            ids.append(field(cursor + offset + end_offset + token.start(),
                                             cursor + offset + end_offset + token.end(), owner,
                                             "%s[%d]" % (("x", "y", "z", "r")[component], endpoint + 1), **extra))
                        ends.append(ids)
                        end_offset += len(chunk) + 1
                    geometry.append(ends)
                    offset += len(part) + 1
                shape = {"id": "r%d" % len(result["records"]), "type": "contact",
                         "group": owner, "label": section, "node": section, "line": number,
                         "shape": "sphere" if counts[0] == 1 else "capsule",
                         "frame": {"body": section, "source": "node"},
                         "weighted": len(geometry) == 2,
                         "geometry": {"low": geometry[0], "high": geometry[-1]},
                         "interpretation": t("physicsw.contactNominal")}
                result["records"].append(shape)
                shape_contexts.append((shape, scale_weight))
                cursor += len(raw)
                continue
        entry = re.match(r"\s*([^\s=]+)\s*(?:=\s*|\s+)(.+?)\s*$", line)
        if entry and section.lower() not in ("configmap", "affectednodes", "collidernodes", "playernodes"):
            key, value_text = entry.group(1), entry.group(2)
            if re.search(r"(?<!\w)[+-]?(?:nan|inf(?:inity)?)(?!\w)", value_text, re.IGNORECASE):
                result["warnings"].append({"code": "nonfinite", "message": t("physicsw.nonfinite"),
                                           "group": owner, "line": number})
            # A scalar or weight-0/weight-100 pair. Anything else remains opaque.
            tokens = numeric_tokens(value_text, " \t,|=")
            if tokens:
                alias, separator, parameter = key.rpartition(".")
                alias = alias if separator else section or t("physicsw.file")
                parameter = parameter if separator else key
                group_key = (owner, alias)
                if group_key not in group_ids:
                    group_ids[group_key] = group(alias, section=section, alias=alias)
                target = group_ids[group_key]
                ids = [field(cursor + entry.start(2) + token.start(), cursor + entry.start(2) + token.end(),
                             target, parameter, parameter=parameter, endpoint=index)
                       for index, token in enumerate(tokens)]
                if target not in records:
                    record = {"id": "r%d" % len(result["records"]), "type": "raw", "group": target,
                              "label": alias, "parameters": {}, "range_supported": False,
                              "interpretation": t("physicsw.cbpcRaw")}
                    records[target] = record
                    result["records"].append(record)
                # Keep duplicate occurrences rather than silently replacing weight endpoints.
                records[target]["parameters"].setdefault(parameter, []).append(ids)
                cursor += len(raw)
                continue
        stripped = line.strip()
        tokens = numeric_tokens(line, " \t\r\n,&|:")
        if section and section.lower() not in non_geometry and stripped and stripped[0] in "+-.0123456789":
            result["records"].append({"id": "r%d" % len(result["records"]), "type": "raw",
                                      "group": owner, "label": section, "line": number,
                                      "range_supported": False, "interpretation": t("physicsw.unsupportedContact")})
            result["warnings"].append({"code": "unsupported_contact", "message": t("physicsw.unsupportedContact"),
                                       "group": owner, "line": number})
        if tokens:
            for index, token in enumerate(tokens):
                field(cursor + token.start(), cursor + token.end(), owner,
                      t("physicsw.component", index=index + 1), component=index)
        cursor += len(raw)
    for shape, scale in shape_contexts:
        declarations = declared.get(shape["node"], [])
        if actor_specific:
            context = "actor_specific_config"
        elif scale != 1.0:
            context = "nondefault_scale_weight"
        elif not scoped:
            context = "source_snippet"
        elif len(declarations) > 1:
            context = "ambiguous_role"
        elif not declarations:
            context = "undeclared_node"
        elif declarations[0][0] > shape["line"]:
            context = "late_role_declaration"
        elif declarations[0][1] == "ColliderNodes" and shape["node"] == "NPC Root [Root]":
            context = "ground_reference"
        else:
            context = "declared"
        shape["contact_context"] = context
    result["warnings"].append({"code": "cbpc_raw", "message": t("physicsw.cbpcRaw")})


def _cbpc_component(low, high, weight, mix, *, radius):
    """Evaluate the public CBPC offset/radius formulas in literal Float32 order."""
    low, high = float32(low), float32(high)
    if radius and weight in (0.0, 100.0):
        return low if weight == 0.0 else high
    return float32(low + float32(float32(high - low) * mix))


def _contact_wire(endpoints, segments, world, row):
    """Wire curves on the convex hull of one or two spheres, including unequal radii.

    Capsule side rings and generators use the common tangent cone, not a cylinder with an
    averaged radius. When one sphere contains the other their hull is the containing sphere.
    Build in the node frame and project each curve vertex once. Adjacent line
    segments still own independent coordinates for clients editing the preview.
    """
    lines = []
    kind, ident = "contact_" + row["shape"], row["id"]

    def curve(points, axis):
        lines.extend({"kind": kind, "record": ident, "axis": axis, "a": a, "b": b}
                     for a, b in projected_segments(points, world))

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
            curve(points, ("x", "y", "z")[axis])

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
        lines.append({"kind": kind, "record": ident, "axis": "surface",
                      "a": world(rings[0][index]), "b": world(rings[1][index])})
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


CONTEXT_HOLDS = ("actor_specific_config", "nondefault_scale_weight", "ambiguous_role",
                 "undeclared_node", "late_role_declaration", "ground_reference")


def project_contact(preview, row, context_override, contact_segments):
    """Project one interpolated CBPC sphere or capsule into a validated bone frame."""
    weight = preview.result["weight"]
    contact_weight = float32(weight)
    contact_mix = float32(contact_weight * float32(0.01))
    row.update(weight=weight, status="invalid_geometry", local_endpoints=None, world_endpoints=None)
    geometry = row["geometry"]
    low = [preview.vector(endpoint, 4) for endpoint in geometry["low"]]
    high = [preview.vector(endpoint, 4) for endpoint in geometry["high"]]
    if any(endpoint is None or endpoint[3] < 0 for endpoint in low + high):
        preview.warning("invalid_contact", t("physicsw.invalidContact"), row["id"])
        return
    ends = [[_cbpc_component(lo, hi, contact_weight, contact_mix, radius=index == 3)
             for index, (lo, hi) in enumerate(zip(a, b))] for a, b in zip(low, high)]
    if not all(math.isfinite(value) for endpoint in ends for value in endpoint):
        preview.warning("invalid_contact", t("physicsw.invalidContact"), row["id"])
        return
    row["local_endpoints"] = ends
    name = row["node"]
    context = row.get("contact_context")
    if context not in CONTEXT_HOLDS and context_override == "nondefault_scale_weight":
        context = "nondefault_scale_weight"
    if context in CONTEXT_HOLDS:
        row.update(status="withheld_configured_context", contact_context=context)
        if context == "ground_reference":
            preview.warning(context, t("physicsw.groundReference"), row["id"])
        else:
            preview.warning("contact_context_withheld", t("physicsw.contactContextWithheld"), row["id"])
        return
    node = node_matrix(preview.frames.get(name))
    if node is None:
        row["status"] = "unresolved_node" if name not in preview.frames else "unsupported_frame"
        preview.warning("missing_frame", t("physicsw.unresolvedContact", name=name), row["id"])
        return
    scale = math.sqrt(sum(node[index][0] ** 2 for index in range(3)))

    origin = [axis[3] for axis in node[:3]]

    def contact_world(point):
        return transform_point(node, origin, point)

    world_ends = [contact_world(endpoint) + [endpoint[3] * scale] for endpoint in ends]
    world_lines = _contact_wire(ends, contact_segments, contact_world, row)
    if (world_lines is None or not all(math.isfinite(value) for endpoint in world_ends for value in endpoint)
            or not all(math.isfinite(value) for line in world_lines for key in ("a", "b") for value in line[key])):
        preview.warning("invalid_contact", t("physicsw.invalidContact"), row["id"])
        return
    row.update(status="resolved", world_endpoints=world_ends)
    preview.result["lines"].extend(world_lines)


def validate_contact(item, fields_by_id, contact_coordinates, contact_radii):
    if item.get("contact_context") not in (None, "source_snippet", "declared", *CONTEXT_HOLDS):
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
