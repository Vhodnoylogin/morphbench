# -*- coding: utf-8 -*-
"""Reading morph files: a real file, written by the standard PyNifly module, is read back
by `MorphSet.from_file`.

Catches the disagreement between what the builder wrote and what the workbench saw: a lost
morph, a lost shape, muddled vertex numbers, and an error in the multiplier that would make
every shift thousands of times too large or too small. TRIP keeps the offsets as int16 x a
multiplier, where the multiplier is max|offset| / 32767, so the comparison holds to within one
quantum rather than bit for bit. The set writes the file itself instead of reading a
ready-made one: that way it does not depend on any mesh of the build.
"""
import math
import os
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402

from morphbench import MorphBench, MorphSet  # noqa: E402
from morphbench.analysis import Analyzer  # noqa: E402
from presenters.web import WebPage  # noqa: E402
from test_workspace_integration import run_browser  # noqa: E402

# Skin: six vertices, cover: four. The offsets are given by vertex number so that the expected
# numbers can be seen by eye. The magnitudes differ on purpose: every morph then gets a
# multiplier of its own.
BODY_VERTS = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0),
              (0.0, 1.0, 0.0), (1.0, 1.0, 0.0), (2.0, 1.0, 0.0)]
FUR_VERTS = [(0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (0.0, 1.0, 1.0), (1.0, 1.0, 1.0)]
BODY_MORPHS = {
    "CLAWBelly": {1: (1.0, -2.0, 0.5), 3: (0.25, 0.0, 0.0), 4: (0.0, 0.0, 3.0)},
    "CLAWEars": {0: (0.0, 0.75, 0.0), 5: (-0.5, 0.0, 0.0)},
    "CLAWHuge": {2: (250.0, 0.0, -125.0)},
    "CLAWSmall": {5: (0.01, 0.0, 0.005)},
}
FUR_MORPHS = {"CLAWBelly": {2: (0.0, 0.0, 1.5)}}


def targets(verts, offsets):
    """TripFile.set_morphs takes final vertex coordinates, not offsets: it subtracts the base
    itself and throws out whatever did not move."""
    return [tuple(v[k] + offsets.get(i, (0.0, 0.0, 0.0))[k] for k in range(3))
            for i, v in enumerate(verts)]


def quantum(offsets: dict) -> float:
    """One int16 step in this morph: the largest component of an offset / 32767."""
    top = max(abs(c) for o in offsets.values() for c in o)
    return top / 32767.0


class TestTripRoundTrip(unittest.TestCase):
    """A TRIP written by PyNifly's TripFile is read by MorphSet with no loss past a quantum."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = common.config(self.tmp.name)
        self.TripFile = common.trip_file_class(self.cfg)

        trip = self.TripFile()
        body = {name: targets(BODY_VERTS, offs) for name, offs in BODY_MORPHS.items()}
        # A morph with no shift at all: set_morphs throws it out and it never reaches the file.
        body["Nothing"] = list(BODY_VERTS)
        trip.set_morphs("body", body, BODY_VERTS)
        trip.set_morphs("fur", {name: targets(FUR_VERTS, offs)
                                for name, offs in FUR_MORPHS.items()}, FUR_VERTS)
        # A real displacement still matters below the usual Blender import threshold.
        trip.shapes["body"]["Tiny"] = [[0, (0.00005, 0.0, 0.0)]]
        self.path = Path(self.tmp.name) / "claws.tri"
        trip.write(str(self.path))
        self.ms = MorphSet.from_file(self.path, self.cfg)

    def test_kind_shapes_and_names(self):
        """The kind of the file, the names of the shapes and of the sliders. `Nothing` is
        absent because the writer dropped it (set_morphs throws out morphs with no offsets),
        and the workbench must not invent it."""
        self.assertEqual(self.ms.kind, "TRIP")
        self.assertEqual(self.ms.shape_names(), ["body", "fur"])
        self.assertEqual(self.ms.names(), sorted(list(BODY_MORPHS) + ["Tiny"]))
        self.assertNotIn("Nothing", self.ms.names())
        self.assertEqual(sorted(self.ms.for_morph("CLAWBelly")), ["body", "fur"])

    def test_indices_and_counts(self):
        """The numbers of the moved vertices and how many there are - exactly as written."""
        for name, offs in BODY_MORPHS.items():
            m = self.ms.get("body", name)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.vertex_count, len(offs), name)
            self.assertEqual(sorted(m.indices.tolist()), sorted(offs), name)
        fur = self.ms.get("fur", "CLAWBelly")
        self.assertEqual(fur.indices.tolist(), [2])

    def test_offsets_within_one_quantum(self):
        """Every component of an offset differs from the written one by no more than one
        quantum of its own morph. An error in the multiplier would show as a disagreement
        thousands of times over."""
        for shape, table, morphs in (("body", BODY_VERTS, BODY_MORPHS),
                                     ("fur", FUR_VERTS, FUR_MORPHS)):
            for name, offs in morphs.items():
                m = self.ms.get(shape, name)
                tol = quantum(offs) * 1.001 + 1e-7
                for idx, vec in zip(m.indices.tolist(), m.offsets):
                    got = np.asarray(vec, dtype=np.float64)
                    want = np.asarray(offs[idx], dtype=np.float64)
                    self.assertTrue(np.all(np.abs(got - want) <= tol),
                                    "%s/%s vertex %d: read %s, written %s, quantum %g"
                                    % (shape, name, idx, got, want, tol))

    def test_max_and_mean_shift(self):
        """The largest and the mean shift match the ones counted by hand, to within a quantum
        along three axes (sqrt(3) x the quantum)."""
        for name, offs in BODY_MORPHS.items():
            m = self.ms.get("body", name)
            lengths = [math.sqrt(sum(c * c for c in o)) for o in offs.values()]
            tol = math.sqrt(3.0) * quantum(offs) + 1e-6
            self.assertAlmostEqual(m.max_shift, max(lengths), delta=tol, msg=name)
            self.assertAlmostEqual(m.mean_shift, sum(lengths) / len(lengths), delta=tol, msg=name)

    def test_matches_raw_tripfile(self):
        """Match PyNifly above its per-component Blender import threshold."""
        raw = self.TripFile.from_filepath(str(self.path)).shapes
        self.assertEqual(sorted(raw), self.ms.shape_names())
        for shape, morphs in raw.items():
            self.assertEqual(sorted(morphs), sorted(self.ms.by_shape[shape]))
            for name, pairs in morphs.items():
                m = self.ms.get(shape, name)
                if name == "Tiny":
                    self.assertAlmostEqual(m.offsets[0, 0], .00005, delta=1e-8)
                    continue
                self.assertEqual(m.indices.tolist(), [p[0] for p in pairs], "%s/%s" % (shape, name))
                want = np.array([p[1] for p in pairs], dtype=np.float64).reshape(-1, 3)
                self.assertTrue(np.allclose(m.offsets, want, atol=1e-5), "%s/%s" % (shape, name))

    def test_empty_morph_from_file(self):
        """A morph that is in the file and moves no vertices reads as empty and lands in the
        list of empty ones - the very silent breakage the analysis is there for."""
        self.path.write_bytes(b"PIRT\x01\x00\x04body\x01\x00\x04Zero" + bytes(6))
        ms = MorphSet.from_file(self.path, self.cfg)
        self.assertTrue(ms.get("body", "Zero").is_empty)
        self.assertEqual([m.name for m in ms.empty()], ["Zero"])
        listed = [(s.shape, s.morph) for s in Analyzer(common.model(), ms).empty_morphs()]
        self.assertEqual(listed, [("body", "Zero")])

    def test_utf8_bodyslide_and_legacy_single_byte_names(self):
        def key(value, encoding="utf-8"):
            raw = value.encode(encoding)
            return bytes([len(raw)]) + raw

        prefix = b"PIRT\1\0" + key("Тело") + b"\2\0"
        legacy = key("Ärmel", "iso-8859-15") + bytes(6)
        self.path.write_bytes(prefix + key("MB_Правка_Руки") + bytes(6) + legacy)
        fields = MorphSet.from_file(self.path, self.cfg)
        self.assertEqual(set(fields.by_shape["Тело"]), {"MB_Правка_Руки", "Ärmel"})
        self.path.write_bytes(prefix + key("Ärmel") + bytes(6) + legacy)
        with self.assertRaises(ValueError):
            MorphSet.from_file(self.path, self.cfg)

    def test_subthreshold_xyz_and_separate_uv_tail(self):
        from struct import pack
        fields = b"\x01\x00\x04body\x01\x00\x03Arm"
        xyz = pack("<fHHhhhHhhh", .000002, 2, 4, -1, 2, 3, 8, 0, 0, 0)
        uv = b"\x01\x00\x04body\x01\x00\x02UV" + pack("<fHHhh", .001, 1, 2, 3, 4)
        for signature in (b"PIRT", b"\0IRT"):
            payload = signature + fields + xyz + uv
            self.path.write_bytes(payload)
            ms = MorphSet.from_file(self.path, self.cfg)
            self.assertEqual(ms.names(), ["Arm"])
            self.assertEqual(ms.get("body", "Arm").indices.tolist(), [4])
            np.testing.assert_allclose(ms.get("body", "Arm").offsets, [[-2e-6, 4e-6, 6e-6]], atol=1e-12)
            self.assertEqual(self.path.read_bytes(), payload)
        self.path.write_bytes(b"PIRT" + fields + pack("<fH", float("nan"), 0))
        with self.assertRaises(ValueError):
            MorphSet.from_file(self.path, self.cfg)

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            MorphSet.from_file(Path(self.tmp.name) / "no-such.tri", self.cfg)

    def test_missing_final_whole_record_is_not_accepted_as_an_empty_morph(self):
        self.path.write_bytes(self.path.read_bytes()[:-8])
        with self.assertRaisesRegex(ValueError, "morph file is incomplete or invalid"):
            MorphSet.from_file(self.path, self.cfg)


class TestFrtriRoundTrip(unittest.TestCase):
    """A face FRTRI written by PyNifly's TriFile is read as offsets against the base.

    TriFile hands the morphs over as ABSOLUTE vertex coordinates and puts the base itself under
    the name Basis. The workbench has to subtract the base and not count Basis as a slider -
    otherwise every morph of the face "moves" every vertex by the size of its coordinates.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = common.config(self.tmp.name)
        TriFile = common.tri_file_class(self.cfg)
        self.verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 1.0, 0.0)]
        self.shift = (0.0, 0.0, 0.5)
        moved = [tuple(v[k] + (self.shift[k] if i in (1, 3) else 0.0) for k in range(3))
                 for i, v in enumerate(self.verts)]
        tri = TriFile()
        tri.vertices = list(self.verts)
        tri.faces = [(0, 1, 2), (1, 3, 2)]
        tri.uv_pos = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)]
        tri.morphs = {"Smile": moved}
        self.path = Path(self.tmp.name) / "face.tri"
        try:
            tri.write(str(self.path))
        except Exception as e:  # noqa: BLE001
            raise unittest.SkipTest("TriFile.write from PyNifly did not write the file: %s" % e)
        # Make sure PyNifly reads its own file back; otherwise there is nothing to check.
        back = TriFile.from_filepath(str(self.path))
        if back is None or "Smile" not in back.morphs:
            raise unittest.SkipTest("TriFile.from_filepath did not read back its own file")
        self.ms = MorphSet.from_file(self.path, self.cfg)

    def test_kind_and_shape_name(self):
        """The kind is FRTRI, and the shape is named after the file."""
        self.assertEqual(self.ms.kind, "FRTRI")
        self.assertEqual(self.ms.shape_names(), ["face"])

    def test_basis_is_not_a_morph(self):
        """The base of the face is not a slider. If it made the list, the reader took the
        absolute coordinates of TriFile for offsets."""
        self.assertEqual(self.ms.names(), ["Smile"])

    def test_offsets_relative_to_base(self):
        """Smile moves vertices 1 and 3 by (0, 0, 0.5) to within a quantum and leaves the rest
        alone. Absolute coordinates taken for offsets would move vertex 3 by (1, 1, 0.5) too."""
        m = self.ms.get("face", "Smile")
        self.assertIsNotNone(m)
        self.assertEqual(sorted(m.indices.tolist()), [1, 3])
        tol = 0.5 / 32767.0 * 1.001 + 1e-6
        for vec in m.offsets:
            self.assertTrue(np.all(np.abs(np.asarray(vec, np.float64) - self.shift) <= tol),
                            "read %s, expected %s" % (vec, self.shift))

    def test_partial_morphs_are_not_lost_or_overwrite_full_names(self):
        from unittest import mock
        from types import SimpleNamespace
        moved = list(self.verts)
        moved[1] = tuple(self.verts[1][k] + self.shift[k] for k in range(3))
        # The library has already expanded partial morphs to absolute vertex clouds.
        raw = SimpleNamespace(vertices=self.verts, morphs={"Smile": self.verts,
                                                          "Smile (mod)": self.verts},
                              modmorphs={"Smile": moved, "Blink": moved})
        reader = SimpleNamespace(TriFile=SimpleNamespace(from_file=lambda _: raw))
        with mock.patch("morphbench.morphs._module", return_value=reader):
            result = MorphSet.from_file(self.path, self.cfg)
        self.assertEqual(result.names(), ["Blink", "Smile", "Smile (mod)", "Smile (mod) (mod)"])
        self.assertTrue(result.get("face", "Smile").is_empty)
        self.assertTrue(result.get("face", "Smile (mod)").is_empty)
        self.assertEqual(result.get("face", "Smile (mod) (mod)").indices.tolist(), [1])
        self.assertTrue(np.allclose(result.get("face", "Blink").offsets, [self.shift]))

    def test_topology_binds_a_renamed_face_but_ambiguous_shapes_remain_unbound(self):
        pynifly = common.load_pynifly(self.cfg)
        shape = {"verts": self.verts, "tris": [(2, 3, 1), (2, 1, 0)],
                 "normals": [(0, 0, 1)] * 4,
                 "uvs": [(0, 0), (1, 0), (0, 1), (1, 1)]}
        bench = MorphBench(self.cfg)
        path = common.write_nif(pynifly, self.path.with_suffix(".nif"), {"Head Mesh": shape})
        self.assertEqual(bench.open(path)["morphs"], 1)
        self.assertEqual(bench.morph_deltas("Head Mesh", "Smile")["indices"].tolist(), [1, 3])

        ambiguous = common.write_nif(pynifly, self.path.with_name("twins.nif"),
                                     {"Head Mesh": shape, "Other Mesh": shape})
        self.assertEqual(bench.open(ambiguous, self.path)["morphs"], 0)
        self.assertIsNone(bench.morph_deltas("Head Mesh", "Smile"))

        named = common.write_nif(pynifly, self.path.with_name("named.nif"),
                                 {"face": shape, "Other Mesh": shape})
        self.assertEqual(bench.open(named, self.path)["morphs"], 1)
        self.assertEqual(bench.morph_deltas("face", "Smile")["indices"].tolist(), [1, 3])
        self.assertIsNone(bench.morph_deltas("Other Mesh", "Smile"))

    def test_truncated_frtri_has_a_file_error(self):
        self.path.write_bytes(self.path.read_bytes()[:8])
        with self.assertRaisesRegex(ValueError, "morph file is incomplete or invalid"):
            MorphSet.from_file(self.path, self.cfg)


