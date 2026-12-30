# -*- coding: utf-8 -*-
"""Reading a mesh: a tiny NIF written by PyNifly itself is read back by BodyModel.from_nif.

What is checked is how the data carries over from the nifly wrapper into the objects of
the core: vertices, triangles, normals, UVs, bone weights and an empty list of textures.
The file is made by PyNifly itself, so no mesh of our own is needed; if the PyNifly API
cannot make one, these tests are skipped with the text of the exception. open() is checked
along the way: the morph file is picked up beside the mesh by name, without the weight
suffix.
"""
import os
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

from morphbench import BodyModel, MorphBench  # noqa: E402

BODY = {
    "verts": [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 1.0, 0.0)],
    "tris": [(0, 1, 2), (1, 3, 2)],
    "uvs": [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)],
    "normals": [(0.0, 0.0, 1.0)] * 4,
    "bones": {"NPC L Hand [LHnd]": [(0, 1.0), (1, 0.5)],
              "NPC R Hand [RHnd]": [(1, 0.5), (2, 1.0), (3, 1.0)]},
}
FUR = {
    "verts": [(0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (0.0, 1.0, 1.0)],
    "tris": [(0, 1, 2)],
    "uvs": [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)],
    "normals": [(0.0, 0.0, 1.0)] * 3,
}


