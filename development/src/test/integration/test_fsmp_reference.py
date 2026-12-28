"""FSMP setup is a counterfactual rest pose. The model still uses its authored NIF."""
from hashlib import sha256
import json
import struct
from unittest.mock import patch
from urllib.parse import urlencode

import numpy as np

import common
from morphbench.journal import Journal
from morphbench.model import MeshRestNode
from morphbench.physics.document import parse_document
from morphbench.physics.fsmp import bone_lines, constraint_lines
from presenters.serve import Query, WebServer
from presenters.web import WebPage
from test_colliders import rig, body, cap, shift
from test_ragdoll import HkxCase, Packfile, turn_z, quat_z
from test_workspace_integration import run_browser


def skeleton(ptr=8, *, backward=False, duplicate=False, truncated=False, bad_parent=False,
             rotation=quat_z(30), scale=(.5, .5, .5), ambiguous=False, translation=(2, 1, 3)):
    """Distinct local pose, mapper and NIF. Camera is a second root. Helper is NIF-only."""
    p = Packfile(ptr)
    rag = p.skeleton("Ragdoll", ["A", "B"])
    p.ragdoll(rag)
    anim = p.skeleton("Animation", ["A", "Cam", "a" if duplicate else "B"])
    bones = anim + p.at["sk_bones"]
    parents = p._array(bones - (ptr + 8), 3, 2)
    struct.pack_into("<3h", p.data, parents, -1, -1, 2 if bad_parent else 0)
    poses = p._array(bones + (ptr + 8), 2 if truncated else 3, 48)
    struct.pack_into("<12f", p.data, poses, 41, 23, -17, 0, *quat_z(-90), 1.25, 1.25, 1.25, 0)
    struct.pack_into("<12f", p.data, poses + 48, 0, 0, 0, 0, *quat_z(0), 1, 1, 1, 0)
    if not truncated:
        struct.pack_into("<12f", p.data, poses + 96, *translation, 0, *rotation, *scale, 0)
    pairs = [(0, 0, (100., 200., 300.), quat_z(20), (1., 1., 1.))]
    a, b = (rag, anim) if backward else (anim, rag)
    p.mapper(a, b, pairs)
    if ambiguous:
        p.mapper(p.skeleton("Other", ["A", "B"]), rag, pairs)
    return p.bytes()


def xml(side="B", *, basis="", origin="", flag="false"):
    return ('<system><bone name="A"/><bone name="B"><mass>1</mass></bone>'
            f'<generic-constraint bodyA="A" bodyB="B"><frameIn{side}>{origin}{basis}</frameIn{side}>'
            f'<useLinearReferenceFrameA>{flag}</useLinearReferenceFrameA>'
            '<linearLowerLimit x="-1" y="0" z="-2"/><linearUpperLimit x="2" y="0" z="2"/>'
            '<angularLowerLimit x="0" y="0" z="-0.5"/><angularUpperLimit x="0" y="0" z="0.5"/>'
            '</generic-constraint></system>')


def rigid(m):
    result = m.copy()
    result[:3, :3] /= np.linalg.norm(result[:3, 0])
    return result


