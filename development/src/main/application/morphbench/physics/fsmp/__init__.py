"""Read, project and export Faster HDT-SMP bone chains in `hdtSkinnedMeshConfigs` XML.

SMP swings a chain as a string of bodies: a `<bone name>` carrying mass, inertia and damping for
every link, and a `<generic-constraint bodyA= bodyB=>` - the joint from a link to its parent,
with limits and stiffness. A bone declared without a body (`<bone name="X"/>`) does not move and
is driven by the animation - it is the anchor everything else swings from; on 3BBB that is
`Breast00`, on a furry tail it is the first link. How many leading links to hold still is
`smpStaticLinks`; at zero the anchor is the chain's parent in the skeleton.

Collisions in SMP come FROM THE MESH, not from capsules on bones: `<per-vertex-shape>` and
`<per-triangle-shape>` name A PART OF THE MESH, and SMP builds the shape from its vertices
itself. Fitted capsules are therefore not carried over here - only the names of the parts the
skin of the chain lies on, with the margin and the penetration from the settings. The file is
hooked to a part through `defaultBBPs.xml` (`<map shape="part" file="..."/>`) or by an
`HDT Skinned Mesh Physics Object` string inside the NIF - that is done by hand, the workbench
does not edit other people's files.

Generated files use `chain_capsules(engine="smp")`, the selected chains and
the `smp*` settings. Imported files retain their numeric source spans.
The preview shows authored joint frames and static ranges.
"""
from __future__ import annotations

import itertools
import math
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from ...common.i18n import t

from ...common import text as _text
from ...common.frames import node_matrix, projected_segments, transform_point
from ...common.numbers import float32, numeric_tokens
from ..common.chains import selected
from .reference import joint_frame, local_frames, project_attachment, project_setup

_TAB = "\t"


def _attr(value) -> str:
    return escape(str(value), {'"': "&quot;"})


def _xyz(tag: str, values, depth: int = 2) -> str:
    x, y, z = (float(v) for v in values)
    return '%s<%s x="%g" y="%g" z="%g"/>' % (_TAB * depth, tag, x, y, z)


def _static_bone(name: str) -> list[str]:
    return ['%s<bone name="%s"/>' % (_TAB, _attr(name))]


def bone_lines(name: str, mass: float, cfg) -> list[str]:
    """The body of one link: its own mass, everything else out of the settings."""
    d = _TAB * 2
    inertia = float(cfg["smpInertia"])
    return [
        '%s<bone name="%s">' % (_TAB, _attr(name)),
        "%s<mass>%g</mass>" % (d, mass),
        _xyz("inertia", (inertia, inertia, inertia)),
        "%s<centerOfMassTransform>" % d,
        '%s<basis x="0" y="0" z="0" w="1"/>' % (_TAB * 3),
        '%s<origin x="0" y="0" z="0"/>' % (_TAB * 3),
        "%s</centerOfMassTransform>" % d,
        "%s<linearDamping>%g</linearDamping>" % (d, float(cfg["smpLinearDamping"])),
        "%s<angularDamping>%g</angularDamping>" % (d, float(cfg["smpAngularDamping"])),
        "%s<gravity-factor>%g</gravity-factor>" % (d, float(cfg["smpGravityFactor"])),
        "%s<friction>%g</friction>" % (d, float(cfg["smpFriction"])),
        "%s<rollingFriction>%g</rollingFriction>" % (d, float(cfg["smpRollingFriction"])),
        "%s<restitution>%g</restitution>" % (d, float(cfg["smpRestitution"])),
        "%s<margin-multiplier>%g</margin-multiplier>" % (d, float(cfg["smpMarginMultiplier"])),
        "%s</bone>" % _TAB,
    ]