class TestFromNif(unittest.TestCase):

    def setUp(self):
        self.tmp = common.temporary(self)
        self.cfg = common.config(self.tmp.name)
        self.pynifly = common.load_pynifly(self.cfg)
        self.path = common.write_nif(self.pynifly, Path(self.tmp.name) / "tiny_0.nif",
                                     {"body": BODY, "fur": FUR})
        self.model = BodyModel.from_nif(self.path, self.cfg)

    def test_shapes_and_geometry(self):
        self.assertEqual(self.model.shape_names(), ["body", "fur"])
        self.assertEqual(self.model.vertex_count, 7)
        body = self.model.shape("body")
        self.assertTrue(np.allclose(body.verts, BODY["verts"]))
        self.assertEqual(body.tris.tolist(), [list(tri) for tri in BODY["tris"]])
        self.assertTrue(np.allclose(body.normals, BODY["normals"]))
        self.assertTrue(np.allclose(body.uvs, BODY["uvs"]))
        fur = self.model.shape("fur")
        self.assertEqual((fur.vertex_count, fur.triangle_count), (3, 1))
        self.assertTrue(np.allclose(fur.verts, FUR["verts"]))

    def test_bones_and_weights(self):
        """The weights make it as far as Bone: the same vertices, the same shares; a shape
        with no skin comes with no bones."""
        body = self.model.shape("body")
        self.assertEqual(sorted(body.bones), sorted(BODY["bones"]))
        self.assertEqual(self.model.source_sha256, sha256(self.path.read_bytes()).hexdigest())
        for name, pairs in BODY["bones"].items():
            bone = body.bones[name]
            self.assertEqual(bone.name, name)
            self.assertEqual(bone.node_name, name)
            self.assertIs(body.skin_bones[bone.block], bone)
            self.assertEqual({v: round(w, 5) for v, w in bone.weights.items()},
                             {v: w for v, w in pairs})
        self.assertEqual(self.model.bone_names(), sorted(BODY["bones"]))
        self.assertEqual(self.model.shape("fur").bones, {})
        # Vertex 1 is split evenly: the bone that comes first in the shape's own order wins.
        order = body.bone_order()
        left, right = order.index("NPC L Hand [LHnd]"), order.index("NPC R Hand [RHnd]")
        self.assertEqual(body.dominant_bone().tolist(), [left, min(left, right), right, right])

    def test_sse_arrays_match_wrapper_and_survive_file_close(self):
        from morphbench.common.nif_source import NifSource
        from morphbench.common.nif_buffers import mesh_buffers
        path = common.write_nif(self.pynifly, Path(self.tmp.name) / "sse.nif",
                                {"body": BODY, "fur": FUR}, game="SKYRIMSE")
        expected = {}
        with NifSource(path) as src:
            for shape in src.open(self.cfg).shapes:
                arrays = mesh_buffers(shape, src.library)
                self.assertTrue(callable(arrays[4]))
                reference = mesh_buffers(shape, None)
                expected[shape.name] = arrays[:4], reference[:4]
                for index in reversed(range(len(shape.bone_ids))):
                    self.assertEqual(arrays[4](index), shape._bone_weights(index))
        self.assertEqual(set(expected), {"body", "fur"})
        for buffers, reference in expected.values():
            for value, original in zip(buffers, reference):
                self.assertEqual(value.dtype, original.dtype)
                self.assertEqual(value.shape, original.shape)
                self.assertEqual(value.tobytes(), original.tobytes())

    def test_sse_buffers_do_not_publish_partial_native_results(self):
        from morphbench.common.nif_source import NifSource
        from morphbench.common.nif_buffers import mesh_buffers
        path = common.write_nif(self.pynifly, Path(self.tmp.name) / "stream.nif", {"body": BODY},
                                game="SKYRIMSE")
        with NifSource(path) as src:
            shape = src.open(self.cfg).shapes[0]
            with patch.object(src.library.nifly, "getShapeBoneWeights", return_value=5):
                reader = mesh_buffers(shape, src.library)[4]
                with self.assertRaisesRegex(RuntimeError, "getShapeBoneWeights"):
                    reader(0)
            def short_read(*_):
                return 1
            with patch.object(src.library.nifly, "getTriangles", short_read):
                with self.assertRaisesRegex(RuntimeError, "short_read"):
                    mesh_buffers(shape, src.library)

    def test_native_scope_owns_one_handle_across_readers(self):
        from morphbench.common import nif_source as module
        from morphbench.common.model import read_body_tri_bindings
        closed = []
        stub = SimpleNamespace(shapes=[], close=lambda: closed.append(1))
        with patch.object(module, "open_nif", return_value=stub) as loader:
            with module.NifSource(self.path) as src:
                for _ in range(2):
                    with module.NifSource.read(src, self.cfg) as view:
                        self.assertIs(view.nif, stub)
                self.assertEqual((loader.call_count, closed), (1, []))
            self.assertEqual(len(closed), 1)
            read_body_tri_bindings(self.path, self.cfg)
            self.assertEqual(len(closed), 2)
            with self.assertRaisesRegex(ValueError, "interrupted"):
                with module.NifSource.read(self.path, self.cfg):
                    raise ValueError("interrupted")
            self.assertEqual(len(closed), 3)
            with patch.object(module, "read_nif_scene_graph", side_effect=RuntimeError("graph error")):
                with self.assertRaisesRegex(ValueError, "graph error"):
                    BodyModel.from_nif(self.path, self.cfg)
            self.assertEqual(len(closed), 4)

    def test_mesh_changed_during_native_read(self):
        from morphbench.common import nif_source as module
        native = module.open_nif(self.pynifly, self.path)
        original = self.path.read_bytes()

        def replaces_source(*_):
            self.path.write_bytes(original + b"changed after open")
            return native

        with patch.object(module, "open_nif", side_effect=replaces_source):
            with self.assertRaisesRegex(ValueError, module.t("workspace.stale")):
                BodyModel.from_nif(self.path, self.cfg)

    def test_textures_empty(self):
        """Empty texture slots do not turn into empty strings in the list."""
        self.assertEqual(self.model.shape("body").textures, [])

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            BodyModel.from_nif(Path(self.tmp.name) / "none.nif", self.cfg)

    def test_open_finds_tri_next_to_mesh(self):
        """tiny_0.nif -> tiny.tri: the weight suffix is dropped and the morph file is found
        on its own."""
        TripFile = common.trip_file_class(self.cfg)
        trip = TripFile()
        moved = [tuple(v[k] + (1.0 if (i == 3 and k == 2) else 0.0) for k in range(3))
                 for i, v in enumerate(BODY["verts"])]
        trip.set_morphs("body", {"Up": moved}, BODY["verts"])
        tri = Path(self.tmp.name) / "tiny.tri"
        trip.write(str(tri))

        bench = MorphBench(self.cfg)
        summary = bench.open(self.path)
        self.assertEqual(summary["tri"], str(tri))
        self.assertEqual(summary["triKind"], "TRIP")
        self.assertEqual(summary["morphs"], 1)
        self.assertEqual(bench.morph_stats()[0]["vertices"], 1)
        self.assertEqual(bench.morph_bones("body", "Up"), [{"bone": "NPC R Hand [RHnd]", "share": 1.0}])
        self.assertIsNone(bench.view_state()["focus"])

    def test_open_without_tri(self):
        bench = MorphBench(self.cfg)
        summary = bench.open(self.path)
        self.assertIsNone(summary["tri"])
        self.assertEqual(summary["morphs"], 0)
        self.assertIsNone(bench.analyzer)

    def test_exact_tri_precedes_neutral_weight_pair_in_both_open_paths(self):
        TripFile = common.trip_file_class(self.cfg)
        neutral = self.path.with_name("tiny.tri")
        specific = self.path.with_name("TINY_0.TRI")
        for path, name in ((neutral, "Neutral"), (specific, "Specific")):
            trip = TripFile()
            trip.shapes["body"] = {name: [(1, (0.0, 0.0, 1.0))]}
            trip.write(str(path))

        bench = MorphBench(self.cfg)
        self.assertEqual(bench.open(self.path)["tri"], str(specific))
        self.assertEqual(bench.morphs(), ["Specific"])
        self.assertEqual(bench.open_entry("tiny_0.nif", self.path.parent)["tri"], str(specific))
        specific.unlink()
        self.assertEqual(bench.open(self.path)["tri"], str(neutral))
        self.assertEqual(bench.open(self.path, tri="")["morphs"], 0)


