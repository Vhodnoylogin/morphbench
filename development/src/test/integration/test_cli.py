# -*- coding: utf-8 -*-
"""The command line: the same answers the facade gives, only as text or as JSON.

mb.py builds a MorphBench() with the settings that lie next to the program; here it is
swapped for a factory with settings in a temporary folder, so that the real
morphbench.json is never touched. Catches: --json that gives no JSON; a catalog command
that did not take the root; --zoom-at and --light-* keys that never reached the view
state; a frame that was not written to disk. The frame on a real NIF is drawn only when
PyNifly is there - without it the test is skipped.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common  # noqa: E402
from test_catalog import ALL_MESHES, WITH_MORPHS, make_tree, mo2  # noqa: E402

import mb  # noqa: E402 - common put the program root on sys.path
from morphbench import MorphBench  # noqa: E402


def run(argv, cfg) -> str:
    """mb.main with the settings cfg instead of the file next to the program; output
    as a string."""
    out = io.StringIO()
    with mock.patch.object(mb, "MorphBench", lambda: MorphBench(cfg)):
        with contextlib.redirect_stdout(out):
            code = mb.main(list(argv))
    if code != 0:
        raise AssertionError("mb %s returned code %r" % (" ".join(argv), code))
    return out.getvalue()


class TestSliderArguments(unittest.TestCase):
    def test_fresh_names_use_one_batch_and_preserve_the_cli_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = common.bench(tmp, common.sample_model(), common.sample_morphs())
            with mock.patch.object(bench, "set_sliders", wraps=bench.set_sliders) as apply:
                mb._sliders(bench, [" Tip = -1.5e-1 ", "Wide=0", "Up=.5"])
                apply.assert_called_once_with({"Tip": -.15, "Wide": 0, "Up": .5})
            self.assertEqual(list(bench.sliders().items()), [("Tip", -.15), ("Up", .5)])

    def test_order_diagnostics_and_partial_success_match_individual_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = common.bench(tmp, common.sample_model(), common.sample_morphs())
            for args in (["Up=1", "Tip=1", "Up=0", "Up=.5"], ["Wide=.5", "bad", "unknown=1"],
                         ["Wide=.5", "missing=1", "bad"], ["Tip=1", "Wide=1e100"], ["Up=0", "Up=nan"]):
                for initial in ({}, {"Empty": 1, "Up": .25}):
                    def run(batches):
                        bench.set_sliders(initial, replace=True)
                        error = None
                        try:
                            for batch in batches:
                                mb._sliders(bench, batch)
                        except (KeyError, ValueError) as exc:
                            error = type(exc), str(exc)
                        return error, list(bench.sliders().items()), bench.deformed("body").tobytes()

                    with self.subTest(args=args, initial=initial):
                        self.assertEqual(run([args]), run([[item] for item in args]))


class TestBoundsOutputRefusals(unittest.TestCase):

    def test_existing_output_is_a_concise_refusal_and_preserves_both_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cfg = common.config(root)
            pynifly = common.load_pynifly(cfg)
            verts = [(0, 0, 0), (2, 0, 0), (0, 2, 0)]
            source = common.write_nif(pynifly, root / "body.nif", {"body": {
                "verts": verts, "tris": [(0, 1, 2)],
                "uvs": [(0, 0), (1, 0), (0, 1)], "normals": [(0, 0, 1)] * 3}},
                game="SKYRIMSE")
            tri = common.trip_file_class(cfg)()
            tri.set_morphs("body", {"Up": [(0, 0, 30), (2, 0, 0), (0, 2, 0)]}, verts)
            tri.write(str(root / "body.tri"))
            destination = root / "already-there.nif"
            destination.write_bytes(b"another mod owns this output")
            before = {path: path.read_bytes() for path in (source, root / "body.tri", destination)}
            stdout, stderr = io.StringIO(), io.StringIO()
            with (mock.patch.object(mb, "Config", return_value=cfg),
                  mock.patch.object(mb, "MorphBench", lambda: MorphBench(cfg))):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    code = mb.main(["bounds", str(source), "--out", str(destination), "--json"])
            self.assertEqual(code, 2)
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(len(stderr.getvalue().splitlines()), 1)
            self.assertTrue(stderr.getvalue().startswith("bounds: "))
            self.assertNotIn("Traceback", stderr.getvalue())
            for path, data in before.items():
                self.assertEqual(path.read_bytes(), data)


class TestEnvAndCatalog(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = common.config(self.tmp.name)
        self.root = make_tree(Path(self.tmp.name) / "tree")

    def test_env_json(self):
        """env --json - JSON with the same keys MorphBench.environment() carries."""
        with mo2(False):
            for argv in (["env", "--json"], ["--json", "env"]):
                data = json.loads(run(argv, self.cfg))
                self.assertEqual(set(data), {"insideMo2", "dataRoot", "games", "catalogRoot", "candidates"})
                self.assertFalse(data["insideMo2"])
                self.assertIsNone(data["dataRoot"])
                self.assertEqual(data["catalogRoot"], "")

    def test_env_text(self):
        with mo2(False):
            text = run(["env"], self.cfg)
        self.assertIn("under MO2", text)
        self.assertIn("no", text)
        self.assertIn("not set", text)

    def test_catalog_json(self):
        with mo2(False):
            rows = json.loads(run(["catalog", str(self.root), "--json"], self.cfg))
            self.assertEqual([r["name"] for r in rows], WITH_MORPHS)
            for r in rows:
                self.assertEqual(set(r), {"index", "name", "nif", "tri", "kind", "folder", "file"})
            rows = json.loads(run(["--json", "catalog", str(self.root), "--all"], self.cfg))
            self.assertEqual([r["name"] for r in rows], ALL_MESHES)
            rows = json.loads(run(["catalog", str(self.root), "--find", "HEAD", "--json"], self.cfg))
            self.assertEqual([r["name"] for r in rows], ["meshes/a/head.nif"])
            self.assertEqual(json.loads(run(["catalog", str(self.root), "--find", "zzz", "--json"],
                                            self.cfg)), [])

    def test_catalog_text(self):
        with mo2(False):
            text = run(["catalog", str(self.root)], self.cfg)
        self.assertIn("mesh", text)
        self.assertIn("body_0.nif", text)
        self.assertIn("TRIP", text)
        self.assertIn("FRTRI", text)
        with mo2(False):
            self.assertIn("no meshes found",
                          run(["catalog", str(self.root), "--find", "zzz"], self.cfg))

    def test_catalog_without_root_outside_mo2(self):
        """No root named and catalogRoot empty - the refusal of the facade is printed as
        one line and gives code 2, not a traceback."""
        with mo2(False):
            err = io.StringIO()
            with mock.patch.object(mb, "MorphBench", lambda: MorphBench(self.cfg)):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = mb.main(["catalog", "--json"])
            self.assertEqual(code, 2)
            self.assertIn("no folder to browse", err.getvalue())
            cfg = common.config(self.tmp.name, catalogRoot=str(self.root))
            rows = json.loads(run(["catalog", "--json"], cfg))
            self.assertEqual([r["name"] for r in rows], WITH_MORPHS)


class TestServeStatusAndStop(unittest.TestCase):
    """`serve --status` and `serve --stop` - the same calls the launcher window makes."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = common.config(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _free_port(self) -> int:
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def test_status_of_a_free_port_and_stop_refusal(self):
        port = self._free_port()
        data = json.loads(run(["serve", "--status", "--port", str(port), "--json"], self.cfg))
        self.assertEqual(data["state"], "free")
        self.assertTrue(data["url"].endswith(":%d/" % port))
        self.assertIn("hereInsideMo2", data)
        with mock.patch.object(mb, "MorphBench", lambda *a, **k: MorphBench(self.cfg)):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                code = mb.main(["serve", "--stop", "--port", str(port)])
        self.assertEqual(code, 2)
        self.assertIn("not up", err.getvalue())

    def test_status_and_stop_of_a_running_server(self):
        from presenters.serve import WebServer
        from test_serve import quiet
        bench = MorphBench(self.cfg)
        with quiet():
            server = WebServer(bench, host="127.0.0.1", port=0).start()
            try:
                data = json.loads(run(["serve", "--status", "--port", str(server.port), "--json"],
                                      self.cfg))
                self.assertEqual((data["state"], data["url"]), ("ours", server.url))
                text_out = run(["serve", "--status", "--port", str(server.port)], self.cfg)
                self.assertIn("server: up", text_out)
                # A refusal from the server that is up - one line and code 2, no traceback.
                with mock.patch.object(mb, "MorphBench", lambda *a, **k: MorphBench(self.cfg)):
                    with contextlib.redirect_stdout(io.StringIO()), \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        code = mb.main(["serve", "--no-browser", "--port", str(server.port),
                                        "--root", str(Path(self.tmp.name) / "nowhere")])
                self.assertEqual(code, 2)
                self.assertIn("no folder to browse", err.getvalue())
                stopped = json.loads(run(["serve", "--stop", "--port", str(server.port), "--json"],
                                         self.cfg))
                self.assertEqual(stopped, {"stopping": True, "url": server.url})
                server._thread.join(5.0)
                self.assertFalse(server._thread.is_alive())
            finally:
                server.stop()