def constraint_lines(child: str, parent: str, cfg) -> list[str]:
    """The joint from a link to its parent: limits, stiffnesses and damping out of the settings."""
    d = _TAB * 2
    return [
        '%s<generic-constraint bodyA="%s" bodyB="%s">' % (_TAB, _attr(child), _attr(parent)),
        "%s<frameInB>" % d,
        '%s<basis x="0" y="0" z="0" w="1"/>' % (_TAB * 3),
        '%s<origin x="0" y="0" z="0"/>' % (_TAB * 3),
        "%s</frameInB>" % d,
        "%s<useLinearReferenceFrameA>false</useLinearReferenceFrameA>" % d,
        _xyz("linearLowerLimit", cfg["smpLinearLowerLimit"]),
        _xyz("linearUpperLimit", cfg["smpLinearUpperLimit"]),
        _xyz("angularLowerLimit", cfg["smpAngularLowerLimit"]),
        _xyz("angularUpperLimit", cfg["smpAngularUpperLimit"]),
        _xyz("linearStiffness", cfg["smpLinearStiffness"]),
        _xyz("angularStiffness", cfg["smpAngularStiffness"]),
        _xyz("linearDamping", cfg["smpConstraintLinearDamping"]),
        _xyz("angularDamping", cfg["smpConstraintAngularDamping"]),
        _xyz("linearEquilibrium", (0.0, 0.0, 0.0)),
        _xyz("angularEquilibrium", cfg["smpAngularEquilibrium"]),
        "%s</generic-constraint>" % _TAB,
    ]


def shape_lines(part: str, cfg) -> list[str]:
    """The collision shape over the vertices of a mesh part; it does not collide with itself."""
    d = _TAB * 2
    return [
        '%s<per-vertex-shape name="%s">' % (_TAB, _attr(part)),
        "%s<margin>%g</margin>" % (d, float(cfg["smpMargin"])),
        "%s<penetration>%g</penetration>" % (d, float(cfg["smpPenetration"])),
        "%s<tag>%s</tag>" % (d, escape(part)),
        "%s<no-collide-with-tag>%s</no-collide-with-tag>" % (d, escape(part)),
        "%s</per-vertex-shape>" % _TAB,
    ]


def chain_lines(row: dict, cfg) -> list[str]:
    """One chain: the anchor, the links with bodies, the joint from a link to its parent in it.

    The anchor is the leading links with no skin (`anchors`), the ones the animation drives;
    where there are none it is the first `smpStaticLinks` links, and at zero a bone outside the
    chain (`parent`). A tail with no skin (`tail`) is not written: there is no sense in swinging
    what nobody sees. The parent of a link is taken from the link itself: where a chain branches,
    both branches hang off the same bone and not off whoever stands next in the list.
    """
    tail = set(row.get("tail") or [])
    links = [l for l in row["links"] if l["bone"] not in tail]
    anchors = list(row.get("anchors") or [])
    outside = row.get("parent")
    static_names: list[str] = anchors[:]
    if not static_names:
        static = max(0, int(cfg["smpStaticLinks"]))
        if static == 0 and not outside:
            static = 1                       # no bone tree - the first link is the anchor
        static_names = [l["bone"] for l in links[:static]]
        if not static_names and outside:
            static_names = [outside]
    static_set = set(static_names)
    dropped = t("smp.chainDropped", names=", ".join(sorted(tail))) if tail else ""
    out = ["%s<!-- %s -->" % (_TAB, t("smp.chainNote", chain=row["chain"],
                                      anchors=", ".join(static_names),
                                      links=len(links), dropped=dropped))]
    for name in static_names:
        out += _static_bone(name)
    mass = float(cfg["smpMass"])
    taper = float(cfg["smpMassTaper"])
    for l in links:
        if l["bone"] in static_set:
            continue
        out += bone_lines(l["bone"], mass, cfg)
        mass *= taper
    for l in links:
        if l["bone"] in static_set:
            continue
        parent = l.get("parent") or outside or static_names[0]
        out += constraint_lines(l["bone"], parent, cfg)
    return out