class ReferenceTests(HkxCase):
    def setUp(self):
        super().setUp()
        self.a = turn_z(90, 10, -5, 7) @ shift(scale=1.5)
        self.helper = turn_z(90, 4, 0, 0) @ shift(scale=2)
        self.authored = self.helper @ shift(dx=3)
        self.expected = self.helper @ turn_z(30, 2, 1, 3) @ shift(scale=.5)
        self.rig = rig(body("A", cap("A")), matrices={
            "A": self.a, "CME": self.a @ self.helper, "B": self.a @ self.authored})
        self.rig.parents = {"CME": "A", "B": "CME"}
        self.bench = common.MorphBench(self.cfg)
        self.bench.attach(common.model(common.grid("mesh", 2, 2)), rig=self.rig)

    def preview(self, text):
        self.bench.physics_replace(parse_document("fsmp", text, source_name="Test.xml"))
        preview = self.bench.physics_envelopes("fsmp")
        self.assertEqual(self.bench.physics_export("fsmp"), text)
        return preview

    def test_setup_uses_animation_side_and_keeps_all_display_frames(self):
        before = self.preview(xml())
        anchors = self.bench.slots_anchors()
        for ptr in (4, 8):
            for backward in (True, False):
                with self.subTest(ptr=ptr, backward=backward):
                    raw = skeleton(ptr, backward=backward, scale=(.5, 1, 1))
                    self.bench.open_ragdoll(self.write(raw))
                    havok = self.rig.body_matrices["A"].copy()
                    result = self.preview(xml())
                    row, = result["records"]
                    self.assertEqual(result["fsmp_reference"]["matched"], 2)
                    self.assertEqual(result["fsmp_reference"]["bones"], 3)
                    self.assertEqual(result["lines"], before["lines"])
                    for key in ("rest_node_joint_frames", "world_origin", "world_axes"):
                        self.assertEqual(row[key], before["records"][0][key])
                    joint = row["setup_node_joint_frames"]
                    np.testing.assert_allclose(joint["a"]["matrix"], rigid(self.expected), atol=1e-6)
                    np.testing.assert_allclose(joint["b"]["matrix"], np.eye(4), atol=1e-6)
                    marker = row["setup_on_nif"]
                    self.assertEqual(marker["side"], "a")
                    self.assertAlmostEqual(marker["turn_deg"], 30, places=5)
                    self.assertAlmostEqual(marker["shift_gu"], np.linalg.norm((self.expected-self.authored)[:3, 3]))
                    np.testing.assert_allclose(marker["origin"], (self.a @ self.expected)[:3, 3], atol=1e-6)
                    self.assertEqual(self.bench.slots_anchors(), anchors)
                    np.testing.assert_array_equal(self.rig.body_matrices["A"], havok)
                    report = self.bench.physics_evidence()
                    self.assertEqual(report["inputs"]["hkx"]["sha256"], sha256(raw).hexdigest())
                    self.assertEqual(report["offlineChecks"]["fsmpReference"], result["fsmp_reference"])
                    self.assertEqual(report["runtimeChecks"]["fsmpFrameOffsets"], "unverified")
                    self.assertIsNone(row["effective_linear_reference"])

    def test_frame_in_either_body_with_nontrivial_xml_and_distinct_scale(self):
        self.bench.open_ragdoll(self.write(skeleton(scale=(.75, .75, .75))))
        b = self.expected @ shift(scale=1.5)
        for side in ("A", "B"):
            with self.subTest(side=side):
                text = xml(side, origin='<origin x="1" y="2" z="3"/>',
                           basis='<basis x="0" y="0" z="1" w="1"/>', flag="true")
                row, = self.preview(text)["records"]
                expected = turn_z(90, 1, 2, 3)
                a_frame = b @ expected if side == "B" else expected
                b_frame = np.linalg.inv(b) @ expected if side == "A" else expected
                for key, local in (("a", a_frame), ("b", b_frame)):
                    np.testing.assert_allclose(row["setup_node_joint_frames"][key]["matrix"], rigid(local), atol=1e-6)
                self.assertEqual(row["requested_linear_reference"], "A")
                self.assertEqual(row["setup_on_nif"]["side"], "b" if side == "A" else "a")
                self.assert_mirror()

    def assert_mirror(self):
        js = run_browser(self, self.dir, WebPage(self.bench).payload(),
                         "console.log(JSON.stringify(new BenchMirror(DATA).physics_envelopes('fsmp')));")
        py = self.bench.physics_envelopes("fsmp")
        self.assertEqual(js["fsmp_reference"], py["fsmp_reference"])
        browser, = js["records"]
        row, = py["records"]
        for key in ("rest_node_joint_frames", "setup_node_joint_frames"):
            self.assertEqual(key in browser, key in row)
            if key in row:
                for side in ("a", "b"):
                    np.testing.assert_allclose(browser[key][side]["matrix"], row[key][side]["matrix"], atol=1e-9)
        self.assertEqual("setup_on_nif" in row, "setup_on_nif" in browser)
        if "setup_on_nif" in row:
            self.assertEqual(row["setup_on_nif"]["side"], browser["setup_on_nif"]["side"])
            for key in ("origin", "shift_gu", "turn_deg"):
                np.testing.assert_allclose(row["setup_on_nif"][key], browser["setup_on_nif"][key], atol=1e-9)

    def test_missing_or_invalid_pose_keeps_nif_and_valid_ragdoll(self):
        baseline = self.preview(xml())
        self.assertEqual(baseline["fsmp_reference"]["state"], "absent")
        for options in [dict(duplicate=True), dict(truncated=True), dict(bad_parent=True),
                        dict(rotation=(0, 0, 0, 0)), dict(translation=(float("nan"), 1, 3)),
                        dict(scale=(0, 1, 1)), dict(ambiguous=True)]:
            with self.subTest(options=options):
                self.bench.open_ragdoll(self.write(skeleton(**options)))
                self.assertEqual(self.bench.ragdoll()["state"], "read")
                self.assertIn("A", self.rig.body_matrices)
                preview = self.preview(xml())
                self.assertEqual(preview["fsmp_reference"]["state"], "invalid_pose")
                self.assertEqual(preview["records"], baseline["records"])
        self.assert_mirror()

    def test_se_and_vr_measured_poststep_offsets(self):
        """Replay local controls from real hands, without distributing any game files."""
        fixture = common.HERE / "game/fixtures/hand-physics/fsmp-poststep.json"
        observations = json.loads(fixture.read_bytes())
        cases = set()
        for sample in observations["series"]:
            edition, pose, side = (sample[k] for k in ("edition", "pose", "frame"))
            cases.add((edition, pose, side))
            with self.subTest(edition=edition, pose=pose, frame=side):
                info = observations["skeletons"][edition]
                local = np.eye(4)
                local[:3] = info["local"]
                self.rig.matrices.update(A=np.eye(4), CME=np.eye(4), B=local)
                q = observations["poses"][pose]
                raw = skeleton(translation=q[:3], rotation=q[3:], scale=(1, 1, 1))
                self.bench.open_ragdoll(self.write(raw))
                text = xml() if side == "B" else xml(
                    "A", origin='<origin x="0.05" y="0.08" z="1.6"/>',
                    basis='<basis x="0" y="0.087155743" z="0" w="0.9961947"/>')
                row, = self.preview(text)["records"]
                self.assertEqual(sample["observations"], 16)
                for key, scale, measured in zip("ab", sample["scales"], sample["offsets"], strict=True):
                    predicted = np.array(row["setup_node_joint_frames"][key]["matrix"])
                    predicted[:3, 3] *= scale
                    delta = predicted[:3, 3] - np.array(measured)[:, 3]
                    self.assertLess(np.linalg.norm(delta), info["maxGU"])
                    rot = predicted[:3, :3].T @ np.array(measured)[:, :3]
                    sine = np.linalg.norm(rot - rot.T) / np.sqrt(8)
                    angle = np.degrees(np.arctan2(sine, (np.trace(rot) - 1) / 2))
                    self.assertLess(angle, info["maxDeg"])
                if edition == "vr" or pose == "middle":
                    opposite = row["setup_on_nif"]["side"]
                    baseline = np.array(row["rest_node_joint_frames"][opposite]["matrix"])
                    i = "ab".index(opposite)
                    error = baseline[:3, 3] * sample["scales"][i] - np.array(sample["offsets"][i])[:, 3]
                    self.assertGreater(np.linalg.norm(error), .24)
        self.assertEqual(cases, {(ed, pose, frame) for ed in ("se", "vr")
                                 for pose, frame in ((ed, "A"), (ed, "B"), ("middle", "B"))})

    def test_invalid_or_disconnected_nif_hierarchy_and_stale_recipe(self):
        self.bench.open_ragdoll(self.write(skeleton()))
        doc = parse_document("fsmp", xml())
        doc["records"][0].update(setup_node_joint_frames={}, setup_on_nif={"origin": [66, 77, 88]})
        for parents in ({"A": "B", "B": "A"}, {"B": "Missing"}, {}):
            self.rig.parents = parents
            self.bench.physics_replace(doc)
            row, = self.bench.physics_envelopes()["records"]
            self.assertNotIn("setup_on_nif", row)
            self.assertNotIn("setup_node_joint_frames", row)
            self.assertIn("world_origin", row)
        self.rig.parents = {"B": "A"}
        self.rig.matrices["a"] = np.eye(4)
        self.assertNotIn("setup_on_nif", self.preview(xml())["records"][0])
        self.assert_mirror()

    def test_conditional_attachment_keeps_the_mesh_guide_and_uses_the_rig_parent(self):
        self.bench.open_ragdoll(self.write(skeleton()))
        model = self.bench.model
        model.source_sha256 = "1" * 64
        model.fsmp_bindings = ("SKSE/Plugins/Test.xml",)
        model.scene_root = 0
        file_root, file_parent = shift(dx=150), shift(dy=47)
        child = turn_z(10, 1, 2, 3)
        model.rest_nodes = {
            0: MeshRestNode("Root", (), file_root, file_root),
            1: MeshRestNode("B", (0,), file_parent, file_root @ file_parent),
            2: MeshRestNode("Extra", (1,), child, file_root @ file_parent @ child)}
        for side in ("A", "B"):
            text = xml(side).replace('name="B"', 'name="Extra"').replace('bodyB="B"', 'bodyB="Extra"')
            row, = self.preview(text)["records"]
            self.assertNotIn("setup_on_nif", row)
            mount = row["attachment_setup"]
            self.assertEqual(mount["parents"], {"Extra": {"parent": "B", "block": 2}})
            self.assertEqual(mount["setup_node_joint_frames"]["b"]["local_source"], "mesh")
            if side == "B":
                self.assertNotIn("world_origin", row)
                np.testing.assert_allclose(row["mesh_guide"]["origin"], (file_root @ file_parent @ child)[:3, 3])
                np.testing.assert_allclose(mount["nif_origin"], (self.a @ self.authored @ child)[:3, 3])
                expected = rigid(self.expected @ child)
            else:
                self.assertIsNone(row["rest_node_joint_frames"]["b"]["matrix"])
                expected = rigid(np.linalg.inv(self.expected @ child))
            key = mount["setup_on_nif"]["side"]
            np.testing.assert_allclose(mount["setup_node_joint_frames"][key]["matrix"], expected, atol=1e-6)
            js = run_browser(self, self.dir, WebPage(self.bench).payload(),
                             "console.log(JSON.stringify(new BenchMirror(DATA).physics_envelopes('fsmp')));")
            mirror = js["records"][0]["attachment_setup"]
            self.assertEqual(mirror["parents"], mount["parents"])
            np.testing.assert_allclose(mirror["setup_on_nif"]["origin"], mount["setup_on_nif"]["origin"])
            np.testing.assert_allclose(mirror["setup_node_joint_frames"][key]["matrix"], expected, atol=1e-6)
        model.source_sha256 = "2" * 64
        self.assertNotIn("attachment_setup", self.bench.physics_envelopes()["records"][0])
        model.rest_nodes[3] = model.rest_nodes[1]
        self.assertNotIn("attachment_setup", self.preview(text)["records"][0])
        del model.rest_nodes[3]
        model.rest_nodes[1] = model.rest_nodes[1]._replace(parents=(0, 3))
        self.assertNotIn("attachment_setup", self.preview(text)["records"][0])

    def test_unmapped_parent_keeps_its_nif_local_without_claiming_unrelated_pairs(self):
        self.rig.matrices["Support"] = shift(dx=2)
        self.rig.matrices["Brace"] = shift(dy=3)
        self.rig.parents.update({"A": "Support", "Brace": "Support"})
        self.bench.open_ragdoll(self.write(skeleton()))
        text = xml().replace('bodyA="A" bodyB="B"', 'bodyA="Support" bodyB="A"')
        row, = self.preview(text)["records"]
        setup = row["setup_node_joint_frames"]
        self.assertEqual((setup["a"]["local_source"], setup["b"]["local_source"]), ("nif", "hkx"))
        np.testing.assert_allclose(setup["a"]["matrix"], turn_z(-90, 41, 23, -17), atol=1e-6)
        self.assert_mirror()
        row, = self.preview(text.replace('bodyB="A"', 'bodyB="Brace"'))["records"]
        self.assertNotIn("setup_node_joint_frames", row)
        self.assert_mirror()

    def test_translated_centre_keeps_node_frames_until_the_basis_rotates(self):
        self.bench.open_ragdoll(self.write(skeleton()))
        text = "\n".join(["<system>", *bone_lines("A", 1, self.cfg), *bone_lines("B", 1, self.cfg),
                          *constraint_lines("A", "B", self.cfg), "</system>"])
        initial = self.preview(text)
        row, = initial["records"]
        self.assertIn("setup_on_nif", row)
        fields = row["anchor_com"]
        self.bench.physics_update(dict(zip(fields[:3], (.25, -.125, .375))))
        offset = self.bench.physics_envelopes()
        for key in ("world_origin", "world_axes", "setup_on_nif", "setup_node_joint_frames", "rest_node_joint_frames"):
            self.assertEqual(offset["records"][0][key], row[key])
        self.assertEqual(offset["lines"], initial["lines"])
        self.assertNotIn("body_offset", [warning["code"] for warning in offset["warnings"]])
        self.assert_mirror()
        self.bench.physics_set(fields[3], .5)
        result = self.bench.physics_envelopes()
        self.assertNotIn("setup_on_nif", result["records"][0])
        self.assertIn("body_offset", [warning["code"] for warning in result["warnings"]])
        self.assert_mirror()
        self.bench.physics_update(dict.fromkeys(fields[:4], 0))
        self.assertEqual(self.bench.physics_envelopes(), initial)
        self.assert_mirror()

    def test_changing_or_clearing_hkx_never_reuses_old_setup(self):
        path = self.write(skeleton())
        self.bench.open_ragdoll(path)
        a = self.preview(xml())
        self.bench.open_ragdoll(self.write(skeleton(translation=(7, 1, 3))))
        b = self.bench.physics_envelopes()
        self.assertNotEqual(a["fsmp_reference"]["sha256"], b["fsmp_reference"]["sha256"])
        self.assertNotEqual(a["records"][0]["setup_on_nif"], b["records"][0]["setup_on_nif"])
        self.assertEqual(a["lines"], b["lines"])
        self.assertEqual(self.bench.physics_envelopes("cbpc")["records"], [])
        self.rig.set_ragdoll(None)
        self.assertNotIn("setup_on_nif", self.bench.physics_envelopes()["records"][0])

    def test_web_selection_validates_both_paths_before_committing(self):
        name = common.write_skeleton(common.load_pynifly(self.cfg), self.dir / "custom.nif", {
            "A": (0.0, ((0, 0, 0), (0, 0, 0.1), 0.03))})
        hkx = self.write(skeleton())
        server = WebServer(self.bench, port=0, journal=Journal())
        self.addCleanup(server.stop)

        def load(**values):
            return server.page(Query(urlencode(values)))

        html, status = load(skeleton=name, hkx=hkx)
        self.assertEqual(status, 200)
        self.assertIn('"hkxOverride":' + json.dumps(str(hkx)), html)
        chosen = self.bench.rig
        self.assertEqual(chosen.hkx_override, str(hkx))
        with patch.object(self.bench.env, "allows", side_effect=lambda p: str(p) == str(name)):
            self.assertEqual(load(skeleton=name, hkx=hkx)[1], 403)
        self.assertEqual(load(hkx=hkx)[1], 403)
        self.assertEqual(load(skeleton=name, hkx=name)[1], 403)
        self.assertEqual(load(skeleton=name, hkx=self.dir / "missing.hkx")[1], 404)
        self.assertIs(self.bench.rig, chosen)
        self.assertEqual(load(skeleton=name)[1], 200)
        self.assertIsNone(self.bench.rig.hkx_override)
        self.assertEqual(self.bench.ragdoll()["state"], "absent")
