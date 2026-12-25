"""CBPC Float32 endpoints after editing and reopening the source text."""
import json
import shutil
import struct
import subprocess
import unittest

import common
from morphbench.physics_workspace import PhysicsWorkspace
from presenters.physics_document import parse_document


IDENTITY = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
SOURCE = "# Retain formatting\r\n[A]\r\n 12,0.1,-2,12 | 2.50,0.9,1.2,2.500 # tip\r\n"
SAVED = SOURCE.replace("2.50,0.9,1.2,2.500", "0.1,0.9,1.2,0.1")
# Independently evaluated with strtof and the published CBPC offset and radius
# expressions in MSVC x64. These fixtures agree in /fp:precise and /fp:fast.
EXPECTED = {
    0: ("41400000", "3dcccccd", "c0000000", "41400000"),
    37.5: ("40f13334", "3ecccccc", "bf4ccccc", "40f13334"),
    100: ("3dcccd00", "3f666666", "3f99999a", "3dcccccd"),
}


def contact(owner, weight):
    preview = owner.envelopes({"A": IDENTITY}, weight=weight)
    record, = preview["records"]
    return record, preview["lines"]


class TestCBPCInterpolation(unittest.TestCase):
    def test_adjacent_edges_keep_detached_endpoints_in_both_previews(self):
        owner = PhysicsWorkspace(parse_document("cbpc", SOURCE))
        _, lines = contact(owner, 50)
        self.assertEqual(lines[0]["b"], lines[1]["a"])
        lines[0]["b"][0] += 1
        self.assertNotEqual(lines[0]["b"], lines[1]["a"])
        self.assertEqual(contact(owner, 50)[1][0]["b"], lines[1]["a"])

    def assert_provider_endpoints(self, record, weight):
        self.assertEqual(record["status"], "resolved")
        expected = EXPECTED[weight]
        self.assertEqual(tuple(struct.pack(">f", value).hex() for value in record["local_endpoints"][0]), expected)
        self.assertEqual(record["world_endpoints"], record["local_endpoints"])

    def test_edited_source_preserves_float32_interpolation_after_reopen(self):
        document = parse_document("cbpc", SOURCE)
        owner = PhysicsWorkspace(document)
        keys = document["records"][0]["geometry"]["high"][0]
        owner.set(keys[0], 0.1)
        owner.set(keys[3], 0.1)
        self.assertEqual(owner.export_text(), SAVED)
        reopened = PhysicsWorkspace(parse_document("cbpc", owner.export_text()))
        for weight in EXPECTED:
            with self.subTest(weight=weight):
                record, lines = contact(owner, weight)
                self.assertTrue(lines)
                self.assert_provider_endpoints(record, weight)
                self.assertEqual((record, lines), contact(reopened, weight))

    def test_overflowing_provider_offset_is_withheld_and_repairable(self):
        source = "[A]\n-3.4e38,0,0,1 | 3.4e38,0,0,2\n"
        owner = PhysicsWorkspace(parse_document("cbpc", source))
        for weight in EXPECTED:
            with self.subTest(weight=weight):
                record, lines = contact(owner, weight)
                self.assertEqual(record["status"], "invalid_geometry")
                self.assertIsNone(record["local_endpoints"])
                self.assertIsNone(record["world_endpoints"])
                self.assertFalse(lines)
        self.assertEqual(owner.export_text(), source)
        owner.set(record["geometry"]["low"][0][0], 1)
        owner.set(record["geometry"]["high"][0][0], 2)
        self.assertEqual(contact(owner, 50)[0]["local_endpoints"], [[1.5, 0, 0, 1.5]])

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_browser_uses_same_saved_text_float32_endpoints_and_overflow_guard(self):
        document = parse_document("cbpc", SOURCE)
        invalid = parse_document("cbpc", "[A]\n-3.4e38,0,0,1 | 3.4e38,0,0,2\n")
        script = r"""
const fs = require('fs');
const input = fs.readFileSync(0, 'utf8');
eval(fs.readFileSync(process.argv[1], 'utf8') + `
  const { document, invalid, weights, frames } = JSON.parse(input);
  const owner = new PhysicsWorkspaceMirror(document);
  const keys = document.records[0].geometry.high[0];
  owner.set(keys[0], 0.1);
  owner.set(keys[3], 0.1);
  const lines = owner.envelopes(frames).lines;
  if (lines[0].b === lines[1].a || JSON.stringify(lines[0].b) !== JSON.stringify(lines[1].a)) throw Error("edge");
  const projections = weights.map(weight => owner.envelopes(frames, { weight }).records[0]);
  const bad = new PhysicsWorkspaceMirror(invalid).envelopes(frames, { weight: 50 });
  console.log(JSON.stringify([owner.export_text(), projections, bad.records[0].status, bad.lines]));
`);
"""
        run = subprocess.run(["node", "-e", script, str(common.script("physics_workspace.js"))],
                             input=json.dumps({"document": document, "invalid": invalid,
                                               "weights": list(EXPECTED), "frames": {"A": IDENTITY}}),
                             check=True, capture_output=True, encoding="utf-8")
        saved, projections, invalid_status, invalid_lines = json.loads(run.stdout)
        self.assertEqual(saved, SAVED)
        self.assertEqual(invalid_status, "invalid_geometry")
        self.assertFalse(invalid_lines)
        for weight, record in zip(EXPECTED, projections, strict=True):
            self.assert_provider_endpoints(record, weight)


if __name__ == "__main__":
    unittest.main()
