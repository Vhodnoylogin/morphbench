"""Independent model/driver/capsule frames, through the real Python and browser facades."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

import common
from morphbench.colliders import ColliderSet
from morphbench.model import MeshRestNode
from presenters.physics_document import parse_document
from presenters.web import WebPage
from test_colliders import body, cap, rig, shift
from test_workspace_integration import run_browser
from test_physics_workspace import XML


class AuthoredFrameTests(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.bench = common.bench(self.folder, common.model(common.grid("body", 2, 2)))
        model = self.bench.model
        model.source_sha256 = "e" * 64
        model.fsmp_bindings = ("SKSE/Plugins/Physics.xml",)
        model.scene_root = 0
        model.shape("body").block = 3
        self.root = shift(dx=40)
        self.turn = np.array([[0, -2, 0, 10], [2, 0, 0, 20], [0, 0, 2, 30], [0, 0, 0, 1]])
        child = shift(dy=2)
        self.frame = self.root @ self.turn @ child
        model.rest_nodes = {
            0: MeshRestNode("Root", (), self.root, self.root),
            1: MeshRestNode("Mount", (0,), self.turn, self.root @ self.turn),
            2: MeshRestNode("Anchor", (1,), child, self.frame),
            3: MeshRestNode("body", (2,), shift(), self.frame),
        }
        self.bench.rig = rig(matrices={"Tip": shift(dz=5)})

    def browser(self, code):
        addon = (common.ROOT / "web/js/addon_session.js").read_text(encoding="utf8")
        return run_browser(self, self.folder, WebPage(self.bench).payload(), addon +
                           "\nconst bench=new BenchMirror(DATA);\n" + code)

    def test_mesh_only_driver_is_static_and_does_not_become_a_cbpc_node(self):
        self.bench.physics_replace(parse_document("fsmp", XML, source_name="Physics.xml"))
        envelopes = self.bench.physics_envelopes()
        row = envelopes["records"][0]
        self.assertNotIn("world_origin", row)
        self.assertNotIn("rest_node_joint_frames", row)
        self.assertEqual(envelopes["lines"], [])
        self.assertTrue(envelopes["mesh_lines"])
        self.assertEqual(row["mesh_guide"]["origin"], [42, 22, 36])
        self.assertEqual(row["mesh_guide"]["block"], 2)
        self.assertEqual(row["mesh_guide"]["binding"], "SKSE/Plugins/Physics.xml")
        self.assertEqual(row["mesh_guide"]["nifSha256"], "e" * 64)
        self.assertNotIn("Anchor", self.bench.slots_anchors())
        self.assertEqual(self.bench.physics_export(), XML)
        mirror = self.browser("console.log(JSON.stringify(bench.physics_envelopes()));")
        self.assertEqual(mirror["records"][0]["mesh_guide"], row["mesh_guide"])
        self.assertNotIn("world_origin", mirror["records"][0])
        self.assertEqual(mirror["lines"], [])
        self.assertEqual(len(mirror["mesh_lines"]), len(envelopes["mesh_lines"]))
        self.bench.physics_replace(parse_document("cbpc", "[Anchor]\n0,0,0,1\n"))
        self.assertEqual(self.bench.physics_envelopes()["records"][0]["status"], "unresolved_node")
        self.assertEqual(self.browser("console.log(JSON.stringify(bench.physics_envelopes().records[0].status));"),
                         "unresolved_node")

    def test_skeleton_precedence_duplicate_name_and_bad_frame(self):
        self.bench.physics_replace(parse_document("fsmp", XML, source_name="Physics.xml"))
        nodes = self.bench.model.rest_nodes
        nodes[99] = nodes[2]._replace(name="anchor")
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        del nodes[99]
        for bad in (None, shift(scale=0), np.full((4, 4), np.nan)):
            nodes[2] = nodes[2]._replace(world=bad)
            self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        nodes[2] = nodes[2]._replace(world=self.frame)
        self.bench.rig.matrices["Anchor"] = shift(dx=100)
        row = self.bench.physics_envelopes()["records"][0]
        self.assertEqual(row["world_origin"], [101, 2, 3])
        self.assertNotIn("mesh_guide", row)

    def test_wrong_mesh_and_shape_named_like_driver_cannot_supply_a_frame(self):
        other = {"id": "a" * 64, "name": "other.nif"}
        document = parse_document("fsmp", XML, source_name="Physics.xml")
        self.bench.physics_replace(dict(document, sourceMesh=other, sourceMeshSha256="e"*64))
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        self.assertNotIn("mesh_guide", self.browser("console.log(JSON.stringify(bench.physics_envelopes().records[0]));"))
        self.bench.physics_replace(parse_document("fsmp", XML.replace("Anchor", "body"), source_name="Physics.xml"))
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        self.bench.physics_replace(document)
        self.bench.model.scene_graph_issues = ("ambiguous-parent",)
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])

    def test_mesh_only_requires_one_matching_declaration_and_unchanged_bytes(self):
        model = self.bench.model
        self.bench.physics_replace(parse_document("fsmp", XML, source_name="Physics.xml"))
        for links in ((), ("other.xml",), ("a/physics.xml", "b/Physics.xml")):
            model.fsmp_bindings = links
            self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        model.fsmp_bindings = ("other.xml", r"folder\physics.xml")
        self.assertEqual(self.bench.physics_envelopes()["records"][0]["mesh_guide"]["block"], 2)
        model.source_sha256 = "f" * 64
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        self.assertNotIn("mesh_guide", self.browser("console.log(JSON.stringify(bench.physics_envelopes().records[0]));"))
        self.bench.physics_replace(parse_document("fsmp", XML))
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])

    def test_rigid_child_including_root_is_applied_to_both_arrays_once(self):
        self.bench.model.shape("body").verts[0] = [1, 2, 3]
        self.bench.attach(self.bench.model, common.morph_set(common.morph("Move", "body", [0], [(2, 0, 0)])))
        self.bench.set_sliders({"Move": .5})
        geometry = self.bench.addon_geometry("body")
        self.assertEqual(geometry["baseVertices"][:3], [42, 22, 36])
        self.assertEqual(geometry["vertices"][:3], [42, 24, 36])
        self.assertEqual(geometry["nifSha256"], "e" * 64)
        self.assertEqual(geometry["shapeBlock"], 3)
        self.assertEqual(geometry, self.browser("console.log(JSON.stringify(bench.addon_geometry('body')));"))
        np.testing.assert_array_equal(self.bench.model.shape("body").verts[0], [1, 2, 3])

    def test_skinned_shape_avoids_double_transform(self):
        shape = self.bench.model.shape("body")
        shape.has_skin = True
        geometry = self.bench.addon_geometry("body")
        self.assertNotIn("shapeToModel", geometry)
        self.assertEqual(geometry["vertices"], shape.verts.reshape(-1).tolist())
        self.assertEqual(geometry, self.browser("console.log(JSON.stringify(bench.addon_geometry('body')));"))

    def test_ambiguous_or_unresolved_rigid_child_does_not_publish_model_space(self):
        self.bench.model.duplicate_shape_names.add("body")
        with self.assertRaises(ValueError):
            self.bench.addon_geometry("body")
        self.bench.model.duplicate_shape_names.clear()
        nodes = self.bench.model.rest_nodes
        nodes[3] = nodes[3]._replace(world=None)
        with self.assertRaises(ValueError):
            self.bench.addon_geometry("body")
        self.assertEqual(self.browser("""
