"""Lossless configuration edits and truthful nominal geometry on synthetic documents only."""
import copy
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

from morphbench.colliders import ColliderSet  # noqa: E402
from morphbench.physics_workspace import PhysicsWorkspace  # noqa: E402
from presenters.physics_document import parse_document  # noqa: E402


XML = '''\ufeff<?xml version="1.0" encoding="UTF-8"?>\r
<system>\r
  <!-- custom 😀 комментарий: 999, <!DOCTYPE is only text -->\r
  <bone name="Anchor"><mass>0</mass></bone>\r
  <bone name="Tip"><mass>  1.250e+0  </mass><opaque value='4.5'>retain me</opaque></bone>\r
  <generic-constraint bodyA="Tip" bodyB="Anchor">\r
    <frameInB><origin x="1" y="2" z="3"/><basis x="0" y="0" z="0" w="2"/></frameInB>\r
    <linearLowerLimit x="-1" y="0" z="1"/>\r
    <linearUpperLimit x="2" y="0" z="-1"/>\r
    <angularLowerLimit x="0" y="0" z="-0.5"/>\r
    <angularUpperLimit x="0" y="0" z="0.5"/>\r
    <unknown flag="yes"><literal>unparsed &amp; safe</literal></unknown>\r
  </generic-constraint>\r
</system>\r
'''
CBPC = '''# 😀 custom file, 999 is a comment\r
[ConfigMap]\r
NPC Ear1=ClawEar=IsRace(123)\r
[Options]\r
TuningMode = 0 # keep\r
ClawEar.Xmaxoffset 0.35 0.50 # weight endpoints\r
ClawEar.Xminoffset -0.35 -0.50\r
ClawEar.linearX 1.0\r
unknown text remains verbatim\r
[NPC Ear1]\r
1,2,3,0.5 & 4,5,6,0.5 | 7,8,9,0.7 & 1,2,3,0.7 # shape\r
[NPC Ear1]\r
0,0,0,1\r
'''
FRAME = [[0, -2, 0, 10], [2, 0, 0, 20], [0, 0, 2, 30], [0, 0, 0, 1]]


def find(document, label):
    return next(field for field in document["fields"] if field["label"] == label)


