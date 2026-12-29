# -*- coding: utf-8 -*-
"""Morphs in memory: the empty slider, the declared-but-absent one, applying with an amount
and with vertex numbers past the end of the mesh.

An empty morph is a quiet breakage: it is in the file, it takes a value and reads back by
the same number - and yet it moves not a single vertex. What is checked here is that the tool
sees it, tells it apart from one that is not there at all, and that no calculation falls
over on it. Vertex numbers past the end of the mesh are the second quiet breakage: the morph
file was built against another mesh, and the tool has to clip such numbers rather than fall
over in the middle of a report.
"""
import json
import math
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

from morphbench import Morph, MorphSet  # noqa: E402


class TestEmptyMorph(unittest.TestCase):
    """A morph without a single vertex."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.body = common.grid("body", 3, 3)
        self.empty = common.empty_morph("Empty", "body")
        self.up = common.morph("Up", "body", [4], [(0.0, 0.0, 1.0)])
        self.ms = common.morph_set(self.empty, self.up)
        self.bench = common.bench(self.tmp.name, common.model(self.body), self.ms)

    def test_flags_and_measures(self):
        """An empty morph presents itself as one: no vertices, no shifts, no region."""
        self.assertTrue(self.empty.is_empty)
        self.assertEqual(self.empty.vertex_count, 0)
        self.assertEqual(self.empty.max_shift, 0.0)
        self.assertEqual(self.empty.mean_shift, 0.0)
        self.assertEqual(self.empty.lengths().shape, (0,))
        self.assertIsNone(self.empty.region(self.body))
        self.assertFalse(self.up.is_empty)

    def test_apply_returns_same_vertices(self):
        """Applying an empty morph changes nothing and makes no copy."""
        out = self.empty.apply(self.body.verts, 1.0)
        self.assertIs(out, self.body.verts)
        self.assertTrue(np.array_equal(out, self.body.verts))

    def test_listed_as_empty(self):
        """The empty morph makes the list of empty ones; the working one does not."""
        self.assertEqual([m.name for m in self.ms.empty()], ["Empty"])
        rows = self.bench.empty_morphs()
        self.assertEqual(rows, [{"shape": "body", "morph": "Empty", "vertices": 0,
                                 "maxShift": 0.0, "meanShift": 0.0, "bounds": None}])
        stats = common.by_key(self.bench.morph_stats(), "morph")
        self.assertEqual(stats["Up"]["vertices"], 1)
        self.assertEqual(stats["Up"]["maxShift"], 1.0)
        self.assertEqual(stats["Up"]["bounds"], {"min": [1.0, 1.0, 0.0], "max": [1.0, 1.0, 0.0]})

    def test_nothing_crashes_on_empty(self):
        """Not one reading falls over on an empty morph: strain and focus do not count it,
        the colouring comes out zero, the layers come out absent."""
        self.assertIsNone(self.bench.analyzer.edge_strain("body", "Empty"))
        self.assertIsNone(self.bench.analyzer.strain("body", "Empty"))
        self.assertEqual([r["morph"] for r in self.bench.strain()], ["Up"])
        self.assertTrue(np.all(self.bench.morph_key("body", "Empty") == 0))
        self.assertTrue(np.all(self.bench.strain_key("body", "Empty") == 0))
        self.assertEqual(self.bench.morph_bones("body", "Empty"), [])
        self.assertEqual(self.bench.bones_left_behind("body", "Empty"), [])
        with self.assertRaises(KeyError):
            self.bench.focus_morph("Empty")
        self.assertEqual([target["name"] for target in self.bench.focus_targets()["morphs"]],
                         ["Up"])

    def test_missing_morphs(self):
        """A slider that is declared but absent is named; the ones that exist - even the
        empty ones - are left alone; the order asked for is kept."""
        self.assertEqual(self.bench.missing_morphs(["Up", "Ghost", "Empty", "Other"]),
                         ["Ghost", "Other"])
        self.assertEqual(self.bench.missing_morphs([]), [])
        self.assertEqual(self.bench.analyzer.declared_but_absent(["Empty"]), [])


class TestApply(unittest.TestCase):
    """Morph.apply: the amount, the source left untouched, numbers past the end of the mesh."""

    def setUp(self):
        self.verts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], dtype=np.float32)
        self.m = common.morph("Up", "body", [1, 3], [(0.0, 0.0, 2.0), (1.0, 0.0, 0.0)])

    def test_amount(self):
        """The offset is multiplied by the amount; untouched vertices stay where they were."""
        out = self.m.apply(self.verts, 0.5)
        self.assertTrue(np.allclose(out[1], [1, 0, 1]))
        self.assertTrue(np.allclose(out[3], [1.5, 1, 0]))
        self.assertTrue(np.array_equal(out[[0, 2]], self.verts[[0, 2]]))
        back = self.m.apply(self.verts, -1.0)
        self.assertTrue(np.allclose(back[1], [1, 0, -2]))

    def test_source_untouched(self):
        """The cloud passed in does not change: apply hands back a copy."""
        before = self.verts.copy()
        out = self.m.apply(self.verts, 1.0)
        self.assertIsNot(out, self.verts)
        self.assertTrue(np.array_equal(self.verts, before))

    def test_zero_amount(self):
        """An amount of zero - the same vertices, with no copy made."""
        self.assertIs(self.m.apply(self.verts, 0.0), self.verts)

    def test_indices_beyond_mesh_are_clipped(self):
        """A morph built against a bigger mesh: the numbers over the end are dropped, the
        rest still work."""
        m = common.morph("Big", "body", [1, 99, 7], [(0.0, 0.0, 1.0)])
        out = m.apply(self.verts, 1.0)
        self.assertEqual(out.shape, self.verts.shape)
        self.assertTrue(np.allclose(out[1], [1, 0, 1]))
        self.assertTrue(np.array_equal(out[[0, 2, 3]], self.verts[[0, 2, 3]]))

    def test_repeated_indices_keep_the_last_offset_and_follow_edits(self):
        m = common.morph("Overlap", "body", [0, 2, 0], [(0, 0, 1), (1, 2, 0), (0, 0, 3)])
        m.offsets.flags.writeable = False
        expected = self.verts.copy()
        expected[0, 2] = 1.5
        expected[2] += [0.5, 1, 0]
        np.testing.assert_array_equal(m.apply(self.verts, 0.5), expected)
        m.indices[2] = len(self.verts)
        expected[0, 2] = 0.5
        np.testing.assert_array_equal(m.apply(self.verts, 0.5), expected)
        m.indices[:] = 99
        np.testing.assert_array_equal(m.apply(self.verts, 0.5), self.verts)

    def test_boolean_indices_remain_vertex_masks_in_application_and_focus(self):
        mask = np.ones(len(self.verts), dtype=bool)
        m = Morph("All", "body", mask, self.verts.copy())
        np.testing.assert_array_equal(m.apply(self.verts), self.verts * 2)
        with tempfile.TemporaryDirectory() as folder:
            bench = common.bench(folder, common.model(common.grid("body", 2, 2)), common.morph_set(m))
            bench.focus_morph("All")
            self.assertEqual(bench.view_state()["focus"]["centre"], [0.5, 0.5, 0.0])


class TestDisplacementStats(unittest.TestCase):
    def test_stats_keep_finite_max_and_mean_across_the_float32_input_range(self):
        with tempfile.TemporaryDirectory() as folder:
            largest = float(np.finfo(np.float32).max)
            smallest = float(np.nextafter(np.float32(0), np.float32(1)))
            large = common.morph("Large", "body", [0, 1], [(largest, largest, 0), (largest, 0, 0)])
            small = common.morph("Small", "body", [2], [(smallest, smallest, 0)])
            shape = common.grid("body", 2, 2)
            bench = common.bench(folder, common.model(shape), common.morph_set(large, small))
            bench.set_slider("Large", 1)
            self.assertTrue(np.isfinite(bench.deformed("body")).all())
            with np.errstate(over="raise", under="raise"):
                rows = bench.morph_stats()
                small_length = small.lengths()[0]
            rows = common.by_key(json.loads(json.dumps(rows, allow_nan=False)), "morph")
            large_length = math.hypot(largest, largest)
            self.assertTrue(math.isclose(rows["Large"]["maxShift"], large_length, rel_tol=1e-15))
            self.assertTrue(math.isclose(rows["Large"]["meanShift"], (large_length + largest) / 2, rel_tol=1e-15))
            self.assertTrue(math.isclose(small_length, math.hypot(smallest, smallest), rel_tol=1e-15))
            self.assertEqual(rows["Small"]["meanShift"], small_length)
            self.assertEqual(rows["Small"]["maxShift"], small_length)


class TestOutOfRangeAcrossFacade(unittest.TestCase):
    """A morph file built for another mesh: vertex numbers past the end of the shape. Every
    reading has to clip them the way apply does - falling over in the middle of a report is
    worse than a wrong row."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        nx = ny = 4
        body = common.grid("body", nx, ny, bones={
            "Hand": common.bone("Hand", common.columns(nx, ny, (0, 1))),
            "Finger": common.bone("Finger", common.columns(nx, ny, (2, 3)))})
        fur = common.grid("fur", nx, ny, z=1.0)
        # Vertices 2 and 3 exist; 40 and 99 do not.
        self.m = common.morph("Up", "body", [2, 3, 40, 99], [(0.0, 0.0, 1.0)])
        self.bench = common.bench(self.tmp.name, common.model(body, fur), common.morph_set(self.m))

    def test_keys_and_bindings(self):
        key = self.bench.morph_key("body", "Up")
        self.assertEqual(key.shape, (16,))
        self.assertTrue(np.all(key[[2, 3]] == 1.0))
        self.assertEqual(float(key.sum()), 2.0)
        self.assertEqual(self.bench.morph_bones("body", "Up"), [{"bone": "Finger", "share": 1.0}])
        self.assertEqual(self.bench.bones_left_behind("body", "Up"),
                         [{"bone": "Finger", "leftBehind": 0.75}])

    def test_bone_shares_count_distinct_vertices_and_positive_weights(self):
        shape = self.bench.model.shape("body")
        shape.bones["Other"] = common.Bone("Other", {2: 0.0, 3: 0.1, 99: 1.0})
        self.m.indices[:] = [2, 3, 3, 99]
        self.assertEqual(self.bench.morph_bones("body", "Up"),
                         [{"bone": "Finger", "share": 1.0}, {"bone": "Other", "share": 0.5}])
        self.assertEqual(self.bench.bones_left_behind("body", "Up"),
                         [{"bone": "Finger", "leftBehind": 0.75}])
        self.assertIs(type(self.bench.morph_bones("body", "Up")[0]["share"]), float)
        self.assertIs(type(self.bench.bones_left_behind("body", "Up")[0]["leftBehind"]), float)
        self.m.indices[:] = 99
        self.assertEqual(self.bench.bones_left_behind("body", "Up"), [])
        self.assertEqual(self.bench.morph_bones("body", "Up", 0),
                         [{"bone": name, "share": 0.0} for name in shape.bones])

    def test_strain_layers_focus_deformed(self):
        self.assertEqual(len(self.bench.strain()), 1)
        self.assertTrue(np.isfinite(self.bench.strain_key("body", "Up")).all())
        rows = common.by_key(self.bench.layers("Up"), "follower")
        self.assertEqual(rows["fur"]["expectedMax"], 1.0)
        self.assertEqual(rows["fur"]["contact"], 0.125)
        self.bench.focus_morph("Up")
        self.assertEqual(self.bench.view_state()["focus"]["centre"], [2.5, 0.0, 0.0])
        self.assertEqual([target["name"] for target in self.bench.focus_targets()["morphs"]],
                         ["Up"])
        self.bench.set_slider("Up", 1.0)
        self.assertTrue(np.allclose(self.bench.deformed("body")[[2, 3], 2], 1.0))

    def test_morph_stats_survive(self):
        """The card of a morph is the first thing asked about a mesh and its morphs. It has
        to show a morph with numbers over the end, not fall over with an IndexError."""
        try:
            rows = self.bench.morph_stats()
        except IndexError as e:
            self.fail("morph_stats fell over on a vertex number beyond the mesh: %s" % e)
        self.assertEqual(rows[0]["morph"], "Up")
        self.assertEqual(rows[0]["bounds"], {"min": [2.0, 0.0, 0.0], "max": [3.0, 0.0, 0.0]})


