"""Exercise the same local route as the two synchronised canvases."""
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np

import common
from morphbench.common.journal import Journal
from morphbench.gui.serve import WebServer


class TestFieldWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        model = common.model(common.grid("Body", 3, 3))
        fields = common.morph_set(common.morph("Width", "Body", [4], [1, 0, 0]))
        for obj in (model, fields):
            obj.path = self.root / obj.path
            obj.path.write_bytes(obj.path.name.encode())
            obj.source_sha256 = sha256(obj.path.read_bytes()).hexdigest()
        self.bench = common.bench(tmp.name, model, fields)
        self.server = WebServer(self.bench, root=tmp.name, host="127.0.0.1", port=0, journal=Journal()).start()
        self.addCleanup(self.server.stop)
        self.load = dict(op="built", source=self.bench.morph_source())
        self.ws = self.post(self.load)
        self.preview = dict(op="preview", id=self.ws["id"], recipe=self.ws["recipe"],
                            shape="Body", morph="Width", amount=-.5, mask={}, weight=None)

    def post(self, data, **headers):
        request = Request(self.server.url.rstrip("/") + "/api/fields", json.dumps(data).encode(),
                          headers={"Content-Type": "application/json", **headers})
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as err:
            err.close()
            raise
        with response:
            return json.load(response)

    def test_broken_second_weight_leaves_main_model_available(self):
        path = self.root / "body_1.nif"
        self.bench.model.path.rename(path)
        self.bench.model.path = path
        with patch("morphbench.gui.field_workspace._other_weight", side_effect=ValueError("bad companion")):
            first = self.post(self.load)
        self.assertEqual(first["weights"], [100])
        self.assertEqual(first["warning"], "bad companion")
        response = self.post(dict(self.preview, id=first["id"], recipe=first["recipe"], weight=100))
        self.assertEqual(response["shapes"][0]["metrics"]["maxShift"], 0)

    def test_tri_response_is_bound_to_the_loaded_source(self):
        from struct import pack
        fields = self.bench.morph_set
        prefix = b"PIRT\1\0\4Body\1\0\5Width" + pack("<fHH", .25, 1, 4)
        fields.path.write_bytes(prefix + pack("<3h", 4, 0, 0))
        fields.source_sha256 = sha256(fields.path.read_bytes()).hexdigest()
        ws = self.post(dict(self.load, source=self.bench.morph_source()))
        recipe = ws["recipe"]
        recipe["operations"] = [dict(op="gain", shape="Body", morph="Width", amount=-.5, mask={"protect":"none"})]
        request = dict(op="tri", id=ws["id"], recipe=recipe)
        self.assertEqual(b64decode(self.post(request)["file"]), prefix + pack("<3h", 2, 0, 0))
        fields.path.write_bytes(b"changed")
        with self.assertRaises(HTTPError):
            self.post(request)

    def test_cached_preview_cannot_mask_a_changed_index_type(self):
        edit = dict(op="patch", shape="Body", morph="Width", indices=[1], deltas=[1, 2, 3])
        self.preview["recipe"]["operations"] = [edit]
        accepted = self.post(self.preview)
        for index in (True, 1.0):
            edit["indices"] = [index]
            with self.assertRaises(HTTPError):
                self.post(self.preview)
        edit["indices"] = [1]
        self.assertEqual(accepted, self.post(self.preview))

    def test_comparison_and_isolation(self):
        actions = self.preview["recipe"]["operations"]
        actions.append(dict(op="gain", shape="Body", morph="Width", amount=-.5))
        part = self.post(self.preview)["shapes"][0]
        xy = lambda side: np.frombuffer(b64decode(part[side]), "<f4").reshape(-1, 3)
        np.testing.assert_array_equal((xy("after") - xy("before"))[4], [.25, 0, 0])
        self.assertEqual(part["metrics"]["maxShift"], .25)
        self.assertEqual(self.bench.morph_deltas("Body", "Width")["offsets"][0][0], 1)
        self.assertEqual(self.post(self.load)["recipe"]["operations"], [])
        actions.clear()
        actions.append(dict(op="split", shape="Body", morph="Width", inside="L", outside="R"))
        part = self.post(dict(self.preview, morph="L", combine="R", reference="Width"))["shapes"][0]
        self.assertEqual(part["before"], part["after"])

    def test_refuse_untrusted_stale_and_cross_basis_edits(self):
        with self.assertRaises(HTTPError) as exc:
            self.post(self.load, Origin="https://example.org")
        self.assertEqual(exc.exception.code, 403)
        for bad in [dict(self.load, source={}), dict(self.preview, weight=0),
                    dict(op="package", id=self.ws["id"], recipe=self.preview["recipe"], title="Example"),
                    dict(self.preview, recipe=dict(self.preview["recipe"], basis="bodySlideSource")),
                    dict(self.preview, recipe=dict(self.preview["recipe"], version=True))]:
            with self.assertRaises(HTTPError):
                self.post(bad)
        self.bench.model.path.write_bytes(b"changed")
        with self.assertRaises(HTTPError):
            self.post(self.load)
        self.post(dict(op="close", id=self.ws["id"]))
        with self.assertRaises(HTTPError):
            self.post(self.preview)