class TestDeclaredBodyTri(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cfg = common.config(self.root)
        self.pynifly = common.load_pynifly(self.cfg)
        self.trip_file = common.trip_file_class(self.cfg)
        self.verts = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
        self.nif = self.root / "meshes" / "armor" / "model_1.nif"
        self.actual = self.root / "meshes" / "actors" / "different.tri"
        self.decoy = self.nif.with_name("model.tri")
        self.nif.parent.mkdir(parents=True)
        self.actual.parent.mkdir(parents=True)
        self.write_tri(self.actual, 2.)
        self.write_tri(self.decoy, -3.)
        self.bench = MorphBench(self.cfg)

    def write_tri(self, path, shift):
        trip = self.trip_file()
        trip.set_morphs("body", {"Scale": targets(self.verts, {0: (0., 0., shift)})}, self.verts)
        trip.write(str(path))

    def write_mesh(self, *declarations, key="BODYTRI"):
        nif = self.pynifly.NifFile()
        nif.initialize("SKYRIMSE", str(self.nif))
        shape = nif.createShapeFromData("body", self.verts, [(0, 1, 2)],
                                        [(0., 0.), (1., 0.), (0., 1.)], [(0., 0., 1.)] * 3)
        for parent, path in zip((shape, nif.rootNode), declarations):
            self.pynifly.NiStringExtraData.New(nif, key, path, parent=parent)
        nif.save()

    def test_catalog_and_direct_open_choose_the_declared_file_over_a_sibling(self):
        self.write_mesh(r"actors\different.tri", "ACTORS/different.tri")
        row, = self.bench.catalog(self.root)
        self.assertEqual((Path(row["tri"]), row["kind"]), (self.actual, "TRIP"))
        summary = self.bench.open_entry("meshes/armor/model_1.nif", self.root)
        self.assertEqual(Path(summary["tri"]), self.actual)
        binding = self.bench.morph_binding()
        self.assertEqual(binding, {
            "status": "bodytri", "bodyTri": ["ACTORS/different.tri", r"actors\different.tri"],
            "nifSha256": sha256(self.nif.read_bytes()).hexdigest(),
            "triSha256": sha256(self.actual.read_bytes()).hexdigest(),
        })
        self.bench.set_slider("Scale", 0.5)
        self.assertAlmostEqual(self.bench.deformed("body")[0, 2], 1.)
        self.bench.open(self.nif)
        self.assertEqual(self.bench.morph_binding(), binding)
        self.bench.open(self.nif, self.decoy)
        self.assertEqual(self.bench.morph_binding()["status"], "explicit")
        self.bench.set_slider("Scale", 0.5)
        self.assertAlmostEqual(self.bench.deformed("body")[0, 2], -1.5)

    def test_default_catalog_finds_a_declaration_with_no_sibling_tri(self):
        self.write_mesh(r"actors\different.tri")
        self.decoy.unlink()
        row, = self.bench.catalog(self.nif.parent)
        self.assertEqual((row["name"], Path(row["tri"]), row["kind"]),
                         (self.nif.name, self.actual, "TRIP"))
        summary = self.bench.open_entry(row["name"], self.nif.parent)
        self.assertEqual(Path(summary["tri"]), self.actual)
        self.assertEqual(summary["morphs"], 1)

    def test_unrelated_string_containing_the_key_keeps_sibling_matching(self):
        self.write_mesh(r"actors\different.tri", key="NOT_BODYTRI")
        row, = self.bench.catalog(self.root)
        self.assertEqual(Path(row["tri"]), self.decoy)

    def test_unresolvable_or_unsafe_declared_file_does_not_open_the_decoy(self):
        for declarations, status in (((r"actors\missing.tri",), "missing"),
                                     ((r"..\actors\different.tri",), "invalid"),
                                     ((r"D:\actors\different.tri",), "invalid"),
                                     ((r"actors\different.tri", r"armor\model.tri"), "ambiguous")):
            with self.subTest(declarations=declarations):
                self.write_mesh(*declarations)
                self.assertEqual(self.bench.catalog(self.root, rescan=True), [])
                row, = self.bench.catalog(self.root, with_morphs=False, rescan=True)
                self.assertEqual((row["tri"], row["kind"]), (None, None))
                summary = self.bench.open(self.nif)
                self.assertIsNone(summary["tri"])
                self.assertEqual(self.bench.morph_binding()["status"], status)
                self.assertEqual(summary["morphs"], 0)

    def test_detached_sibling_is_kept_for_inspection_and_not_marked_as_bound(self):
        self.write_mesh(r"actors\different.tri")
        loose_nif = self.root / self.nif.name
        loose_tri = self.root / self.decoy.name
        loose_nif.write_bytes(self.nif.read_bytes())
        loose_tri.write_bytes(self.decoy.read_bytes())
        summary = self.bench.open(loose_nif)
        self.assertEqual(self.bench.morph_binding()["status"], "detached")
        self.assertEqual(Path(summary["tri"]), loose_tri)

    def test_browser_replay_command_keeps_small_nonzero_coefficient(self):
        self.write_mesh(r"actors\different.tri")
        self.bench.open(self.nif)
        result = run_browser(self, self.root, WebPage(self.bench).payload(), """
const bench = new BenchMirror(DATA);
bench.set_slider('Scale', 0.0004);
eval(require('fs').readFileSync(input.panelScript, 'utf8') +
  '\\n;input.command=Panel.prototype.buildCommand.call({bench},null);');
console.log(JSON.stringify({command:input.command, slider:bench.sliders().Scale}));
""", panelScript=str(common.script("panel.js")))
        self.assertIn("--slider Scale=0.0004", result["command"])
        self.assertEqual(result["slider"], 0.0004)


if __name__ == "__main__":
    common.main()
