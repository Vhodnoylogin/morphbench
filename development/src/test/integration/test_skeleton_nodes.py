"""The local node editor must never rewrite capsules, links, names or siblings."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

import common
from morphbench import MorphBench
from morphbench.common.nifpatch import NifPatch


class TestNodeCopies(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bench = MorphBench(common.config(self.root))
        shape = ((0, 0, 0), (0, 0, .1), .03)
        self.file = common.write_skeleton(common.load_pynifly(self.bench.cfg), self.root / "source.nif",
                                          {"A": (12, shape), "B": (8, shape), "Sibling": (1, shape)}, {"B": "A"})
        self.bench.open_skeleton(self.file)
        self.raw = self.file.read_bytes()
        self.index = {r["name"]: r["block"] for r in self.bench.skeleton_pose().report()["nodes"]}
        self.a, self.b = self.index["A"], self.index["B"]
        self.recipe = {"sourceSha256": self.bench.rig.source_sha256,
                       "edits": [{"block": self.a, "translation": [2, 3, 5], "turn": [90, 0, 0], "scale": .5}]}

    def test_patch_moves_the_chain_and_changes_only_the_local_transform(self):
        pose = self.bench.skeleton_plan(self.recipe)
        report = pose.report()
        rows = {r["name"]: r for r in report["nodes"]}
        self.assertTrue(rows["A"]["changed"])
        self.assertEqual(rows["B"]["parent"], self.a)
        self.assertFalse(rows["B"]["changed"])
        np.testing.assert_allclose(rows["B"]["position"], [2, -1, 5])
        self.assertEqual(rows["Sibling"]["original"], rows["Sibling"]["position"])
        self.assertEqual(report["sourceSha256"], self.bench.rig.source_sha256)
        self.assertNotEqual(report["sourceSha256"], report["resultSha256"])
        rows["B"]["position"][0] = 100
        path = pose.save(self.root / "copy.nif")
        self.assertEqual(self.file.read_bytes(), self.raw)
        output = path.read_bytes()
        original = NifPatch(self.file)
        start = original.offsets[self.a]
        start += 16 + struct.unpack_from("<I", self.raw, start + 4)[0] * 4
        self.assertEqual(output[:start], self.raw[:start])
        self.assertEqual(output[start+52:], self.raw[start+52:])
        other = MorphBench(self.bench.cfg)
        other.open_skeleton(path)
        self.assertEqual(other.rig.source_sha256, report["resultSha256"])
        for row in pose.report()["nodes"]:
            np.testing.assert_allclose(other.rig.matrices[row["name"]][:3, 3], row["position"], atol=1e-6)
        with self.assertRaises(FileExistsError):
            pose.save(self.file)
        with self.assertRaises(FileExistsError):
            pose.save(path)
        with self.assertRaises(ValueError):
            pose.save(self.root / "copy.hkx")

    def test_batch_block_identity_and_no_changes_on_failure(self):
        edit = self.recipe["edits"][0]
        other = dict(block=self.b, translation=[1, 2, 3])
        for bad in [edit, None, {}, {"block": self.b}, dict(other, block=True), dict(other, block=-1),
                    dict(other, turn=[0, 0]), dict(other, scale=False), dict(other, typo=1),
                    dict(other, scale=1e-60), dict(other, scale=-1), dict(other, scale=float("inf")),
                    dict(other, translation=[True, 0, 0]), dict(other, translation=[0, 1e300, 1]),
                    dict(other, translation=[0, 0, float("nan")])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.bench.skeleton_pose([edit, bad])
        for recipe in [dict(self.recipe, sourceSha256="0"*64), dict(self.recipe, edits={}), {}, None]:
            with self.assertRaises(ValueError):
                self.bench.skeleton_plan(recipe)
        self.assertEqual(self.bench.skeleton_pose([other, edit]).export(),
                         self.bench.skeleton_pose([edit, other]).export())
        with self.assertRaises(ValueError):
            self.bench.skeleton_pose([{"block": self.a, "turn": [0, 0, 360]}]).export()
        self.assertEqual(self.file.read_bytes(), self.raw)

    def test_layout_sources_and_pending_capsules(self):
        rig = self.bench.rig
        rig.node_locals["B"][0, 3] += 1
        with self.assertRaises(ValueError):
            self.bench.skeleton_plan(self.recipe)
        rig.node_locals["B"][0, 3] -= 1
        self.bench.collider_set("A", 0, {"radius": 2})
        with self.assertRaises(ValueError):
            self.bench.skeleton_plan(self.recipe)
        self.bench.collider_reset()
        pose = self.bench.skeleton_plan(self.recipe)
        self.file.write_bytes(self.raw + b"stale")
        with self.assertRaises(ValueError):
            pose.export()
        with self.assertRaises(ValueError):
            self.bench.skeleton_plan(self.recipe)

    def test_reflected_axes_survive_translation_and_refuse_rotation(self):
        source = NifPatch(self.file)
        start = source.transform_offset(self.a)
        struct.pack_into("<f", source.raw, start + 12, -1.)
        reflected = source.save(self.root / "mirror.nif")
        self.bench.open_skeleton(reflected)
        row = next(row for row in self.bench.skeleton_pose().report()["nodes"] if row["block"] == self.a)
        self.assertFalse(row["canTurn"])
        with self.assertRaises(ValueError):
            self.bench.skeleton_pose([{"block": self.a, "turn": [10, 0, 0]}])
        data = self.bench.skeleton_pose([{"block": self.a, "translation": [1, 2, 3]}]).export()
        self.assertEqual(data[start+12:], source.raw[start+12:])

    def test_http_report_matches_the_streamed_copy(self):
        from urllib.request import urlopen, Request
        from urllib.error import HTTPError
        from morphbench.gui.serve import WebServer
        from morphbench.common.journal import Journal
        server = WebServer(self.bench, port=0, journal=Journal()).start()
        self.addCleanup(server.stop)

        def fetch(suffix, body):
            req = Request(server.url.rstrip("/") + "/api/workspace/nodes" + suffix,
                          data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=5) as response:
                return response.read()
        pose = self.bench.skeleton_plan(self.recipe)
        self.assertEqual(json.loads(fetch("", self.recipe)), pose.report())
        self.assertEqual(fetch("/nif", self.recipe), pose.export())
        with self.assertRaises(HTTPError):
            fetch("/nif", dict(self.recipe, path=str(self.file)))