class TestSkinPalette(unittest.TestCase):
    def test_keeps_weights_by_block_when_wrapper_labels_collide(self):
        from morphbench.model import NifSceneGraph, _skin_bones, _skin_bones_by_name

        weights = [[(1, 0.25)], [(2, 1.0)], [(1, 0.25), (3, 0.5)]]
        shape = SimpleNamespace(bone_ids=[9, 20, 9], bone_names=["Bell", "Bell", "Belly"],
                                _bone_weights=weights.__getitem__)
        graph = NifSceneGraph({9: {"name": "Belly"}, 20: {"name": "Bell"}}, {}, None, [])
        bones = _skin_bones(shape, graph)

        self.assertEqual(bones[9].block, 9)
        self.assertEqual(bones[9].name, "Belly")
        self.assertEqual(bones[9].wrapper_labels, ("Bell", "Belly"))
        self.assertEqual(bones[9].weights, {1: 0.5, 3: 0.5})
        self.assertEqual(bones[20].weights, {2: 1.0})

        shape.bone_names = ["Bell"]
        bones = _skin_bones(shape, graph)
        self.assertEqual((bones[9].name, bones[20].name), ("Belly", "Bell"))
        self.assertEqual(bones[9].wrapper_labels, ())
        self.assertEqual(bones[9].weights, {1: 0.5, 3: 0.5})
        self.assertEqual(bones[20].weights, {2: 1.0})

        graph.nodes[20]["name"] = "Belly"
        bones = _skin_bones(shape, graph)
        merged = _skin_bones_by_name(bones)["Belly"]
        self.assertIsNone(merged.block)
        self.assertEqual(merged.weights, {1: 0.5, 2: 1.0, 3: 0.5})
        self.assertEqual(bones[9].weights, {1: 0.5, 3: 0.5})

    def test_rest_nodes_compose_scale_and_preserve_ambiguous_local_transform(self):
        from morphbench.model import NifSceneGraph, _mesh_rest_nodes

        def node(block, translation, scale):
            return SimpleNamespace(id=block, transform=SimpleNamespace(
                rotation=np.eye(3), translation=translation, scale=scale))

        native = {
            0: node(0, [10, 0, 0], 2),
            4: node(4, [0, 3, 0], 0.5),
            9: node(9, [0, 0, 4], 1),
            20: node(20, [0, 0, 4], 1),
        }
        graph = NifSceneGraph({block: {"name": "Duplicate"} for block in native},
                              {4: {0}, 9: {4}, 20: {0, 4}}, 0, [])
        rest = _mesh_rest_nodes(SimpleNamespace(read_node=lambda id: native[id]),
                                SimpleNamespace(NiNode=SimpleNamespace), graph)

        self.assertEqual(rest[9].parents, (4,))
        self.assertEqual(rest[9].local[:3, 3].tolist(), [0, 0, 4])
        self.assertEqual(rest[9].world[:3, 3].tolist(), [10, 6, 4])
        self.assertEqual(rest[20].parents, (0, 4))
        self.assertEqual(rest[20].local[:3, 3].tolist(), [0, 0, 4])
        self.assertIsNone(rest[20].world)


