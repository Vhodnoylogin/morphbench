"""Analytic controls on a mesh with a UV split and two open rings."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from common import BodyModel, Shape, Morph
from morphbench.morphs.fields import FieldEditor, read_recipe
from morphbench.morphs.field_geometry import FieldMesh


def tube():
    ring = [[1, 1], [1, -1], [-1, -1], [-1, 1], [1, 1]]
    vertices = np.array([[x, y, z] for z in range(3) for x, y in ring], np.float32)
    faces = np.array([t for i in (*range(4), *range(5, 9))
                      for t in ([i, i+1, i+5], [i+5, i+1, i+6])])
    return vertices, faces


def editor():
    v, f = tube()
    model = BodyModel(Path("example.nif"), {n: Shape(n, v, f, None, None, {}) for n in ("Body", "Bra")})
    sources = {s: {n: Morph(n, s, np.arange(len(v)), v * gain) for n, gain in (("Size", .5), ("Smaller", -.25))}
               for s in model.shapes}
    return FieldEditor(model, sources, {"nifSha256": "0"*64, "triSha256": "1"*64})


def op(kind, **kwargs):
    return {"op": kind, "morph": "Size", "shape": "Body", **kwargs}


class TestFieldEditor(unittest.TestCase):
    def test_sparse_read_does_not_expand_mutate_or_treat_tiny_offsets_as_zero(self):
        edit = editor()
        ids = np.array([14, 4, 1], np.uint16)
        vectors = np.array([[0, 0, 1e-8], [0, 0, 0], [2, 0, 0]], np.float32)
        edit.base["Body"]["Size"] = Morph("Size", "Body", ids, vectors)
        with patch("morphbench.morphs.fields.dense", side_effect=AssertionError):
            out = edit.get("Body", "Size")
        self.assertEqual(out["indices"], [1, 14])
        self.assertEqual(out["deltas"], [2, 0, 0, 0, 0, float(np.float32(1e-8))])
        out["indices"].clear()
        out["deltas"][0] = 3
        np.testing.assert_equal(ids, [14, 4, 1])
        np.testing.assert_equal(edit.delta("Body", "Size")[ids], vectors)

    def test_all_field_readers_reject_invalid_rows(self):
        from morphbench.morphs import MorphSet
        from morphbench.morphs.fields import preview_source
        edit = editor()
        library = MorphSet("fields.tri", "TRIP", edit.base)
        edit.model.source_sha256 = library.source_sha256 = "a"*64
        self.assertTrue(preview_source(edit.model, library))
        for indices, vectors in [([0, 0], np.zeros((2, 3))), ([0, 15], np.ones((2, 3))),
                                 ([-1], np.ones((1, 3))), ([1.], np.zeros((1, 3))),
                                 ([0], np.ones((1, 2))), ([0], np.full((1, 3), np.inf))]:
            with self.subTest(indices=indices):
                edit.base["Body"]["Size"] = Morph("Size", "Body", np.array(indices), vectors)
                for read in (edit.get, edit.delta):
                    with self.assertRaises(ValueError):
                        read("Body", "Size")
                self.assertIsNone(preview_source(edit.model, library))

    def test_weld_lock_and_taper(self):
        edit = editor()
        w = edit.meshes["Body"].mask({})
        np.testing.assert_equal(w, np.repeat([0., 1., 0.], 5))
        mask = {"axis": {"start": [0, 0, 0], "end": [0, 0, 2], "radius": 4}}
        edit.apply(op("radial", target="Taper", amount=-.25, mask=mask))
        v = edit.delta("Body", "Taper")
        np.testing.assert_equal(v[:, 2], 0)
        np.testing.assert_equal(v[:5], 0)
        np.testing.assert_equal(v[5], [-.25, -.25, 0])
        np.testing.assert_equal(v[5], v[9])
        self.assertEqual(edit.preview("Body", "Taper")["metrics"]["joinShift"], 0)

    def test_split_mirrored_interval_signed_reconstruction(self):
        edit = editor()
        mask = {"mirror": True, "axis": {"start": [1, 1.5, 0], "end": [1, 1.5, 2],
                                         "radius": 1, "feather": 1}}
        edit.apply(op("split", mask=mask, inside="Core", outside="Rest"))
        get = lambda n: edit.delta("Body", n)
        source = get("Size")
        np.testing.assert_allclose(get("Core")[[5, 8, 9]], source[[5, 8, 9]] * .5)
        np.testing.assert_equal(get("Core")[[0, 1, 6, 7]], 0)
        for k in (-.5, 0, 1, 2):
            np.testing.assert_allclose(k * (get("Core") + get("Rest")), k * source)
        self.assertEqual(edit.names("Bra"), ["Size", "Smaller"])

    def test_history_replay_and_identities(self):
        edit = editor()
        batch = [op("gain", amount=-.26, shape=s) for s in ("Body", "Bra")]
        edit.apply(batch)
        batch[0]["amount"] = -1
        recipe = read_recipe(json.dumps(edit.recipe()))
        self.assertEqual(recipe["operations"][0]["amount"], -.26)
        self.assertNotIn("example.nif", str(recipe))
        before = edit.delta("Body", "Size", source=True)
        for s in ("Body", "Bra"):
            np.testing.assert_allclose(edit.delta(s, "Size")[5], before[5]*.74)
        self.assertTrue(edit.undo())
        self.assertFalse(edit.changed)
        self.assertTrue(edit.redo())
        other = editor().replay(recipe)
        np.testing.assert_equal(edit.delta("Bra", "Size"), other.delta("Bra", "Size"))
        for k, value in [("version", True), ("version", 2), ("basis", "source"), ("sources", {}),
                         ("shapes", {}), ("operations", recipe["operations"] + [op("bad")])]:
            with self.assertRaises(ValueError):
                other.replay({**recipe, k: value})
            self.assertEqual(other.recipe(), recipe)
        with self.assertRaises(ValueError):
            read_recipe('{"version":2,"version":1}')
        edit.undo()
        edit.apply(op("gain", amount=.3))
        self.assertFalse(edit.redo())

    def test_branching_preview_reuses_only_accepted_prefix(self):
        edit = editor().apply(op("gain", amount=1)).apply(op("gain", amount=.5))
        source = edit.delta("Body", "Size")
        shorter = edit.recipe()
        shorter["operations"].pop()
        fork = edit.fork(shorter)
        self.assertEqual(fork.recipe(), shorter)
        fork.apply(op("patch", indices=[1], deltas=[1, 2, 3]))
        np.testing.assert_array_equal(edit.delta("Body", "Size"), source)
        np.testing.assert_array_equal(fork.delta("Body", "Size"),
                                      editor().replay(fork.recipe()).delta("Body", "Size"))
        shorter["operations"][0]["amount"] = True
        with self.assertRaises(ValueError):
            edit.fork(shorter)

    def test_recipe_reuses_only_equal_typed_json_and_preserves_undo(self):
        model = editor().apply(op("patch", indices=[1], deltas=[1, 2, 3]))
        recipe = model.recipe()
        first = recipe["operations"][0]
        recipe["operations"][0] = dict(reversed(first.items()))
        self.assertIs(model.fork(recipe, reuse_unchanged=True), model)
        other = model.fork(recipe)
        self.assertIsNot(other, model)
        self.assertTrue(other.undo())
        self.assertTrue(model.changed)
        for key, bad in (("indices", [True]), ("indices", [1.]), ("deltas", [True, 2, 3])):
            changed = dict(recipe, operations=[{**first, key: bad}])
            with self.assertRaises(ValueError):
                model.fork(changed, reuse_unchanged=True)
            self.assertEqual(model.recipe(), recipe)
        recipe["operations"].append(op("gain", amount=.1))
        model.replay(recipe)
        self.assertTrue(model.undo())
        self.assertEqual(model.recipe()["operations"], [first])
        self.assertTrue(model.redo())

    def test_recipe_rejects_constants_and_nested_duplicate_keys(self):
        for data in ('{"amount": NaN}', '[Infinity]', '[-Infinity]', '{"mask":{"a":0,"a":1}}'):
            with self.assertRaises(ValueError):
                read_recipe(data)
        self.assertEqual(read_recipe(b"\xef\xbb\xbf[]"), [])

    def test_cross_section_endpoints_and_signed_pair(self):
        edit = editor().apply(op("split", inside="In", outside="Out"))
        lines = []
        result = edit.preview("Body", "In", combine="Out", reference="Size", amount=-.5, contours=lines,
                              section={"origin": [0, 0, .3], "normal": [0, 0, 1]})
        np.testing.assert_array_equal(result["before"], result["after"])
        self.assertEqual(result["metrics"]["maxShift"], 0)
        self.assertEqual(len(lines), 2)
        np.testing.assert_allclose(lines[0], lines[1])
        np.testing.assert_allclose(lines[0][:,:,2], .3)

    def test_full_replacement_reports_inversions(self):
        edit = editor()
        edit.apply(op("replace", indices=[5], deltas=[0, -8, 0]))
        info = edit.preview("Body", "Size")
        self.assertTrue(info["metrics"]["inverted"])
        self.assertGreater(info["metrics"]["joinShift"], 0)

    def test_sparse_replace_create_and_atomic_failures(self):
        edit = editor()
        first = op("replace", indices=[1], deltas=[.5, 0, .7])
        for data in [dict(morph="Typo"), dict(indices=[16]), dict(deltas=[1, 0]), dict(indices=[True]),
                     dict(indices=[1, 1], deltas=[0]*6), dict(indices=[2, 1], deltas=[0]*6),
                     dict(deltas=[0, 0, float("nan")]), dict(deltas=[1e45, 0, 0]), dict(create=True),
                     dict(create=True, morph="size"), dict(create=0)]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                edit.apply([first, {**first, "shape": "Bra", **data}])
            self.assertFalse(edit.changed)
        edit.apply({**first, "morph": "Fresh", "create": True})
        self.assertEqual(edit.get("Body", "Fresh")["indices"], [1])
        old = edit.get("Body", "Fresh")
        old["deltas"][0] = 99
        self.assertEqual(edit.get("Body", "Fresh")["deltas"][0], .5)

    def test_limits_and_failure_rollback(self):
        edit = editor()
        for bad in [op("split", inside="A", outside="Size"), op("gain", amount=True),
                    op("gain", amount=1, mask={"mirror": 1}), op("gain", amount=1, mask={"bad": True}),
                    op("smooth", steps=1, amount=1), op("mix", amount=1, other="Smaller"),
                    op("gain", amount=1, mask={"strokes": [{"radius": 3, "points": [[1, 0, 0]]}]}),
                    op("radial", amount=1), op("gain", amount=1, target="  ")]:
            with self.subTest(operation=bad), self.assertRaises(ValueError):
                edit.apply(bad)
            self.assertFalse(edit.changed)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"example.nif"
            path.write_bytes(b"changed")
            edit._paths[path] = "a"*64
            with self.assertRaisesRegex(ValueError, "Source changed"):
                edit.replay(edit.recipe())

    def test_exact_plane_and_open_cut(self):
        v, f = tube()
        mesh = FieldMesh(v, f)
        for z in (1., .5):
            result = mesh.diagnostics(v, 1.5*v, section={"origin": [0, 0, z], "normal": [0, 0, 2]})
            self.assertEqual([x["length"] for x in result["section"]], [8., 12.])
            self.assertTrue(all(x["closed"] for x in result["section"]))
        open_cut = mesh.section(v, np.zeros(3), np.array([1., 0, 0]), np.inf)
        self.assertAlmostEqual(open_cut["length"], 4.)
        self.assertFalse(open_cut["closed"])
