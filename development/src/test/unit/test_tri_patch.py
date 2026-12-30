"""Byte-level controls for editing built TRI files without rebuilding adjacent fields."""
import hashlib
from pathlib import Path
from struct import pack
import tempfile
import unittest

import numpy as np

import common
from morphbench.morphs import MorphSet
from morphbench.morphs.fields import FieldEditor


def string(value):
    blob = value.encode()
    return bytes([len(blob)]) + blob


def record(key, rows, scale=.125):
    return string(key) + pack("<fH", scale, len(rows)) + b"".join(pack("<H3h", *v) for v in rows)


START = b"PIRT\1\0" + string("body") + pack("<H", 2)
ROWS = [(9, -1, 2, 30), (4, 1, 0, 0), (1, 0, 0, 0)]
UV = pack("<H", 1) + string("body") + pack("<H", 1) + string("Size") + pack("<fHHhh", .2, 1, 0, 44, -8)
END = record("Малый", [(2, 1, 0, 0)], 1e-8) + UV
ORIGINAL = START + record("Size", ROWS) + END


def change(rows):
    return dict(op="replace", shape="body", morph="Size", indices=[i for i, *_ in rows],
                deltas=[v for _, *xyz in rows for v in xyz])


class TestTriPatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.model = common.sample_model()
        self.model.path = folder / "body.nif"
        self.model.path.write_bytes(b"fixture")
        self.model.source_sha256 = hashlib.sha256(b"fixture").hexdigest()
        self.source = folder / "body.tri"
        self.target = folder / "copy.tri"

    def editor(self, source=ORIGINAL):
        self.source.write_bytes(source)
        tri = MorphSet.from_file(self.source, common.config(self.source.parent), model=self.model)
        return FieldEditor.built(self.model, tri)

    def test_edited_integer_only_with_unsorted_rows_explicit_zero_and_uv(self):
        edit = self.editor().apply(change([(4, .125, 0, 0), (9, -.125, .25, -3.75)]))
        report = edit.export_tri(self.target)
        self.assertEqual(self.source.read_bytes(), ORIGINAL)
        expected = START + record("Size", [(9, -1, 2, -30), *ROWS[1:]]) + END
        self.assertEqual(self.target.read_bytes(), expected)
        self.assertEqual(report["sha256"], hashlib.sha256(expected).hexdigest())
        self.assertEqual(report["maxEncodingError"], 0)
        for path in (self.target, self.source):
            with self.assertRaises(FileExistsError):
                edit.export_tri(path)

    def test_patch_uses_current_values_and_preserves_every_other_word(self):
        row = dict(change([(4, .25, 0, 0)]), op="patch")
        edit = self.editor().apply(row).apply(row)
        expected = START + record("Size", [ROWS[0], (4, 2, 0, 0), ROWS[-1]]) + END
        self.assertEqual(edit.tri_patch()[0], expected)
        edit.apply(dict(change([(1, -.125, .25, 0), (9, 0, 0, 0)]), op="patch"))
        result = START + record("Size", [(9, 0, 0, 0), (4, 2, 0, 0), (1, -1, 2, 0)]) + END
        self.assertEqual(self.editor().replay(edit.recipe()).tri_patch()[0], result)
        self.assertEqual(self.source.read_bytes(), ORIGINAL)
        invalid = self.target.with_suffix(".nif")
        with self.assertRaises(ValueError):
            edit.export_tri(invalid)
        self.assertFalse(invalid.exists())

    def test_patch_rejects_empty_missing_ambiguous_and_rolls_back_batch(self):
        row = dict(change([(4, .25, 0, 0)]), op="patch")
        edit = self.editor()
        for data in [dict(indices=[], deltas=[]), dict(morph="missing"), dict(create=False),
                     dict(mask={}), dict(indices=[-1]), dict(indices=[99]),
                     dict(indices=[True]), dict(indices=[4, 4], deltas=[1]*6),
                     dict(deltas=[0, 0, float("nan")]), dict(deltas=[1e50, 0, 0]),
                     dict(deltas=[1e-50, 0, 0]), dict(deltas=[10**400, 0, 0])]:
            with self.subTest(change=data), self.assertRaises(ValueError):
                edit.apply([row, {**row, **data}])
            self.assertFalse(edit.changed)
            self.assertFalse(edit.undo())

    def test_add_one_row_without_rewriting_any_other_record(self):
        edit = self.editor().apply(change([(3, .128, 0, 0), (4, .125, 0, 0), (9, -.125, .25, 3.75)]))
        data, info = edit.tri_patch()
        self.assertEqual(data, START + record("Size", [*ROWS, (3, 1, 0, 0)]) + END)
        self.assertAlmostEqual(info['maxEncodingError'], .003)
        edit.undo()
        with self.assertRaises(ValueError):
            edit.tri_patch()
        edit.redo()
        self.assertEqual(edit.tri_patch()[0], data)

    def test_very_small_value_and_second_field_share_one_export(self):
        tiny = dict(op="gain", shape="body", morph="Малый", amount=-2, mask={"protect": "none"})
        data, info = self.editor().apply([change([]), tiny]).tri_patch()
        self.assertEqual(info["fields"], 2)
        self.assertEqual(data, START + record("Size", [(i, 0, 0, 0) for i, *_ in ROWS])
                         + record("Малый", [(2, -1, 0, 0)], 1e-8) + UV)

    def test_unrepresentable_no_op_alias_and_stale_have_no_output(self):
        for op in (change([(4, .00001, 0, 0)]), change([(4, 1e6, 0, 0)]),
                   change([(4, .13, 0, 0), (9, -.125, .25, 3.75)]),
                   {**change([(4, 2, 0, 0)]), "morph": "New", "create": True}):
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.editor().apply(op).export_tri(self.target)
        edit = self.editor().apply(change([]))
        self.source.write_bytes(ORIGINAL + b"stale")
        with self.assertRaises(ValueError):
            edit.export_tri(self.target)
        self.assertFalse(self.target.exists())

    def test_invalid_original_cannot_be_patched(self):
        for rows in ([*ROWS, ROWS[-1]], [*ROWS, (80, 0, 0, 0)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.editor(START + record("Size", rows) + END).apply(change([])).tri_patch()

    def test_face_preserves_basis_faces_uv_and_unselected_morphs(self):
        shape = self.model.shapes["body"]
        n, f = len(shape.verts), len(shape.tris)
        header = pack("<8s14I", b"FRTRI003", n, f, 0, 0, 0, n, 1, 2, *([0] * 6))
        base = shape.verts.astype("<f4") + 1024
        faces = shape.tris.astype("<i4").tobytes()
        head = header + base.tobytes() + faces + bytes(8 * n) + faces
        rows = np.zeros((n, 3), dtype="<i2")
        rows[0] = (1, 2, -3)
        head += pack("<I5sf", 5, b"Size\0", 1e-6)
        tail = pack("<I5sf", 5, b"Wide\0", .125) + rows.tobytes()
        editor = self.editor(head + rows.tobytes() + tail)
        self.assertEqual(editor.get("body", "Size")["indices"], [0])
        editor.apply(change([(0, 1e-6, -2e-6, -3e-6)]))
        rows[0, 1] = -2
        self.assertEqual(editor.tri_patch()[0], head + rows.tobytes() + tail)