def text(rows: list[dict], chains: list[dict], cfg, title: str | None = None) -> str:
    """The SMP settings XML for the chains given to it.

    `rows` is `MorphBench.chain_capsules("smp")` (the capsules in it go unused: SMP does not
    read them, what is needed here is the anchor and the links), `chains` is the whole of
    `MorphBench.chains()`, purely for the header, and `cfg` the settings with the `smp*` numbers.
    """
    head = ['<?xml version="1.0" encoding="UTF-8"?>', "<!--",
            t("smp.titleFor", title=title) if title else t("smp.title"),
            t("smp.chains")]
    head += ["  " + line.replace("--", "- -") for line in _text.assignments(chains, "smp")]
    head += t("smp.note").splitlines()
    head += ["-->"]
    wanted = selected(rows)
    if not wanted:
        return "\n".join(head + ["<system>",
                                 "%s<!-- %s -->" % (_TAB, t("smp.nothing")),
                                 "</system>"]) + "\n"
    out = head + ["<system>"]
    for r in wanted:
        out += chain_lines(r, cfg)
        out.append("")
    parts: list[str] = []
    for r in wanted:
        for l in r["links"]:
            for part in l["shapes"]:
                if part not in parts:
                    parts.append(part)
    out.append("%s<!-- %s -->" % (_TAB, t("smp.parts")))
    for part in parts:
        out += shape_lines(part, cfg)
    out.append("</system>")
    return "\n".join(out) + "\n"

# ---- checking a ready file ---------------------------------------------------------------------
def check(xml_text: str, bones, shapes=None) -> list[dict]:
    """Does the SMP XML point at things that exist: bones in the skeleton, parts in the mesh.

    SMP lets a broken file through in silence: not a line in the log, simply nothing swings.
    What is caught here pays for itself with the very first typo: an unknown bone in `<bone>`,
    a joint onto a bone nobody declared, a mesh part that is not there, a `<collision>` between
    shapes nobody names, and XML that does not parse. One finding per line: kind, name, where,
    what is wrong.
    """
    known_bones = set(bones)
    known_shapes = None if shapes is None else set(shapes)
    out: list[dict] = []

    def hit(kind, name, where, problem):
        out.append({"kind": kind, "name": name, "where": where, "problem": problem})

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        return [{"kind": "xml", "name": "", "where": "", "problem": t("smp.badXml", error=e)}]
    declared = set()
    for el in root.iter("bone"):
        name = el.get("name") or ""
        declared.add(name)
        if name not in known_bones:
            hit("bone", name, "<bone>", t("smp.noBone"))
    declared_shapes = set()
    for tag in ("per-vertex-shape", "per-triangle-shape"):
        for el in root.iter(tag):
            name = el.get("name") or ""
            declared_shapes.add(name)
            if known_shapes is not None and name not in known_shapes:
                hit("shape", name, "<%s>" % tag, t("smp.noPart"))
    for el in root.iter("generic-constraint"):
        for attr in ("bodyA", "bodyB"):
            name = el.get(attr) or ""
            if name not in declared:
                hit("constraint", name, "<generic-constraint %s>" % attr,
                    t("smp.jointUndeclared") if name in known_bones
                    else t("smp.jointNowhere"))
    names = declared | declared_shapes
    for el in root.iter("collision"):
        for attr in ("a", "b"):
            name = el.get(attr) or ""
            if name and name not in names:
                hit("collision", name, "<collision %s>" % attr, t("smp.collisionUnnamed"))
    return out