class TestReadingSurvivesTheLibrary(unittest.TestCase):
    """A failure of the native library in the middle of the reading is a refusal, not a crash.

    Opening the file is not the only place nifly can give up: a mesh of this build opens,
    lists its shapes and then fails on the texture coordinates of one of them - and the file
    is sound, its block table adds up to the byte. That reached the user as a traceback out
    of a DLL. Every entry point of the workbench answers "the file you named will not do"
    with one line and code 2, and this is such a case whatever the library stumbled on.
    """

    def setUp(self):
        self.tmp = common.temporary(self)
        self.cfg = common.config(self.tmp.name)

    def test_a_failure_after_the_file_is_open_becomes_one_line(self):
        from morphbench.common import nif_source as module
        native = Exception("Error calling nifly getUVs: exception: access violation "
                           "reading 0x0000000000000000")

        class Stub:                                 # what open_nif hands back
            @property
            def shapes(self):
                raise native

        path = Path(self.tmp.name) / "drops.nif"
        path.write_bytes(bytes(64))          # stubbed reading: it need only exist
        original = module.open_nif
        module.open_nif = lambda pynifly, where: Stub()
        try:
            with self.assertRaises(ValueError) as caught:
                BodyModel.from_nif(path, self.cfg)
        finally:
            module.open_nif = original
        self.assertIn("drops.nif", str(caught.exception))
        self.assertIn("getUVs", str(caught.exception))       # the library's own words kept
        self.assertIs(caught.exception.__cause__, native)    # and the failure itself kept

    def test_a_shape_without_texture_coordinates_is_read_all_the_same(self):
        """Geometry that is never drawn carries no texture coordinates, and the format lets
        it: `BS Vector Flags` has the bit clear. `blood_dripping.nif` of OVirginity Reflowered
        is such a file - its one shape is the mesh a particle system emits from, positions and
        triangles and nothing else - and nifly hands back a null pointer for the array that is
        not there. Asking for what a sound file never had must not cost the file its answer:
        the workbench keeps the coordinates and looks at nothing else in them."""
        from morphbench.common import nif_source as module

        class Shape:
            name, id, properties = "testmitGeo:0", 4, None
            verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
            tris = [(0, 1, 2)]
            normals, bone_weights, textures = None, {}, {}

            @property
            def uvs(self):
                raise Exception("Error calling nifly getUVs: exception: access violation")

        class Nif:
            shapes = [Shape()]

        path = Path(self.tmp.name) / "drops.nif"
        path.write_bytes(bytes(64))
        original = module.open_nif
        module.open_nif = lambda pynifly, where: Nif()
        try:
            body = BodyModel.from_nif(path, self.cfg)
        finally:
            module.open_nif = original
        shape = body.shape("testmitGeo:0")
        self.assertIsNone(shape.uvs)
        self.assertEqual(shape.vertex_count, 3)
        self.assertEqual(shape.triangle_count, 1)

    def test_a_refusal_with_no_words_still_names_the_format(self):
        """nifly refuses a file of a foreign generation with an empty message, and empty
        brackets tell nobody anything. The first line of a NIF is plain text and says what
        the library will not: BodySlide keeps an Oblivion-era skeleton among its resources,
        and naming its version is the whole of the explanation."""
        from morphbench.model import open_nif

        class Library:
            @staticmethod
            def NifFile(where):
                raise Exception("''")       # the two characters nifly actually gives back

        path = Path(self.tmp.name) / "skeleton_ob.nif"
        path.write_bytes(b"Gamebryo File Format, Version 20.0.0.5" + bytes([10]) + bytes(32))
        with self.assertRaises(ValueError) as caught:
            open_nif(Library, path)
        said = str(caught.exception)
        self.assertIn("20.0.0.5", said)
        self.assertNotIn("''", said)        # and the quoted nothing does not travel with it

    def test_our_own_refusal_is_not_dressed_up_as_the_library(self):
        """The guard sits around someone else's code, so it must not relabel ours: a refusal
        raised inside comes out as it went in, with its own type and its own text."""
        from morphbench.model import reading_nif
        mine = KeyError("the mesh has no shape 'body'")
        with self.assertRaises(KeyError) as caught:
            with reading_nif(Path("anywhere.nif")):
                raise mine
        self.assertIs(caught.exception, mine)


if __name__ == "__main__":
    common.main()