class TestMorphSetLookup(unittest.TestCase):
    """The lookup methods of a set: names, shapes, search."""

    def test_names_and_lookup(self):
        ms = common.morph_set(
            common.morph("B", "body", [0], [(1.0, 0.0, 0.0)]),
            common.morph("A", "body", [0], [(1.0, 0.0, 0.0)]),
            common.morph("B", "fur", [0], [(1.0, 0.0, 0.0)]),
            common.morph("C", "fur", [0], [(1.0, 0.0, 0.0)]))
        self.assertEqual(ms.names(), ["A", "B", "C"])
        self.assertEqual(ms.shape_names(), ["body", "fur"])
        self.assertIsNone(ms.get("body", "C"))
        self.assertIsNone(ms.get("head", "A"))
        self.assertIsInstance(ms.get("fur", "B"), Morph)
        self.assertEqual(sorted(ms.for_morph("B")), ["body", "fur"])
        self.assertEqual(list(ms.for_morph("A")), ["body"])
        self.assertEqual(ms.for_morph("Z"), {})
        self.assertEqual(ms.empty(), [])

    def test_single_name_lookup_is_bounded_and_tracks_edits(self):
        ms = common.morph_set()
        with tempfile.TemporaryDirectory() as folder:
            bench = common.bench(folder, common.sample_model(), ms)
            keys = ms.by_shape["body"] = dict.fromkeys(f"key{i}" for i in range(1000))
            observed = []
            collect = ms._name_set

            def capture(requested):
                found = collect(requested)
                observed.append(len(found))
                return found

            ms._name_set = capture
            self.assertTrue(bench.has_morph("key999"))
            del keys["key999"]
            self.assertFalse(bench.has_morph("key999"))
            self.assertFalse(bench.has_morph(None))
            self.assertEqual(observed, [1, 0])

    def test_names_follow_current_shape_maps(self):
        ms = common.morph_set()
        with tempfile.TemporaryDirectory() as folder:
            bench = common.bench(folder, common.sample_model(), ms)
            query = ["gone", "Up", "up", "gone", "Верх"]
            self.assertEqual(bench.missing_morphs(query), query)
            ms.by_shape.update(body={}, fur={})
            for shape in ms.by_shape:
                ms.by_shape[shape]["Up"] = common.empty_morph("Up", shape)
            ms.by_shape["fur"]["Верх"] = common.empty_morph("Верх", "fur")
            bench.morphs().clear()
            self.assertEqual(bench.morphs(), ["Up", "Верх"])
            self.assertEqual(bench.summary()["morphs"], 2)
            self.assertEqual(bench.missing_morphs(query), ["gone", "up", "gone"])
            del ms.by_shape["body"]["Up"]
            self.assertEqual(bench.set_slider("Up", 1), {"Up": 1.0})
            self.assertEqual(bench.strain_set(), [])
            ms.by_shape["fur"] = {}
            self.assertEqual(bench.missing_morphs(query), query)
            with self.assertRaises(KeyError):
                bench.set_slider("Up", 0)
            with self.assertRaises(KeyError):
                bench.strain_set()
            self.assertEqual(bench.sliders(), {"Up": 1.0})

    def test_enumeration_is_independent_of_input_order_and_mapping_type(self):
        class KeysOnly(dict):
            def __getitem__(self, key):
                raise AssertionError("enumeration only needs keys")

        names = ["z", "a", "A", "я", "А", "a", "01", "10"]
        expected = sorted(set(names))
        for order in (names, names[::-1], expected):
            ms = MorphSet("body.tri", "TRIP", {"body": dict.fromkeys(order[:-1]),
                                               "fur": KeysOnly.fromkeys(order[-3:])})
            self.assertEqual(ms.names(), expected)
            self.assertEqual(ms._name_set(), set(expected))

    def test_custom_name_views_are_authoritative(self):
        class Filtered(MorphSet):
            def names(self):
                return [n for n in super().names() if n == "Up"] * 2

        ms = common.sample_morphs()
        filtered = Filtered(ms.path, ms.kind, ms.by_shape)
        adapter = SimpleNamespace(path=ms.path, kind=ms.kind, get=ms.get, names=filtered.names)
        ms.names = lambda: ["Up", "Up"]
        with tempfile.TemporaryDirectory() as folder:
            for source in (filtered, ms, adapter):
                with self.subTest(source=type(source)):
                    bench = common.bench(folder, common.sample_model(), source)
                    self.assertTrue(bench.has_morph("Up"))
                    self.assertFalse(bench.has_morph("Wide"))
                    self.assertEqual(bench.summary()["morphs"], 2)
                    self.assertEqual(bench.missing_morphs(["Wide", "Up"]), ["Wide"])
                    self.assertEqual(bench.set_slider("Up", 1), {"Up": 1.0})
                    with self.assertRaises(KeyError):
                        bench.set_slider("Wide", 1)
                    with self.assertRaises(KeyError):
                        bench.strain_set({"Wide": 1})

    def test_short_queries_keep_one_snapshot_across_wide_and_small_shapes(self):
        ms = common.morph_set(*(common.empty_morph(str(i), "body") for i in range(128)),
                              common.empty_morph("127", "fur"), common.empty_morph("OnlyFur", "fur"))
        with tempfile.TemporaryDirectory() as folder:
            bench = common.bench(folder, common.sample_model(), ms)
            query = ["OnlyFur", "missing", "0", "127", "missing"]
            self.assertEqual(bench.missing_morphs(query), ["missing", "missing"])
            self.assertEqual(bench.missing_morphs(iter(query)), ["missing", "missing"])
            self.assertEqual(bench.missing_morphs(bench.morphs()), [])

            class Edit:
                def __float__(self):
                    del ms.by_shape["body"]["0"]
                    return 0.25

            self.assertEqual(bench.set_sliders({"OnlyFur": Edit(), "0": 1}),
                             {"OnlyFur": 0.25, "0": 1.0})
            self.assertEqual(bench.missing_morphs(query), ["missing", "0", "missing"])
            with self.assertRaises(KeyError):
                bench.strain_set()

    def test_validation_order_and_zero_filter(self):
        with tempfile.TemporaryDirectory() as folder:
            bench = common.bench(folder, common.sample_model(), common.sample_morphs())
            bench.set_slider("Up", 0.5)
            bad = {"Up": 1, "Z": 1, "A": 1}
            for method in (bench.set_sliders, bench.strain_set):
                with self.assertRaisesRegex(KeyError, "'Z'"):
                    method(bad)
            with self.assertRaisesRegex(ValueError, "'Up'"):
                bench.set_sliders({"Up": "bad", "Z": 0})
            with self.assertRaisesRegex(KeyError, "'Z'"):
                bench.set_sliders({"Z": 0, "Up": "bad"})
            self.assertEqual(bench.sliders(), {"Up": 0.5})
            self.assertEqual(bench.strain_set({"Z": 0, "Up": 0.5}), bench.strain_set())

    def test_native_lookups_do_not_sort_names(self):
        with tempfile.TemporaryDirectory() as folder:
            bench = common.bench(folder, common.sample_model(), common.sample_morphs())
            with patch("morphbench.morphs.sorted", create=True, side_effect=AssertionError):
                self.assertEqual(bench.missing_morphs(["Up", "X"]), ["X"])
                bench.set_slider("Up", 1)
                self.assertEqual(len(bench.strain_set()), 2)
                self.assertEqual(bench.summary()["morphs"], 4)
            self.assertEqual(bench.morphs(), ["Empty", "Tip", "Up", "Wide"])


if __name__ == "__main__":
    common.main()