_TOKEN = re.compile(r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>|<[^>\"']*(?:\"[^\"]*\"[^>\"']*|'[^']*'[^>\"']*)*>|[^<]+")
_ATTR = re.compile(r"([^\s=/>]+)\s*=\s*([\"'])(.*?)\2", re.DOTALL)
_MESH_TAGS = {"per-vertex-shape", "per-triangle-shape"}
_GROUP_TAGS = {"bone", "generic-constraint", "collision"} | _MESH_TAGS
_VECTOR_TAGS = ("linearLowerLimit", "linearUpperLimit", "angularLowerLimit", "angularUpperLimit")
# These provider values are identities/flags even when their source happens to be decimal.
# Keep their source spans visible for inspection without offering numeric rewriting.
_SYMBOLIC_TAGS = {"useLinearReferenceFrameA", "tag", "can-collide-with-tag", "no-collide-with-tag",
                  "can-collide-with-bone", "no-collide-with-bone", "disable-tag"}
_SYMBOLIC_ATTRIBUTES = {"name", "bodyA", "bodyB", "extends", "template", "file", "shape",
                        "a", "b", "bone", "frameRef"}


def _centre_fields(node):
    """Keep the live translation and quaternion bindings. FSMP reads missing parts as identity."""
    parts = {"origin": [0.0] * 3, "basis": [0.0, 0.0, 0.0, 1.0]}
    seen = set()
    for child in node["children"]:
        tag = child["element"].tag
        if tag not in parts or tag in seen or child["children"]:
            return None
        seen.add(tag)
        parts[tag] = [child["attrs"].get(axis) for axis in "xyzw"[:len(parts[tag])]]
    return parts["origin"] + parts["basis"]


def _xml(text, result, group, field):
    # Refuse declarations before parsing: ElementTree otherwise expands internal entities.
    declarations = re.sub(r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>", "", text)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", declarations, re.IGNORECASE):
        raise ValueError(t("physicsw.entities"))
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError) as error:
        raise ValueError(t("physicsw.xml", error=str(error))) from None
    elements = list(root.iter())
    nodes, stack, index = [], [], 0
    default_group = group(root.tag, tag=root.tag)
    for match in _TOKEN.finditer(text):
        token = match.group()
        if token.startswith(("<!--", "<?", "<![CDATA[")):
            continue
        if token.startswith("</"):
            if stack:
                stack.pop()
            continue
        if token.startswith("<"):
            element = elements[index]
            index += 1
            parent = stack[-1] if stack else None
            owner = parent["group"] if parent else default_group
            if element.tag in _GROUP_TAGS or (parent is not None and parent["parent"] is None):
                label = element.get("name") or element.tag
                if element.tag == "generic-constraint":
                    label = "%s → %s" % (element.get("bodyA", ""), element.get("bodyB", ""))
                extra = {}
                if root.tag == "system" and parent is not None and parent["element"] is root and element.tag in _MESH_TAGS:
                    extra["fsmpMesh"] = {tag: [(child.text or "").strip() for child in element.findall(tag)]
                                         for tag in ("tag", "shared", "can-collide-with-tag", "no-collide-with-tag")}
                owner = group(label, tag=element.tag, name=element.get("name", ""), **extra)
            node = {"element": element, "parent": parent, "group": owner, "attrs": {},
                    "text": [], "children": []}
            if parent is not None:
                parent["children"].append(node)
            nodes.append(node)
            for attr in _ATTR.finditer(token):
                if attr.group(1) in _SYMBOLIC_ATTRIBUTES:
                    continue
                raw_value = attr.group(3)
                left_trimmed = raw_value.lstrip(" \t\r\n")
                literal = left_trimmed.rstrip(" \t\r\n")
                start = match.start() + attr.start(3) + len(raw_value) - len(left_trimmed)
                ident = field(start, start + len(literal), owner, "%s.%s" % (element.tag, attr.group(1)))
                if ident is not None:
                    node["attrs"][attr.group(1)] = ident
            if not token.rstrip().endswith("/>"):
                stack.append(node)
        elif stack:
            stripped = token.strip()
            if stripped:
                offset = len(token) - len(token.lstrip())
                chunks = numeric_tokens(stripped, " \t\r\n,")
                if chunks:
                    spans = [(chunk.start(), chunk.end()) for chunk in chunks]
                else:
                    spans = [(0, len(stripped))]
                for component, (start, end) in enumerate(spans):
                    tag = stack[-1]["element"].tag
                    label = tag if len(spans) == 1 else "%s[%d]" % (tag, component)
                    ident = field(match.start() + offset + start, match.start() + offset + end,
                                  stack[-1]["group"], label)
                    if ident is not None:
                        stack[-1]["text"].append(ident)
                        if tag in _SYMBOLIC_TAGS:
                            result["fields"][-1]["editable"] = False

    inheritance = any("default" in str(element.tag).lower() or element.get("extends") is not None
                      or element.get("template") is not None
                      for element in elements)
    if inheritance:
        result["warnings"].append({"code": "inheritance", "message": t("physicsw.inheritance")})
    # FSMP expands these instructions before parsing the system. Their effects
    # can include new bodies, defaults and constraints outside the visible source.
    pattern_expansion = any(child.tag in ("pattern", "repeat") for child in root)
    if pattern_expansion:
        result["warnings"].append({"code": "pattern_expansion", "message": t("physicsw.patternExpansion")})
    offsets = {}
    for node in nodes:
        if (node["parent"] and node["parent"]["element"] is root and node["element"].tag == "bone"):
            name = node["element"].get("name", "")
            for child in node["children"]:
                if child["element"].tag == "centerOfMassTransform":
                    offsets[name] = _centre_fields(child) if name not in offsets else None

    for node in nodes:
        element = node["element"]
        parent = node["parent"]
        active_location = root.tag == "system" and parent is not None and (
            parent["element"] is root or (parent["element"].tag == "constraint-group"
                                         and parent["parent"] is not None
                                         and parent["parent"]["element"] is root))
        if element.tag != "generic-constraint" or not active_location:
            if str(element.tag).split("}")[-1].endswith("constraint"):
                result["records"].append({"id": "r%d" % len(result["records"]), "type": "raw",
                                          "group": node["group"], "label": element.tag,
                                          "range_supported": False,
                                          "interpretation": t("physicsw.unsupportedConstraint")})
                result["warnings"].append({"code": "unsupported_constraint", "message": t("physicsw.unsupportedConstraint"),
                                           "group": node["group"]})
            continue
        children = node["children"]
        by_tag = {}
        for child in children:
            by_tag.setdefault(child["element"].tag, []).append(child)
        record = {"id": "r%d" % len(result["records"]), "type": "limits", "group": node["group"],
                  "label": "%s → %s" % (element.get("bodyA", ""), element.get("bodyB", "")),
                  "body_a": element.get("bodyA", ""), "body_b": element.get("bodyB", ""),
                  "range_supported": not inheritance and not pattern_expansion, "frame_supported": True,
                  "units": {"linear": "provider_units", "angular": "radians"},
                  "interpretation": t("physicsw.nominal")}
        result["records"].append(record)
        for kind in ("linear", "angular"):
            record[kind] = {}
            for side in ("lower", "upper"):
                tag = kind + side.capitalize() + "Limit"
                found = by_tag.get(tag, [])
                record[kind][side] = [found[-1]["attrs"].get(axis) for axis in "xyz"] if found else [None] * 3
            for parameter in ("stiffness", "damping", "equilibrium"):
                found = by_tag.get(kind + parameter.capitalize(), [])
                if found:
                    record[f"{kind}_{parameter}_fields"] = (
                        [found[0]["attrs"].get(axis) for axis in "xyz"] if len(found) == 1 else None)
        frame_nodes = [child for child in children if child["element"].tag in ("frameInA", "frameInB", "frameInLerp")]
        chosen = frame_nodes[-1] if frame_nodes else None
        frame_tag = chosen["element"].tag if chosen else "frameInB"
        record["frame"] = {"body": element.get("bodyA" if frame_tag == "frameInA" else "bodyB", ""),
                           "source": frame_tag, "origin": [0.0, 0.0, 0.0], "basis": [0.0, 0.0, 0.0, 1.0]}
        if chosen is not None:
            if frame_tag == "frameInLerp" or chosen["element"].attrib:
                record["frame_supported"] = False
            for child in chosen["children"]:
                tag = child["element"].tag
                if tag in ("origin", "basis"):
                    axes = "xyz" if tag == "origin" else "xyzw"
                    record["frame"][tag] = [child["attrs"].get(axis) for axis in axes]
                else:
                    record["frame_supported"] = False
        if any("ref" in str(child["element"].tag).lower() for child in children
               if child["element"].tag != "useLinearReferenceFrameA"):
            record["frame_supported"] = False
        if any("ref" in name.lower() for name in element.attrib if name not in ("bodyA", "bodyB")):
            record["frame_supported"] = False
        if record["frame"]["body"] in offsets:
            record["anchor_com"] = offsets[record["frame"]["body"]]
        ref = by_tag.get("useLinearReferenceFrameA", [])
        # This is a source request, not the solver's effective coordinate convention.
        # FSMP's Spring2 adapter can swap bodies; Spring2 itself projects in its frame A.
        requested_reference = "B"
        if ref:
            setting = (ref[-1]["element"].text or "").strip().lower()
            if setting not in ("true", "false", "0", "1"):
                record["frame_supported"] = False
                requested_reference = None
            else:
                requested_reference = "A" if setting in ("true", "1") else "B"
        record.update(linear_reference=requested_reference,
                      requested_linear_reference=requested_reference,
                      effective_linear_reference=None, linear_reference_scope="source_request_only")
        if any(len(found) > 1 for tag, found in by_tag.items() if tag in _VECTOR_TAGS) or len(frame_nodes) > 1:
            result["warnings"].append({"code": "last_wins", "message": t("physicsw.lastWins"), "group": node["group"]})
        if not record["frame_supported"]:
            result["warnings"].append({"code": "unsupported_frame", "message": t("physicsw.unsupportedFrame"), "group": node["group"]})