try {bench.addon_geometry("body");} catch(error) {console.log(JSON.stringify(error.code));}
"""), "unavailableFrame")

    def test_missing_and_degenerate_frames_leave_only_local_edits(self):
        for matrices in ({}, {"B": shift(scale=0)}, {"B": np.diag([1., 2., 1., 1.])},
                         {"B": np.full((4, 4), np.nan)}):
            with self.subTest(matrices=matrices):
                self.bench.rig = ColliderSet(Path("memory.nif"), {"B": body("B", cap())}, matrices)
                self.bench.collider_set("B", radius=3)
                self.assertEqual(self.bench.rig.world_capsules(), [])
                self.assertNotIn("B", self.bench.collider_editor_payload()["bodyMatrices"])
                self.assertEqual(self.bench.collider_local()[0]["capsules"][0]["radius"], 3)
                with self.assertRaises(ValueError):
                    self.bench.rig.clearance("B", [(1, 0, 1)])
                with self.assertRaises(ValueError):
                    self.bench.rig.fit("B", np.eye(4, 3))
                self.assertEqual(self.browser("""
bench.collider_set('B',0,{radius:4});
console.log(JSON.stringify(bench._colliderMeshes.length));
"""), 0)
        with self.assertRaises(ValueError):
            cap().transformed(shift(scale=0))
