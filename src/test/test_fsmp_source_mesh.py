"""Preview source identity survives model selection and workspace replay."""
import json
import os
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import common
from presenters.physics_document import parse_document


XML = '\ufeff<system>\r\n<!-- Retain this comment. -->\r\n<bone name="Tip"><mass>1.00</mass></bone>\r\n</system>\r\n'


class TestFsmpSourceMesh(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bench = common.MorphBench(common.config(self.folder))
        self.document = parse_document("fsmp", XML, source_name="Motion.xml")
        self.mass = self.document["fields"][0]["id"]

    def model(self, folder):
        return common.model(common.grid("Body", 2, 2), name=self.folder / folder / "body.nif")

    def test_open_other_mesh_retains_document_and_edits(self):
        mesh = self.model("world/unused/..")
        mesh.fsmp_bindings = ("meshes/Motion.xml",)
        self.bench.attach(mesh)
        path = os.path.normcase(str(self.folder / "world" / "body.nif"))
        source = {"id": sha256(path.encode("utf-8")).hexdigest(), "name": "body.nif"}
        self.assertEqual(self.bench.physics_state()["nifIdentity"], source)

        self.bench.physics_replace(self.document)
        self.assertNotIn("sourceMesh", self.document)
        self.assertEqual(self.bench.physics_export(), XML)
        self.bench.physics_set(self.mass, 2.75)

        other = self.model("first-person")
        other.fsmp_bindings = ()
        with patch.object(common.BodyModel, "from_nif", return_value=other):
            self.bench.open(other.path, tri="", skeleton="")
        state = self.bench.physics_state()
        self.assertEqual(state["nifIdentity"]["name"], source["name"])
        self.assertNotEqual(state["nifIdentity"]["id"], source["id"])
        self.assertEqual(state["nifFsmpBindings"], [])
        self.assertEqual(state["document"], dict(self.document, sourceMesh=source))
        self.assertEqual(state["edits"], {self.mass: 2.75})
        self.assertEqual(self.bench.physics_export(), XML.replace("1.00", "2.75"))

        self.bench.attach(self.model("world"))
        self.assertEqual(self.bench.physics_state()["nifIdentity"], source)

    def test_config_only_fsmp_and_cbpc_do_not_get_implicit_source(self):
        self.assertIsNone(self.bench.physics_state()["nifIdentity"])
        self.assertNotIn("sourceMesh", self.bench.physics_replace(self.document)["document"])
        self.bench.attach(self.model("world"))
        self.assertNotIn("sourceMesh", self.bench.physics_state()["document"])
        cbpc = parse_document("cbpc", "[Tip]\n0,0,0,1\n")
        self.assertNotIn("sourceMesh", self.bench.physics_replace(cbpc)["document"])

    def test_explicit_source_and_replay_validation(self):
        self.bench.attach(self.model("first-person"))
        source = {"id": "a" * 64, "name": "world.nif"}
        for identity in (source, None):
            with self.subTest(identity=identity):
                actions = [{"method": "physics_replace", "args": [dict(self.document, sourceMesh=identity)]},
                           {"method": "physics_set", "args": [self.mass, 3]}]
                self.bench.workspace_replay(json.loads(json.dumps(actions)))
                state = self.bench.physics_state()
                self.assertEqual(state["document"]["sourceMesh"], identity)
                self.assertEqual(state["edits"], {self.mass: 3})

        invalid = ({"name": "world.nif"}, dict(source, path="world.nif"),
                   dict(source, id=source["id"].upper()), dict(source, id="a" * 63),
                   dict(source, name="../world.nif"), "world.nif")
        for identity in invalid:
            with self.subTest(identity=identity):
                actions = [{"method": "physics_set", "args": [self.mass, 4]},
                           {"method": "physics_replace", "args": [dict(self.document, sourceMesh=identity)]}]
                with self.assertRaises(ValueError):
                    self.bench.workspace_replay(actions)
                self.assertEqual(self.bench.physics_state(), state)
                self.assertEqual(self.bench.physics_export(), XML.replace("1.00", "3"))


if __name__ == "__main__":
    unittest.main()