def _rotate(quaternion):
    x, y, z, w = quaternion
    size = math.sqrt(sum(value * value for value in quaternion))
    if not math.isfinite(size) or size == 0:
        return None
    x, y, z, w = [value / size for value in quaternion]
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


AXES = ("x", "y", "z")
SPRING_VECTORS = tuple((f"{kind}_{parameter}", kind + parameter.capitalize())
                        for kind in ("linear", "angular")
                        for parameter in ("stiffness", "damping", "equilibrium"))


def project_limits(preview, record, row, mesh_source, mesh_binding, radius, angular_segments):
    """Bind one FSMP constraint. Skeleton and mesh-only guides use separate outputs."""
    frames = preview.frames
    for name, _ in SPRING_VECTORS:
        binding = name + "_fields"
        if binding in row:
            row["declared_" + name] = preview.vector(row.pop(binding), 3)
    if not record.get("range_supported", False):
        return
    for kind in ("linear", "angular"):
        bounds = record.get(kind) or {}
        lower, upper = preview.vector(bounds.get("lower"), 3), preview.vector(bounds.get("upper"), 3)
        if lower is None or upper is None:
            preview.warning("missing_limits", t("physicsw.missingLimits", kind=kind), record.get("id"))
            continue
        lower, upper = list(map(float32, lower)), list(map(float32, upper))
        row[kind] = [{"axis": axis, "lower": lo, "upper": hi,
                      "status": "unconstrained" if lo > hi else "locked" if lo == hi else "limited"}
                     for axis, lo, hi in zip(AXES, lower, upper)]
    if "anchor_com" in record:
        com = preview.vector(record["anchor_com"], 7)
        # calcFrame runs in node space. Generic6DofConstraint subtracts the COM
        # later, in body space. Only plain translations have been verified here.
        if com is None or any(com[3:6]) or not com[6]:
            preview.warning("body_offset", t("physicsw.bodyOffset"), record.get("id"))
            return
    frame = record.get("frame") or {}
    name = frame.get("body")
    driver = mesh_source["frames"].get(name) if mesh_binding and name not in frames else None
    node = node_matrix(driver or frames.get(name))
    origin, basis = preview.vector(frame.get("origin"), 3), preview.vector(frame.get("basis"), 4)
    origin = list(map(float32, origin)) if origin is not None else None
    rotation = _rotate(list(map(float32, basis))) if basis is not None else None
    if not record.get("frame_supported", False) or node is None or origin is None or rotation is None:
        preview.warning("missing_frame", t("physicsw.missingFrame", name=frame.get("body", "")), record.get("id"))
        return
    axes, centre = joint_frame(node, origin, rotation)
    if not all(math.isfinite(value) for row in axes for value in row) or not all(math.isfinite(value) for value in centre):
        preview.warning("missing_frame", t("physicsw.missingFrame", name=frame.get("body", "")), record.get("id"))
        return

    axis_vectors = [[axes[rowno][col] for rowno in range(3)] for col in range(3)]
    if driver:
        # A mesh node can have a different bind pose from the skeleton.
        # Keep its guide out of the skeleton WORLD and joint-frame arrays.
        row["mesh_guide"] = {"block": driver["block"], "nifSha256": mesh_source["sha256"],
                             "binding": mesh_binding, "origin": centre, "axes": axis_vectors}
        preview.warning("missing_frame", t("physicsw.meshGuide", name=name), record["id"])
        lines = preview.result.setdefault("mesh_lines", [])
    else:
        row["world_origin"] = centre
        row["world_axes"] = axis_vectors
        row["rest_node_joint_frames"] = local_frames(record, frames, axes, centre)
        project_setup(row, frames, preview.reference, origin, rotation)
        lines = preview.result["lines"]
    project_attachment(row, frames, preview.reference, mesh_source, mesh_binding, origin, rotation)

    def world(point):
        return transform_point(axes, centre, point)

    def line(kind, axis, a, b):
        if all(map(math.isfinite, a)) and all(map(math.isfinite, b)):
            lines.append({"kind": kind, "record": record["id"], "axis": axis, "a": a, "b": b})

    if row["linear"] is not None:
        for index, limit in enumerate(row["linear"]):
            if limit["status"] == "unconstrained":
                continue
            a, b = [0.0] * 3, [0.0] * 3
            a[index], b[index] = limit["lower"], limit["upper"]
            line("linear_axis", AXES[index], world(a), world(b))
        if all(limit["status"] != "unconstrained" for limit in row["linear"]):
            corners = list(itertools.product(*[(limit["lower"], limit["upper"])
                                               for limit in row["linear"]]))
            for a_index, a in enumerate(corners):
                for axis in range(3):
                    b_index = a_index ^ (1 << (2 - axis))
                    if a_index < b_index:
                        line("linear_box", AXES[axis], world(a), world(corners[b_index]))
    if row["angular"] is not None:
        row["angular_glyph_radius"] = radius
        for index, limit in enumerate(row["angular"]):
            if limit["status"] == "unconstrained":
                continue
            lower, upper = limit["lower"], limit["upper"]
            # A displayed arc longer than one revolution falsely suggests extra reach.
            if upper - lower > math.tau:
                preview.warning("angular_revolution", t("physicsw.angularRevolution"), record.get("id"))
                continue
            points = []
            for step in range(angular_segments + 1):
                angle = lower + (upper - lower) * step / angular_segments
                point = [0.0] * 3
                point[(index + 1) % 3] = radius * math.cos(angle)
                point[(index + 2) % 3] = radius * math.sin(angle)
                points.append(point)
            for a, b in projected_segments(points, world):
                line("angular_glyph", AXES[index], a, b)


def validate_limits(item, fields_by_id):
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
    for name, tag in SPRING_VECTORS:
        binding = item.get(name + "_fields")
        if binding is None:
            continue
        if not isinstance(binding, list) or len(binding) != 3:
            raise ValueError(t("physicsw.document"))
        for axis, ident in zip(AXES, binding, strict=True):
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
