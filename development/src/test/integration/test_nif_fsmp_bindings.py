"""FSMP declaration readback through the native API, using synthetic NIF files."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import common
from morphbench.file_visibility import read_nif_scene_graph
from morphbench.model import BodyModel, _read_fsmp_bindings
from test_file_visibility import NativeGraph, node


HOOK = "HDT Skinned Mesh Physics Object"


class TestNativeFsmpBindings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sample.nif"
        self.cfg = common.config(self.tmp.name)
        self.pynifly = common.load_pynifly(self.cfg)

    def write_model(self, declarations):
        from pyn.nifdefs import TransformBuf

        nif = self.pynifly.NifFile()
        nif.initialize("SKYRIMSE", str(self.path))
        transform = TransformBuf()
        transform.set_identity()
        branch = nif.add_node("Branch", transform, parent=nif.rootNode)
        shape = nif.createShapeFromData("Triangle", [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)],
                                        [(0, 1, 2)], [(0., 0.), (1., 0.), (0., 1.)],
                                        [(0., 0., 1.)] * 3, parent=branch)
        carriers = {"root": nif.rootNode, "branch": branch, "shape": shape}
        for carrier, name, value in declarations:
            self.pynifly.NiStringExtraData.New(nif, name, value, parent=carriers[carrier])
        nif.save()

    def test_exact_declarations_on_root_nested_node_and_shape(self):
        self.write_model([
            ("root", "other", HOOK),
            ("root", HOOK, r"SKSE\Plugins\motion.xml"),
            ("root", HOOK, ""),
            ("branch", HOOK, "  SKSE/Plugins/Другой.xml  "),
            ("shape", HOOK, r"SKSE\Plugins\motion.xml"),
        ])
        original = self.path.read_bytes()
        body = BodyModel.from_nif(self.path, self.cfg)
        self.assertEqual(body.fsmp_bindings, (r"SKSE\Plugins\motion.xml", "",
                                             "  SKSE/Plugins/Другой.xml  ",
                                             r"SKSE\Plugins\motion.xml"))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(body.shape("Triangle").vertex_count, 3)
        self.assertTrue(body.shape("Triangle").file_visibility["complete"])

    def test_no_exact_declaration_differs_from_unknown(self):
        self.write_model([("root", HOOK + " copy", "example.xml"),
                          ("shape", HOOK.lower(), "example.xml")])
        self.assertEqual(BodyModel.from_nif(self.path, self.cfg).fsmp_bindings, ())
        self.assertIsNone(BodyModel(self.path, {}).fsmp_bindings)
        bounded = common.config(self.tmp.name, visibilityGraphLimit=1)
        self.assertIsNone(BodyModel.from_nif(self.path, bounded).fsmp_bindings)

    def test_optional_native_failure_leaves_model_usable(self):
        self.write_model([("root", HOOK, "motion.xml")])
        with patch.object(self.pynifly.nifly, "getExtraData", side_effect=Exception("unreadable")):
            body = BodyModel.from_nif(self.path, self.cfg)
        self.assertIsNone(body.fsmp_bindings)
        self.assertEqual(body.shape_names(), ["Triangle"])
        self.assertTrue(body.shape("Triangle").file_visibility["complete"])


class StringRecord:
    def __init__(self, block, value):
        self.id = block
        self.string_data = value


class TestFsmpBindingGraph(unittest.TestCase):
    def test_only_complete_reachable_graph_is_scanned(self):
        native = NativeGraph([node(0), node(1), node(2)], {0: [1]}, [1])
        native.NiStringExtraData = StringRecord
        native.objects[9] = StringRecord(9, "orphan.xml")

        def get_extra(handle, block, kind, name, entry):
            return 9 if block == 2 and entry == 0 else 0xFFFFFFFF

        native.getExtraData = get_extra
        graph = read_nif_scene_graph(native, native, native.shapes, 10)
        self.assertEqual(_read_fsmp_bindings(native, native, graph, 10), ())
        native.children[0] = [1, 2]
        graph = read_nif_scene_graph(native, native, native.shapes, 10)
        self.assertEqual(_read_fsmp_bindings(native, native, graph, 10), ("orphan.xml",))
        del native.objects[9]
        self.assertIsNone(_read_fsmp_bindings(native, native, graph, 10))
        native.children[0] = [1, 3]
        graph = read_nif_scene_graph(native, native, native.shapes, 10)
        self.assertIsNone(_read_fsmp_bindings(native, native, graph, 10))

    def test_no_end_to_extra_data_is_bounded(self):
        native = NativeGraph([node(0)], {}, [])
        native.NiStringExtraData = StringRecord
        native.objects[9] = StringRecord(9, "repeat.xml")
        native.getExtraData = lambda *args: 9
        graph = read_nif_scene_graph(native, native, native.shapes, 5)
        self.assertIsNone(_read_fsmp_bindings(native, native, graph, 5))


if __name__ == "__main__":
    common.main()