class TestRender(unittest.TestCase):
    """render with --zoom-at and --light-*: the keys reach the view state, the frame
    lands on disk."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = common.config(self.tmp.name, imageWidth=64, imageHeight=64)
        pynifly = common.load_pynifly(self.cfg)
        c = common.cube()
        self.nif = common.write_nif(pynifly, Path(self.tmp.name) / "cube.nif", {"cube": {
            "verts": c.verts.tolist(), "tris": c.tris.tolist(),
            "uvs": [(0.0, 0.0)] * 8, "normals": [(0.0, 0.0, 1.0)] * 8}})

    def render(self, *extra) -> dict:
        out = Path(self.tmp.name) / "out" / ("%d.png" % len(os.listdir(self.tmp.name)))
        data = json.loads(run(["--json", "render", str(self.nif), "--out", str(out), *extra], self.cfg))
        self.assertEqual(Path(data["saved"]), out)
        self.assertTrue(out.is_file())
        from PIL import Image
        with Image.open(out) as img:
            self.assertEqual(img.size, (64, 64))
        return data["view"]

    def test_zoom_at_and_world_light(self):
        view = self.render("--view", "front", "--zoom-at=2,0.4,-0.3", "--light", "world",
                           "--light-dir=-0.4,-0.7,0.6", "--light-power=0.3,0.7,0.2")
        self.assertEqual(view["zoom"], 2.0)
        self.assertNotEqual(view["pan"], [0.0, 0.0])
        self.assertEqual(view["preset"], "front")
        light = view["light"]
        self.assertFalse(light["follow"])
        self.assertEqual(light["direction"], [-0.4, -0.7, 0.6])
        self.assertEqual((light["ambient"], light["diffuse"], light["fill"]), (0.3, 0.7, 0.2))

    def test_camera_light_and_partial_power(self):
        """--light camera with a direction in camera axes; two powers of three - the
        third stays as it was."""
        view = self.render("--light", "camera", "--light-dir=0,0,1", "--light-power=0.5,0.5")
        light = view["light"]
        self.assertTrue(light["follow"])
        self.assertEqual(light["direction"], [0.0, 0.0, 1.0])
        self.assertEqual((light["ambient"], light["diffuse"], light["fill"]), (0.5, 0.5, 0.15))
        self.assertEqual(view["zoom"], 1.0)
        self.assertEqual(view["pan"], [0.0, 0.0])

    def test_plain_render_keeps_defaults(self):
        view = self.render()
        self.assertTrue(view["light"]["follow"])
        self.assertEqual(view["light"]["direction"], [0.35, 0.45, 0.82])
        self.assertEqual(view["zoom"], 1.0)


if __name__ == "__main__":
    common.main()