class TestPhysicsEvidence(unittest.TestCase):
    def test_morph_displacement_keeps_the_float32_input_range_in_strict_json(self):
        np = common.np
        with tempfile.TemporaryDirectory() as temporary:
            bench = common.MorphBench(common.config(temporary))
            shape = common.grid("body", 2, 2)
            largest = np.finfo(np.float32).max
            smallest = np.nextafter(np.float32(0), np.float32(1))
            cases = (
                ("large", (largest, largest, 0), -1.0),
                ("small", (smallest, smallest, 0), 1.0),
                ("control", (0, 3, 4), -0.5),
                ("zero", (0, 0, 0), 1.0),
            )
            indices = np.array([0, shape.vertex_count], dtype="<i4")
            morphs = {
                name: common.Morph(name, "body", indices,
                                   np.array([offset, (largest, 0, 0)], dtype="<f4"))
                for name, offset, _ in cases
            }
            source = Path(temporary) / "body.tri"
            bench.attach(common.model(shape), common.MorphSet(source, "TRIP", {"body": morphs}))
            for name, offset, value in cases:
                with self.subTest(morph=name):
                    bench.set_sliders({name: value}, replace=True)
                    with np.errstate(over="raise", invalid="raise", under="raise"):
                        report = bench.physics_evidence()
                    report = json.loads(json.dumps(report, allow_nan=False))
                    row = report["preview"]["shapes"][0]["morphs"][name]
                    length = math.hypot(*(float(component) for component in offset)) * abs(value)
                    self.assertTrue(math.isclose(row["maxOffsetAtValue"], length, rel_tol=1e-15),
                                    (row["maxOffsetAtValue"], length))
                    self.assertEqual((row["vertices"], row["outOfRangeVertices"]), (1, 1))
                    self.assertEqual(row["deltaSha256"],
                                     sha256(indices.tobytes() + morphs[name].offsets.tobytes()).hexdigest())

    def test_workspace_cli_exports_a_large_finite_morph_displacement(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cfg = common.config(root)
            nif, tri_path, report = (root / name for name in ("body.nif", "body.tri", "evidence.json"))
            verts = [(0, 0, 0), (2, 0, 0), (0, 2, 0)]
            common.write_nif(common.load_pynifly(cfg), nif, {"body": {
                "verts": verts, "tris": [(0, 1, 2)],
                "uvs": [(0, 0), (1, 0), (0, 1)], "normals": [(0, 0, 1)] * 3}},
                game="SKYRIMSE")
            # One TRIP shape, morph, and vertex. Keep the large scale in the
            # Float32 multiplier field to exercise the reader's full range.
            scale = float(common.np.float32(1e30))
            tri_path.write_bytes(b"PIRT\x01\x00\x04body\x01\x00\x05Large"
                                 + struct.pack("<fHH3h", scale, 1, 0, 1, 1, 0))
            expected = math.hypot(scale, scale)
            command = [sys.executable, str(common.ROOT / "mb.py"), "workspace", str(nif),
                       "--tri", str(tri_path), "--slider", "Large=1", "--parity-out", str(report)]
            completed = subprocess.run(command, capture_output=True, cwd=root)
            self.assertEqual(completed.returncode, 0, completed.stderr.decode("utf-8"))
            parsed = json.loads(report.read_bytes())
            json.dumps(parsed, allow_nan=False)
            self.assertTrue(math.isclose(parsed["preview"]["shapes"][0]["morphs"]["Large"]["maxOffsetAtValue"],
                                         expected, rel_tol=1e-15))

    def test_records_exact_xml_and_rest_frames_independently_of_a_paused_trace(self):
        with tempfile.TemporaryDirectory() as temporary:
            trace = Path(temporary) / "trace.json"
            trace.write_bytes(b"{}")
            bench = common.MorphBench(common.config(temporary))
            body = common.grid("body", 3, 3)
            fur = common.grid("fur", 3, 3)
            fur.block = 116
            belly = common.Bone("Belly", {0: 0.25}, block=9, node_name="Belly", wrapper_labels=("Bell",))
            fur.bones["Belly"] = belly
            fur.skin_bones[9] = belly
            parent = common.np.array(FRAME, dtype=float)
            local = common.np.eye(4)
            local[1, 3] = 4
            rig = ColliderSet(Path(temporary) / "skeleton.nif", {},
                              {"Anchor": parent, "Tip": parent @ local}, parents={"Tip": "Anchor"})
            morph = common.Morph("Shape", "body", common.np.array([0]), common.np.array([[0, 2, 0]]))
            morphs = common.MorphSet(Path(temporary) / "body.tri", "TRIP", {"body": {"Shape": morph}})
            bench.attach(common.model(body, fur), morphs, rig)
            bench.set_slider("Shape", 0.5)
            document = parse_document("fsmp", XML, source_name="test.xml")
            bench.physics_replace(document)
            field = next(field for field in document["fields"] if field["value"] == 1.25)
            bench.physics_set(field["id"], 2)
            result = bench.physics_evidence(runtime_evidence=trace, runtime_stage="provider-write",
                                            runtime_animation="paused")
            json.dumps(result, allow_nan=False)
            self.assertEqual(result["runtimeChecks"], {"animationWriteback": "unverified"})
            self.assertEqual(result["runtimeObservation"]["animation"], "paused")
            self.assertEqual(result["runtimeObservation"]["source"]["sha256"], sha256(b"{}").hexdigest())
            self.assertEqual(result["skeleton"]["nodes"]["Tip"]["restParentRelative"], local.tolist())
            self.assertEqual(result["skeleton"]["nodes"]["Tip"]["restWorld"], (parent @ local).tolist())
            physics = result["physics"]["document"]
            self.assertEqual(physics["source"]["text"], XML)
            self.assertEqual(physics["export"]["text"], XML.replace("1.250e+0", "2"))
            figures = {row["name"]: row for row in result["preview"]["shapes"]}
            self.assertEqual(result["preview"]["morphValues"], [("Shape", 0.5)])
            self.assertEqual(figures["body"]["morphs"]["Shape"]["maxOffsetAtValue"], 1.0)
            self.assertEqual(figures["fur"]["morphs"]["Shape"]["status"], "missing")
            self.assertEqual(figures["fur"]["bones"],
                             [{"name": "Belly", "nodeName": "Belly", "block": 9, "wrapperLabels": ["Bell"],
                               "nameDiscrepancy": True, "weights": [(0, 0.25)]}])

    def test_workspace_cli_exports_once_and_reports_unresolved_cbpc_preview(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config, report = root / "source.txt", root / "evidence.json"
            config.write_bytes(CBPC.encode("utf-8"))
            command = [sys.executable, str(common.ROOT / "mb.py"), "workspace",
                       "--kind", "cbpc", "--physics-config", str(config)]
            incorrect = subprocess.run(command + ["--parity-out", str(report), "--runtime-stage", "provider-read"],
                                       capture_output=True)
            self.assertNotEqual(incorrect.returncode, 0)
            self.assertFalse(report.exists())
            command += ["--parity-out", str(report)]
            passed = subprocess.run(command, capture_output=True)
            self.assertEqual(passed.returncode, 0, passed.stderr.decode("utf-8"))
            result = json.loads(report.read_bytes())
            self.assertEqual(result["physics"]["document"]["export"]["sha256"], sha256(config.read_bytes()).hexdigest())
            self.assertIsNone(result["runtimeObservation"])
            self.assertEqual(result["runtimeChecks"]["handContact"], "unverified")
            self.assertEqual(result["runtimeChecks"]["cbpcEventPoseAlignment"], "unverified")
            self.assertEqual(result["offlineChecks"]["cbpcSpatialFit"], "no_resolved_geometry")
            contacts = [row for row in result["physics"]["records"] if row["type"] == "contact"]
            self.assertEqual(len(contacts), 2)
            for row in contacts:
                self.assertEqual(row["status"], "withheld_configured_context")
                self.assertIsNotNone(row["local_endpoints"])
                self.assertIsNone(row["world_endpoints"])
            replacement = subprocess.run(command, capture_output=True)
            self.assertNotEqual(replacement.returncode, 0)
            self.assertEqual(json.loads(report.read_bytes()), result)


class TestLosslessDocuments(unittest.TestCase):
    def test_explicit_mesh_declarations_resolve_against_current_file(self):
        text = '''<system>
<per-triangle-shape name="Patch"><tag>shape.contact</tag><shared>external</shared></per-triangle-shape>
<per-vertex-shape name="patch"><can-collide-with-tag>peer</can-collide-with-tag></per-vertex-shape>
<per-vertex-shape name="Doubled"/><per-vertex-shape/>
<other><per-triangle-shape name="not-a-top-level-declaration"/></other>
</system>'''
        document = parse_document("fsmp", text)
        with tempfile.TemporaryDirectory() as temporary:
            bench = common.MorphBench(common.config(temporary))
            bench.physics_replace(document)
            self.assertEqual([row["status"] for row in bench.physics_collision_meshes()],
                             ["no-model", "no-model", "no-model", "unnamed"])
            patch = common.grid("Patch", 3, 3)
            patch.file_visibility["state"] = "hidden"
            model = common.model(patch, common.grid("Doubled", 3, 3))
            model.duplicate_shape_names.add("Doubled")
            bench.attach(model)
            bench.physics_replace(document)
            rows = bench.physics_collision_meshes()
            self.assertEqual([row["status"] for row in rows], ["file-match", "missing", "ambiguous", "unnamed"])
            self.assertEqual((rows[0]["vertices"], rows[0]["triangles"], rows[0]["fileVisibility"]), (9, 8, "hidden"))
            self.assertEqual(rows[0]["sourceSettings"]["tag"], ["shape.contact"])
            self.assertEqual(rows[0]["sourceSettings"]["shared"], ["external"])
            self.assertEqual(rows[1]["sourceSettings"]["can-collide-with-tag"], ["peer"])
            self.assertEqual(bench.physics_export(), text)
            bad = copy.deepcopy(document)
            next(group for group in bad["groups"] if "fsmpMesh" in group)["fsmpMesh"]["shared"] = "external"
            with self.assertRaises(ValueError):
                bench.physics_replace(bad)
            self.assertEqual(bench.physics_collision_meshes(), rows)

    def test_unchanged_xml_and_cbpc_preserve_all_characters(self):
        for kind, text in (("fsmp", XML), ("cbpc", CBPC)):
            with self.subTest(kind=kind):
                owner = PhysicsWorkspace(parse_document(kind, text))
                self.assertEqual(owner.export_text().encode("utf-8"), text.encode("utf-8"))
                self.assertFalse(owner.state()["dirty"])
                json.dumps(owner.state(), allow_nan=False)

    def test_one_edit_replaces_only_the_numeric_span(self):
        document = parse_document("fsmp", XML)
        mass = next(field for field in document["fields"] if field["label"] == "mass" and field["value"] > 0)
        owner = PhysicsWorkspace(document)
        owner.set(mass["id"], 2.75)
        self.assertEqual(owner.export_text(), XML[:mass["start"]] + "2.75" + XML[mass["end"]:])
        self.assertEqual(owner.state()["document"], document)
        self.assertEqual(owner.state()["edits"], {mass["id"]: 2.75})
        owner.set(mass["id"], mass["value"])
        self.assertEqual(owner.export_text(), XML)
        self.assertFalse(owner.state()["dirty"])

    def test_multiple_different_length_edits_keep_original_positions(self):
        document = parse_document("fsmp", XML)
        owner = PhysicsWorkspace(document)
        selected = document["fields"][::4]
        expected = XML
        for field in selected:
            owner.set(field["id"], 100.25)
        for field in reversed(selected):
            expected = expected[:field["start"]] + "100.25" + expected[field["end"]:]
        self.assertEqual(owner.export_text(), expected)
        reparsed = parse_document("fsmp", owner.export_text())
        self.assertEqual(len(reparsed["fields"]), len(document["fields"]))

    def test_unordered_adjacent_spans_preserve_untouched_source(self):
        prefix, suffix = "\ufeff# custom \U0001f600 999\r\n", "\r\nunknown=5.00 # retain\r\n"
        source = prefix + "12|003.00|-4e+1" + suffix
        start = len(prefix)
        fields = [{"id": "first", "start": start, "end": start + 1, "value": 1},
                  {"id": "second", "start": start + 1, "end": start + 2, "value": 2},
                  {"id": "third", "start": start + 3, "end": start + 9, "value": 3},
                  {"id": "untouched", "start": start + 10, "end": start + 15, "value": -40}]
        edits = {"third": 0.5, "first": -20.125, "second": 3000}
        for ordered in (fields, fields[::-1], fields[2:] + fields[:2]):
            with self.subTest(order=[field["id"] for field in ordered]):
                document = {"kind": "cbpc", "text": source, "fields": ordered,
                            "vendor": {"unknown": ["preserve", 7]}}
                owner = PhysicsWorkspace(document)
                before = owner.state()
                for ident, value in edits.items():
                    owner.set(ident, value)
                expected = prefix + "-20.1253000|0.5|-4e+1" + suffix
                self.assertEqual(owner.export_text().encode("utf-8"), expected.encode("utf-8"))
                self.assertEqual(owner.state()["document"], before["document"])
                for ident, value in (("second", 2), ("third", 3), ("first", 1)):
                    owner.set(ident, value)
                self.assertEqual(owner.export_text().encode("utf-8"), source.encode("utf-8"))
                self.assertFalse(owner.state()["dirty"])

    def test_cbpc_conditions_names_comments_and_unknown_lines_survive(self):
        document = parse_document("cbpc", CBPC)
        owner = PhysicsWorkspace(document)
        self.assertFalse(any("123" == CBPC[field["start"]:field["end"]] for field in document["fields"]))
        clamp = find(document, "Xmaxoffset")
        owner.set(clamp["id"], 0.4)
        self.assertEqual(owner.export_text(), CBPC[:clamp["start"]] + "0.4" + CBPC[clamp["end"]:])
        envelope = owner.envelopes({"NPC Ear1": FRAME})
        self.assertFalse(envelope["lines"])
        shapes = [row for row in envelope["records"] if row["type"] == "contact"]
        self.assertEqual([row["contact_context"] for row in shapes], ["actor_specific_config"] * 2)
        self.assertTrue(all(row["local_endpoints"] and row["world_endpoints"] is None for row in shapes))
        self.assertTrue(any(row["type"] == "raw" for row in envelope["records"]))
        self.assertTrue(any(row["code"] == "cbpc_raw" for row in envelope["warnings"]))
        groups = [group["id"] for group in document["groups"] if group["label"] == "NPC Ear1"]
        self.assertEqual(len(groups), 2)
        self.assertNotEqual(groups[0], groups[1])

    def test_invalid_edits_are_atomic_and_reads_are_copies(self):
        owner = PhysicsWorkspace(parse_document("fsmp", XML))
        before = owner.state()
        for value in (float("nan"), float("inf"), -float("inf"), "2", True, None, 10 ** 500):
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                owner.set("f0", value)
            self.assertEqual(owner.state(), before)
        with self.assertRaises(ValueError):
            owner.set("absent", 2)
        before["fields"][0]["value"] = 999
        self.assertNotEqual(before, owner.state())
        self.assertEqual(owner.export_text(), XML)

    def test_invalid_replace_is_atomic(self):
        owner = PhysicsWorkspace(parse_document("fsmp", XML))
        before = owner.state()
        for mutation in (lambda doc: doc["fields"].append(copy.deepcopy(doc["fields"][0])),
                         lambda doc: doc["fields"][0].update(start=-1),
                         lambda doc: doc["fields"][0].update(value=999),
                         lambda doc: doc["records"].append("invalid")):
            document = copy.deepcopy(before["document"])
            mutation(document)
            with self.assertRaises(ValueError):
                owner.replace(document)
            self.assertEqual(owner.state(), before)

    def test_malformed_xml_and_entity_declarations_are_rejected(self):
        for source in ("<system><bone></system>", "<!DOCTYPE x [<!ENTITY e '1'>]><x>&e;</x>",
                       "<!DOCTYPE x SYSTEM 'file:///C:/private.txt'><x/>"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                parse_document("xml", source)

    def test_invalid_node_identities_reject_replace_before_geometry_and_preserve_edits(self):
        document = parse_document("fsmp", XML)
        owner = PhysicsWorkspace(document)
        owner.set("f0", 2)
        before = owner.state()
        for key in ("frame", "body_a", "body_b"):
            for value in ([], {}, None, True, 123):
                broken = copy.deepcopy(document)
                record = broken["records"][0]
                if key == "frame":
                    record["frame"]["body"] = value
                else:
                    record[key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    owner.replace(broken)
                self.assertEqual(owner.state(), before)
        self.assertTrue(owner.envelopes({"Anchor": FRAME})["lines"])

    def test_numeric_entities_and_string_identifiers_are_never_rewritten(self):
        source = '<system><bone name="123"><mass>&#49;</mass><tag>1</tag></bone></system>'
        document = parse_document("fsmp", source)
        self.assertFalse(any(field["label"] in ("bone.name", "mass") for field in document["fields"]))
        tag = find(document, "tag")
        owner = PhysicsWorkspace(document)
        with self.assertRaises(ValueError):
            owner.set(tag["id"], 2)
        self.assertEqual(owner.export_text(), source)

    def test_numeric_provider_identities_and_template_names_are_not_editable(self):
        source = ('<system><bone name="123" template="456"><mass>1</mass>'
                  '<can-collide-with-bone>789</can-collide-with-bone>'
                  '<no-collide-with-bone>12</no-collide-with-bone>'
                  '<can-collide-with-tag>34</can-collide-with-tag>'
                  '<disable-tag>56</disable-tag></bone></system>')
        document = parse_document("fsmp", source)
        owner = PhysicsWorkspace(document)
        self.assertFalse(any(field["label"] in ("bone.name", "bone.template") for field in document["fields"]))
        for field in document["fields"]:
            if field["label"] != "mass":
                with self.subTest(label=field["label"]), self.assertRaises(ValueError):
                    owner.set(field["id"], 999)
        self.assertEqual(owner.export_text(), source)

    def test_resource_limits_are_explicit(self):
        with self.assertRaises(ValueError):
            parse_document("fsmp", XML, max_chars=len(XML) - 1)
        with self.assertRaises(ValueError):
            parse_document("fsmp", XML, max_fields=1)
        with self.assertRaises(ValueError):
            PhysicsWorkspace(parse_document("fsmp", XML), max_chars=100)

    def test_numeric_text_vectors_and_nonfinite_values(self):
        source = '<system><custom xyz="NaN">1, 2e-3, -4</custom><mass>Inf</mass></system>'
        document = parse_document("fsmp", source)
        self.assertEqual([field["value"] for field in document["fields"]], [1, 0.002, -4])
        self.assertEqual(len([row for row in document["warnings"] if row["code"] == "nonfinite"]), 2)
        self.assertEqual(PhysicsWorkspace(document).export_text(), source)

    def test_numeric_edits_require_separators_between_source_tokens(self):
        cases = (("fsmp", "<system><opaque>1-2</opaque><custom>1, -2</custom></system>", "1, -2", "1, 3"),
                 ("cbpc", "Tail.opaque 1-2\r\nTail.offset 1 | -2\r\n[Tail]\r\n1-2\r\n", "1 | -2", "1 | 3"))
        for kind, source, original, edited in cases:
            with self.subTest(kind=kind):
                document = parse_document(kind, source)
                self.assertEqual([field["value"] for field in document["fields"]], [1, -2])
                owner = PhysicsWorkspace(document)
                self.assertEqual(owner.export_text(), source)
                owner.set(document["fields"][1]["id"], 3)
                output = owner.export_text()
                self.assertEqual(output, source.replace(original, edited))
                self.assertEqual([field["value"] for field in parse_document(kind, output)["fields"]], [1, 3])


class TestConfiguredGeometry(unittest.TestCase):
    def test_declared_linear_equilibrium_does_not_infer_missing_values_or_world_geometry(self):
        entries = [
            ('', None, False),
            ('<linearEquilibrium x="0.1" y="0"/>', None, True),
            ('<linearEquilibrium x="NaN" y="0" z="0"/>', None, True),
            ('<linearEquilibrium x="0.1" y="0" z="0"/>'
             '<linearEquilibrium x="0" y="0" z="0"/>', None, True),
            ('<linearEquilibrium x="0.1" y="0" z="0"/>', [0.1, 0.0, 0.0], True),
        ]
        for declaration, expected, present in entries:
            with self.subTest(declaration=declaration):
                source = XML.replace('</generic-constraint>', declaration + '</generic-constraint>')
                source = source.replace('bodyA="Tip"', 'bodyA="Tip" template="unresolved"')
                document = parse_document("fsmp", source)
                envelopes = PhysicsWorkspace(document).envelopes({"Anchor": FRAME})
                row = envelopes["records"][0]
                self.assertEqual("declared_linear_equilibrium" in row, present)
                self.assertEqual(row.get("declared_linear_equilibrium"), expected)
                self.assertNotIn("linear_equilibrium_fields", row)
                self.assertNotIn("world_origin", row)
                self.assertEqual(envelopes["lines"], [])
                self.assertIsNone(row["effective_linear_reference"])

    def test_rest_joint_pivots_use_both_node_frames_and_do_not_infer_solver_reference(self):
        source = ('<system><generic-constraint bodyA="A" bodyB="B"><frameInA/>'
                  '<linearLowerLimit x="-.15" y="-.15" z="-.15"/>'
                  '<linearUpperLimit x=".15" y=".15" z=".15"/>'
                  '<angularLowerLimit x="0" y="0" z="0"/>'
                  '<angularUpperLimit x="0" y="0" z="0"/></generic-constraint></system>')
        for a in ([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], FRAME):
            b = copy.deepcopy(a)
            for axis in range(3):
                b[axis][3] += a[axis][1]  # B is one local Y unit from A.
            for flag, requested in (("", "B"), ("false", "B"), ("true", "A")):
                with self.subTest(frame=a, flag=flag):
                    xml = source.replace('</generic-constraint>',
                        ('<useLinearReferenceFrameA>' + flag + '</useLinearReferenceFrameA>' if flag else '')
                        + '</generic-constraint>')
                    owner = PhysicsWorkspace(parse_document("fsmp", xml))
                    row = owner.envelopes({"A": a, "B": b})["records"][0]
                    self.assertEqual(row["requested_linear_reference"], requested)
                    self.assertEqual(row["linear_reference_scope"], "source_request_only")
                    self.assertIsNone(row["effective_linear_reference"])
                    self.assertEqual(row["world_origin"], [a[axis][3] for axis in range(3)])
                    local = row["rest_node_joint_frames"]
                    self.assertEqual([local["a"]["matrix"][axis][3] for axis in range(3)], [0, 0, 0])
                    self.assertEqual([local["b"]["matrix"][axis][3] for axis in range(3)], [0, -1, 0])
                    self.assertEqual(owner.export_text(), xml)
                    missing = owner.envelopes({"A": a})["records"][0]
                    self.assertIsNone(missing["rest_node_joint_frames"]["b"]["matrix"])
                    nonuniform = copy.deepcopy(b)
                    for axis in range(3):
                        nonuniform[axis][0] *= 2
                    for unsupported in (nonuniform, {"source": "ragdoll", "matrix": b}):
                        hidden = owner.envelopes({"A": a, "B": unsupported})["records"][0]
                        self.assertIsNone(hidden["rest_node_joint_frames"]["b"]["matrix"])

    def test_legacy_source_reference_is_migrated_without_preserving_effective_claim(self):
        document = parse_document("fsmp", XML)
        record = document["records"][0]
        record.pop("requested_linear_reference")
        record.pop("linear_reference_scope")
        record["effective_linear_reference"] = "B"
        owner = PhysicsWorkspace(document)
        row = owner.state()["records"][0]
        self.assertEqual(row["requested_linear_reference"], "B")
        self.assertEqual(row["linear_reference"], "B")  # Deprecated source-request alias only.
        self.assertEqual(row["linear_reference_scope"], "source_request_only")
        self.assertIsNone(row["effective_linear_reference"])
        self.assertEqual(owner.export_text(), XML)

    def test_frame_quaternion_uniform_scale_and_inverted_axis(self):
        owner = PhysicsWorkspace(parse_document("fsmp", XML))
        result = owner.envelopes({"Anchor": FRAME}, angular_segments=4)
        row = result["records"][0]
        self.assertEqual(row["world_origin"], [6, 22, 36])
        self.assertEqual([axis["status"] for axis in row["linear"]], ["limited", "locked", "unconstrained"])
        xline = next(line for line in result["lines"] if line["kind"] == "linear_axis" and line["axis"] == "x")
        self.assertEqual(xline["a"], [6, 20, 36])
        self.assertEqual(xline["b"], [6, 26, 36])
        self.assertFalse(any(line["kind"] == "linear_box" for line in result["lines"]))
        arcs = [line for line in result["lines"] if line["kind"] == "angular_glyph" and line["axis"] == "z"]
        self.assertEqual(len(arcs), 4)
        self.assertAlmostEqual(arcs[0]["a"][0], 6 + 2 * math.sin(0.5))
        self.assertAlmostEqual(arcs[0]["a"][1], 22 + 2 * math.cos(0.5))
        json.dumps(result, allow_nan=False)

    def test_edited_limits_drive_geometry_without_reparsing(self):
        document = parse_document("fsmp", XML)
        owner = PhysicsWorkspace(document)
        owner.set(find(document, "linearUpperLimit.x")["id"], 4)
        result = owner.envelopes({"Anchor": FRAME})
        xline = next(line for line in result["lines"] if line["kind"] == "linear_axis" and line["axis"] == "x")
        self.assertEqual(xline["b"], [6, 30, 36])

    def test_last_authored_joint_frame_defines_one_rest_frame_for_either_reference(self):
        # FSMP readGenericConstraintTemplate replaces the frame; calcFrame derives the
        # other body's frame from the same world transform, before any solver motion.
        frame_a = '<frameInA><origin x="4" y="5" z="6"/></frameInA>'
        source = XML.replace('<frameInB>', frame_a + '<frameInB>')
        frames = {"Anchor": FRAME, "Tip": [[1, 0, 0, 100], [0, 1, 0, 200], [0, 0, 1, 300], [0, 0, 0, 1]]}
        for reference in ("false", "true"):
            with self.subTest(reference=reference):
                document = parse_document("fsmp", source.replace('</generic-constraint>',
                    '<useLinearReferenceFrameA>' + reference + '</useLinearReferenceFrameA></generic-constraint>'))
                result = PhysicsWorkspace(document).envelopes(frames)
                self.assertEqual(result["records"][0]["world_origin"], [6, 22, 36])
                self.assertEqual(result["records"][0]["frame"]["source"], "frameInB")
                self.assertTrue(any(row["code"] == "last_wins" for row in result["warnings"]))
                self.assertTrue(result["lines"])
        source = XML.replace('</frameInB>', '</frameInB>' + frame_a)
        result = PhysicsWorkspace(parse_document("fsmp", source)).envelopes(frames)
        self.assertEqual(result["records"][0]["world_origin"], [104, 205, 306])
        self.assertEqual(result["records"][0]["frame"]["source"], "frameInA")

    def test_default_frame_and_missing_range_are_not_invented(self):
        source = '<system><generic-constraint bodyA="A" bodyB="B"><linearLowerLimit x="0" y="0" z="0"/></generic-constraint></system>'
        result = PhysicsWorkspace(parse_document("fsmp", source)).envelopes({"B": FRAME})
        self.assertFalse(result["lines"])
        self.assertEqual(result["records"][0]["world_origin"], [10, 20, 30])
        self.assertIsNone(result["records"][0]["linear"])
        self.assertTrue(any(item["code"] == "missing_limits" for item in result["warnings"]))

    def test_inheritance_and_unsupported_frame_semantics_withhold_geometry(self):
        sources = (XML.replace('<bone name="Anchor">', '<bone name="Anchor" extends="base">'),
                   XML.replace('<bone name="Anchor">', '<bone name="Anchor" template="external">'),
                   XML.replace('bodyA="Tip"', 'template="external" bodyA="Tip"'),
                   XML.replace("frameInB", "frameInLerp"), XML.replace("<frameInB>", '<frameInB frameRef="A">'))
        for source in sources:
            with self.subTest(source=source[:50]):
                result = PhysicsWorkspace(parse_document("fsmp", source)).envelopes({"Anchor": FRAME})
                self.assertFalse(result["lines"])
                self.assertTrue(result["warnings"])

    def test_only_fsmp_system_and_top_level_constraint_groups_get_spatial_records(self):
        for scope, claims_range in (("constraint-group", True), ("bone", False), ("unknown", False)):
            with self.subTest(scope=scope):
                source = XML.replace("<generic-constraint ", f"<{scope}><generic-constraint ").replace(
                    "</generic-constraint>", f"</generic-constraint></{scope}>")
                workspace = PhysicsWorkspace(parse_document("fsmp", source))
                result = workspace.envelopes({"Anchor": FRAME})
                self.assertEqual(result["records"][0]["type"], "limits" if claims_range else "raw")
                self.assertEqual(bool(result["lines"]), claims_range)
                self.assertEqual(workspace.export_text(), source)
        source = XML.replace("<system>", "<unknown>").replace("</system>", "</unknown>")
        self.assertFalse(PhysicsWorkspace(parse_document("fsmp", source)).envelopes({"Anchor": FRAME})["lines"])

    def test_fsmp_pattern_and_body_offset_do_not_claim_a_verified_spatial_preview(self):
        pattern = XML.replace("<system>", '<system><pattern name="author.tail"/>')
        offset = XML.replace('<bone name="Anchor">', '<bone name="Anchor"><centerOfMassTransform>'
                             '<origin x="9" y="0" z="0"/></centerOfMassTransform>')
        for source, warning, expected_kind in ((pattern, "pattern_expansion", None), (offset, "body_offset", "limited")):
            with self.subTest(warning=warning):
                document = parse_document("fsmp", source)
                workspace = PhysicsWorkspace(document)
                result = workspace.envelopes({"Anchor": FRAME})
                self.assertFalse(result["lines"])
                linear = result["records"][0]["linear"]
                self.assertEqual(linear[0]["status"] if linear else None, expected_kind)
                self.assertIn(warning, {row["code"] for row in result["warnings"]})
                self.assertEqual(workspace.export_text(), source)

    def test_only_the_selected_fsmp_body_offset_can_withhold_a_rest_guide(self):
        frame_a = XML.replace('bodyA="Tip" bodyB="Anchor"', 'bodyA="Anchor" bodyB="Tip"').replace(
            "frameInB", "frameInA")
        default_b = XML.replace(
            '<frameInB><origin x="1" y="2" z="3"/><basis x="0" y="0" z="0" w="2"/></frameInB>', "")
        for label, source in (("A", frame_a), ("B", XML), ("default B", default_b)):
            with self.subTest(frame=label):
                expected = PhysicsWorkspace(parse_document("fsmp", source)).envelopes({"Anchor": FRAME})
                offset = source.replace('<bone name="Tip">', '<bone name="Tip"><centerOfMassTransform>'
                                        '<origin x="9" y="0" z="0"/></centerOfMassTransform>')
                workspace = PhysicsWorkspace(parse_document("fsmp", offset))
                actual = workspace.envelopes({"Anchor": FRAME})
                self.assertTrue(expected["lines"])
                self.assertEqual(actual["lines"], expected["lines"])
                self.assertTrue(actual["records"][0]["frame_supported"])
                self.assertEqual(actual["records"][0]["world_origin"], expected["records"][0]["world_origin"])
                self.assertNotIn("body_offset", {row["code"] for row in actual["warnings"]})
                self.assertEqual(workspace.export_text(), offset)

    def test_missing_sheared_reflected_and_nonfinite_frames_are_withheld(self):
        bad_frames = ({}, {"Anchor": [[1, 1, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]},
                      {"Anchor": [[-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]},
                      {"Anchor": [[float("nan"), 0, 0, 0]]})
        for frames in bad_frames:
            result = PhysicsWorkspace(parse_document("fsmp", XML)).envelopes(frames)
            self.assertFalse(result["lines"])
            self.assertTrue(any(item["code"] == "missing_frame" for item in result["warnings"]))

    def test_overflow_source_numbers_remain_opaque(self):
        source = XML.replace('linearUpperLimit x="2"', 'linearUpperLimit x="1e999"')
        document = parse_document("fsmp", source)
        self.assertTrue(any(item["code"] == "nonfinite" for item in document["warnings"]))
        owner = PhysicsWorkspace(document)
        self.assertEqual(owner.export_text(), source)
        self.assertIsNone(owner.envelopes({"Anchor": FRAME})["records"][0]["linear"])

    def test_padded_fsmp_limit_keeps_source_whitespace_during_numeric_edit(self):
        source = XML.replace('linearUpperLimit x="2"', 'linearUpperLimit x="  \t2\r\n  "')
        document = parse_document("fsmp", source)
        field = find(document, "linearUpperLimit.x")
        self.assertEqual(source[field["start"]:field["end"]], "2")
        owner = PhysicsWorkspace(document)
        result = owner.envelopes({"Anchor": FRAME})
        self.assertEqual(result["records"][0]["linear"][0]["upper"], 2)
        self.assertEqual(owner.export_text(), source)
        owner.set(field["id"], 2.5)
        self.assertEqual(owner.export_text(), source.replace('x="  \t2\r\n  "', 'x="  \t2.5\r\n  "'))

    def test_unsupported_constraint_is_visible_and_preserved(self):
        source = '<system><cone-twist-constraint bodyA="A" bodyB="B"><limit x="1"/></cone-twist-constraint></system>'
        owner = PhysicsWorkspace(parse_document("fsmp", source))
        result = owner.envelopes({"B": FRAME})
        self.assertEqual(owner.export_text(), source)
        self.assertFalse(result["lines"])
        self.assertEqual(result["records"][0]["type"], "raw")
        self.assertEqual(result["warnings"][0]["code"], "unsupported_constraint")


class TestBrowserMirror(unittest.TestCase):
    def test_float32_overflow_source_withholds_fsmp_geometry_until_repaired(self):
        source = XML.replace('linearUpperLimit x="2"', 'linearUpperLimit x="1e40"')
        source = source.replace('origin x="1"', 'origin x="-1e40"')
        document = parse_document("fsmp", source)
        fields = [find(document, label)["id"] for label in ("origin.x", "linearUpperLimit.x")]
        frames = {"Anchor": FRAME}
        owner = PhysicsWorkspace(document)

        def snapshot():
            result = owner.envelopes(frames)
            row = result["records"][0]
            return [row.get("world_origin"), row["linear"], sorted({line["kind"] for line in result["lines"]})]

        self.assertEqual(owner.export_text(), source)
        initial = snapshot()
        self.assertEqual(initial, [None, None, []])
        owner.set(fields[0], 1)
        origin_repaired = snapshot()
        self.assertEqual(origin_repaired, [[6, 22, 36], None, ["angular_glyph"]])
        owner.set(fields[1], 2)
        all_repaired = snapshot()
        self.assertEqual(all_repaired[1][0]["upper"], 2)
        self.assertEqual(all_repaired[2], ["angular_glyph", "linear_axis"])
        self.assertEqual(owner.export_text(), XML)

        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable for browser parity")
        script = common.script("physics_workspace.js").read_text(encoding="utf-8")
        code = script + """
const {document,frames,fields}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const owner=new PhysicsWorkspaceMirror(document);
const snap=()=>{
  const {records:[row],lines}=owner.envelopes(frames);
  return [row.world_origin??null,row.linear,[...new Set(lines.map(line=>line.kind))].sort()];
};
const initial=snap();
owner.set(fields[0],1);const originRepaired=snap();
owner.set(fields[1],2);
process.stdout.write(JSON.stringify([initial,originRepaired,snap(),owner.export_text()]));
"""
        completed = subprocess.run([node, "-e", code], input=json.dumps({"document": document, "frames": frames, "fields": fields}),
                                   text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), [initial, origin_repaired, all_repaired, XML])

    def test_provider_float_edits_and_legacy_source_restoration_match_python(self):
        limit = float.fromhex("0x1.fffffep+127")
        overflow = math.nextafter(limit, math.inf)
        documents = [parse_document("fsmp", '<system><bone name="Tail"><mass>1e100</mass></bone></system>'),
                     parse_document("cbpc", "Tail.maxoffset 1e100\r\n")]
        edits = [(limit, True), (overflow, False), (-overflow, False),
                 (-limit, True), (1e200, False), (1e100, True)]
        expected = []
        for document in documents:
            owner = PhysicsWorkspace(document)
            self.assertEqual(owner.export_text(), document["text"])
            snapshots = []
            for value, accepted in edits:
                if accepted:
                    owner.set("f0", value)
                else:
                    before = owner.state()
                    with self.assertRaisesRegex(ValueError, "Float32"):
                        owner.set("f0", value)
                    self.assertEqual(owner.state(), before)
                snapshots.append(owner.export_text())
            self.assertFalse(owner.state()["dirty"])
            self.assertEqual(owner.export_text(), document["text"])
            expected.append(snapshots)

        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable for browser parity")
        script = common.script("physics_workspace.js").read_text(encoding="utf-8")
        code = script + """
const data=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(data.documents.map(document=>{
  const owner=new PhysicsWorkspaceMirror(document);
  if(owner.export_text()!==document.text)throw new Error('source changed on import');
  return data.edits.map(([value,accepted])=>{
    const before=JSON.stringify(owner.state());
    let error=null;
    try {owner.set('f0',value);} catch(failure) {error=failure;}
    if(accepted ? error!==null : error?.message!=="physicsw.providerFloat" || JSON.stringify(owner.state())!==before)
      throw new Error('invalid edit handling');
    return owner.export_text();
  });
})));
"""
        completed = subprocess.run([node, "-e", code], input=json.dumps({"documents": documents, "edits": edits}),
                                   text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), expected)

    def test_invalid_node_identities_reject_replace_atomically_like_python(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable for browser parity")
        script = common.script("physics_workspace.js").read_text(encoding="utf-8")
        code = script + """
const source=JSON.parse(process.argv[1]),owner=new PhysicsWorkspaceMirror(source);
owner.set('f0',2);const before=JSON.stringify(owner.state());let rejected=0;
for(const key of ['frame','body_a','body_b'])for(const value of [[],{},null,true,123]) {
  const broken=JSON.parse(JSON.stringify(source));
  if(key==='frame')broken.records[0].frame.body=value;else broken.records[0][key]=value;
  let failed=false;try{owner.replace(broken);}catch(error){failed=true;rejected++;}
  if(!failed||JSON.stringify(owner.state())!==before)throw Error('non-atomic identity validation');
}
process.stdout.write(JSON.stringify({rejected}));
"""
        completed = subprocess.run([node, "-e", code, json.dumps(parse_document("fsmp", XML))],
                                   text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), {"rejected": 15})

    def test_legacy_reference_and_derived_p1_rest_pivots_match_python(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable for browser parity")
        source = XML.replace('bodyA="Tip"', 'bodyA="Anchor"').replace('bodyB="Anchor"', 'bodyB="Tip"')
        source = source.replace("frameInB", "frameInA")
        source = source.replace('<origin x="1" y="2" z="3"/>', '<origin x="0" y="0" z="0"/>')
        source = source.replace('</generic-constraint>',
                                '<linearEquilibrium x="0.1" y="0" z="0"/>'
                                '<linearDamping x="0.4" y="0.4" z="0.4"/>'
                                '<angularDamping x="0.4" y="0.4" z="0.4"/>'
                                '<linearStiffness x="1" y="1" z="1"/>'
                                '<angularStiffness x="0.5" y="0.5" z="0.5"/>'
                                '<angularEquilibrium x="0" y="0" z="-0.01"/></generic-constraint>')
        document = parse_document("fsmp", source)
        record = document["records"][0]
        record.pop("requested_linear_reference")
        record.pop("linear_reference_scope")
        record["effective_linear_reference"] = "B"
        b = copy.deepcopy(FRAME)
        for axis in range(3):
            b[axis][3] += FRAME[axis][1]
        frames = {"Anchor": FRAME, "Tip": b}
        owner = PhysicsWorkspace(document)
        before = owner.envelopes(frames)
        row = before["records"][0]
        self.assertEqual([row["rest_node_joint_frames"]["b"]["matrix"][axis][3] for axis in range(3)], [0, -1, 0])
        self.assertEqual(row["declared_linear_equilibrium"], [0.1, 0.0, 0.0])
        self.assertEqual(row["declared_angular_equilibrium"], [0.0, 0.0, -0.01])
        self.assertEqual(row["declared_linear_stiffness"] + row["declared_angular_stiffness"], [1.0] * 3 + [0.5] * 3)
        edits = [(record["linear_equilibrium_fields"][0], 1.0), (record["linear_damping_fields"][0], 0.0)]
        for field, value in edits:
            owner.set(field, value)
        changed = owner.envelopes(frames)["records"][0]
        self.assertEqual(changed["declared_linear_equilibrium"], [1.0, 0.0, 0.0])
        self.assertEqual(changed["declared_linear_damping"] + changed["declared_angular_damping"], [0.0] + [0.4] * 5)
        self.assertEqual(owner.envelopes(frames)["lines"], before["lines"])
        invalid = copy.deepcopy(document)
        invalid["records"][0]["linear_damping_fields"][0] = record["angular_damping_fields"][0]
        with self.assertRaises(ValueError):
            owner.replace(invalid)
        texts = json.loads((common.ROOT / "locale/en/physics_workspace.json").read_text(encoding="utf-8"))
        script = common.script("physics_workspace.js").read_text(encoding="utf-8")
        code = script + "\nconst data=JSON.parse(require('node:fs').readFileSync(0,'utf8'))," \
               "owner=new PhysicsWorkspaceMirror(data.document,data.texts);" \
               "for(const [id,value] of data.edits)owner.set(id,value);let refused=false;" \
               "try{owner.replace(data.invalid);}catch(error){refused=true;}" \
               "process.stdout.write(JSON.stringify({state:owner.state(),envelopes:owner.envelopes(data.frames),refused}));"
        payload = {"document": document, "frames": frames, "texts": texts, "edits": edits, "invalid": invalid}
        completed = subprocess.run([node, "-e", code], input=json.dumps(payload),
                                   text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), {"state": owner.state(), "envelopes": owner.envelopes(frames),
                                                      "refused": True})

    def test_reordered_spans_keep_unicode_source_and_match_python(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable for the optional browser parity check")
        source = "\ufeff# \U0001f600\r\n12|003.00|-4e+1\r\nunknown=5.00\r\n"
        start = source.index("12|")
        fields = [{"id": "a", "start": start, "end": start + 1, "value": 1},
                  {"id": "b", "start": start + 1, "end": start + 2, "value": 2},
                  {"id": "c", "start": start + 3, "end": start + 9, "value": 3}]
        cases, expected = [], []
        for ordered in (fields, fields[::-1], fields[1:] + fields[:1]):
            document = {"kind": "cbpc", "text": source, "fields": ordered}
            owner = PhysicsWorkspace(document)
            snapshots = [owner.export_text()]
            edits = [("c", 1e-7), ("a", -20.125), ("b", 3000), ("b", 2), ("c", 3), ("a", 1)]
            for ident, value in edits:
                owner.set(ident, value)
                snapshots.append(owner.export_text())
            cases.append({"document": document, "edits": edits})
            expected.append(snapshots)
        script = common.script("physics_workspace.js").read_text(encoding="utf-8")
        code = script + "\nprocess.stdout.write(JSON.stringify(JSON.parse(process.argv[1]).map(item=>{" \
               "const owner=new PhysicsWorkspaceMirror(item.document),out=[owner.export_text()];" \
               "for(const [id,value] of item.edits){owner.set(id,value);out.push(owner.export_text());}return out;})));"
        completed = subprocess.run([node, "-e", code, json.dumps(cases)], text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout), expected)

    def test_owner_export_and_geometry_match_python(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable for the optional browser parity check")
        root = common.ROOT
        script = common.script("physics_workspace.js").read_text(encoding="utf-8")
        texts = json.loads((root / "locale/en/physics_workspace.json").read_text(encoding="utf-8"))
        document = parse_document("fsmp", XML)
        owner = PhysicsWorkspace(document)
        edits = [(document["fields"][index]["id"], value) for index, value in enumerate((1e-7, 1e20, 1e-6, 1e21, -0.0))]
        for ident, value in edits:
            owner.set(ident, value)
        payload = json.dumps({"document": document, "edits": edits, "frames": {"Anchor": FRAME}, "texts": texts})
        code = script + "\nconst data=JSON.parse(require('node:fs').readFileSync(0,'utf8'));const owner=new PhysicsWorkspaceMirror(data.document,data.texts);" \
               "for(const [id,value] of data.edits)owner.set(id,value);" \
               "const before=JSON.stringify(owner.state());let rejected=0;" \
               "for(const value of [NaN,Infinity,'2',true,null]){try{owner.set('f0',value);}catch(error){rejected++;}}" \
               "if(rejected!==5||JSON.stringify(owner.state())!==before)throw new Error('atomicity');" \
               "process.stdout.write(JSON.stringify({state:owner.state(),text:owner.export_text(),envelopes:owner.envelopes(data.frames,{angular_segments:4})}));"
        completed = subprocess.run([node, "-e", code], input=payload, text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["state"], owner.state())
        self.assertEqual(result["text"], owner.export_text())
        expected = owner.envelopes({"Anchor": FRAME}, angular_segments=4)
        self.assertEqual(result["envelopes"]["records"], expected["records"])
        self.assertEqual(result["envelopes"]["warnings"], expected["warnings"])
        for browser, python in zip(result["envelopes"]["lines"], expected["lines"]):
            self.assertEqual(browser["kind"], python["kind"])
            for key in ("a", "b"):
                for a, b in zip(browser[key], python[key]):
                    self.assertAlmostEqual(a, b, places=10)
        self.assertEqual(len(result["envelopes"]["lines"]), len(expected["lines"]))


if __name__ == "__main__":
    common.main()
