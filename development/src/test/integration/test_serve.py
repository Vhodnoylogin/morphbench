"""Local HTTP, MO2 root handoff, launcher probing and server lifetime."""
import http.server
import json
import socket
import sys
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402
from test_catalog import games, mo2

from morphbench import MorphBench
from presenters import serve
from presenters.serve import RequestError, ServerLink, WebServer

# No proxy: the address is local, and the environment variables could send it out.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(url: str):
    """(code, content type, body) - for the failing codes as well."""
    try:
        with _OPENER.open(url, timeout=10) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()


def quiet():
    """The lines of the request journal stay out of the checks' output. One point of writing
    is silenced, the one that requests, failures and http.server's own messages go through."""
    return mock.patch.object(serve._Handler, "_write", lambda self, *a: None)


def write_body(cfg, folder: Path) -> tuple[Path, Path]:
    """tiny_0.nif and tiny.tri side by side: a square of two triangles and an Up morph on
    one vertex."""
    pynifly = common.load_pynifly(cfg)
    TripFile = common.trip_file_class(cfg)
    verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 1.0, 0.0)]
    nif = common.write_nif(pynifly, folder / "tiny_0.nif", {"body": {
        "verts": verts, "tris": [(0, 1, 2), (1, 3, 2)],
        "uvs": [(0, 0), (1, 0), (0, 1), (1, 1)], "normals": [(0, 0, 1)] * 4}})
    trip = TripFile()
    moved = [(x, y, z + (1.0 if i == 3 else 0.0)) for i, (x, y, z) in enumerate(verts)]
    trip.set_morphs("body", {"Up": moved}, verts)
    tri = folder / "tiny.tri"
    trip.write(str(tri))
    return nif, tri


NAME = "meshes/tiny/tiny_0.nif"


class _ServerFixture(unittest.TestCase):
    """Start each suite on its own ephemeral port and tiny NIF/TRI pair."""
    with_root = True

    @classmethod
    def setUpClass(cls):
        temp = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.cfg = common.config(temp, imageWidth=64, imageHeight=64)
        cls.root = Path(temp) / "root"
        folder = cls.root / "meshes" / "tiny"
        folder.mkdir(parents=True)
        cls.nif, cls.tri = write_body(cls.cfg, folder)
        cls.enterClassContext(quiet())
        cls.bench = MorphBench(cls.cfg)
        cls.server = WebServer(cls.bench, root=cls.root if cls.with_root else None,
                               host="127.0.0.1", port=0).start()
        cls.addClassCleanup(cls.server.stop)
        cls.base = cls.server.url.rstrip("/")
        cls.link = ServerLink("127.0.0.1", cls.server.port)

    def json(self, path: str, expect: int = 200):
        code, ctype, body = get(self.base + path)
        self.assertEqual(code, expect, (path, body[:300]))
        self.assertIn("json", ctype.lower(), (path, ctype))
        return json.loads(body.decode("utf-8"))


class TestWebServer(_ServerFixture):
    def test_asset_burst_can_connect_before_accept(self):
        """Hold accept until two groups of six browser connections have queued."""
        with type(self.server.httpd)(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler) as listener:
            with ExitStack() as clients:
                for _ in range(12):
                    clients.enter_context(socket.create_connection(listener.server_address, timeout=2))

    def html(self, path: str, expect: int = 200) -> str:
        code, ctype, body = get(self.base + path)
        self.assertEqual(code, expect, (path, body[:300]))
        self.assertIn("html", ctype.lower(), (path, ctype))
        return body.decode("utf-8")

    @staticmethod
    def q(**params) -> str:
        return "?" + urllib.parse.urlencode(params)

    def test_browser_uses_two_assets_with_the_exact_standalone_sources(self):
        page = self.html("/")
        self.assertEqual(page.count('src="/web/'), 1)
        self.assertEqual(page.count('href="/web/'), 1)
        assets = self.server.assets
        for name, tag, render, mime in (
            ("viewer.js", "script", assets.scripts, "text/javascript"),
            ("viewer.css", "style", assets.styles, "text/css"),
        ):
            with self.subTest(bundle=name):
                self.assertIn(render(True), page)
                code, content, body = get(self.base + "/web/" + name)
                self.assertEqual((code, content.split(";")[0]), (200, mime))
                self.assertEqual(render(False), f"<{tag}>\n{body.decode()}\n</{tag}>")
                expected = "\n".join(assets.read(item).rstrip("\n") for item in assets.BUNDLES[name])
                self.assertEqual(expected.encode(), body)
        for part in ("js/core.js", "fields.css", "addon-sdk.js"):
            self.assertEqual(get(self.base + "/web/" + part)[2], assets.path(part).read_bytes())

    def test_viewer_bundle_refreshes_without_inlining_foreign_assets(self):
        assets = self.server.assets
        with mock.patch.object(assets, "read", side_effect=lambda name: "local/" + name + "\n"):
            code, _, body = get(self.base + "/web/viewer.js")
        self.assertEqual(code, 200)
        self.assertEqual(body.decode().splitlines(), ["local/" + name for name in assets.SCRIPTS])
        self.assertNotIn(b"addon-sdk.js", body)

    def test_url_knows_the_port(self):
        """Port 0 is handed to the system: url and port show the real one, not zero."""
        self.assertGreater(self.server.port, 0)
        self.assertTrue(self.base.endswith(":%d" % self.server.port), self.base)
        self.assertTrue(self.base.startswith("http://127.0.0.1:"), self.base)
        self.assertEqual(Path(self.server.root), self.root)
        self.assertIn(self.server.url, repr(self.server))

    def test_environment(self):
        data = self.json("/api/environment")
        self.assertEqual(set(data), {"insideMo2", "dataRoot", "games", "catalogRoot", "candidates", "root"})
        self.assertIs(type(data["insideMo2"]), bool)
        self.assertEqual(Path(data.pop("root")), self.root)     # the server's root goes apart
        self.assertEqual(data, self.bench.environment())

    def test_catalog(self):
        """The browse list by the server's root - the same list the facade gives; root= in
        the request changes the root, all= and rescan= reach the facade."""
        rows = self.json("/api/catalog")
        self.assertEqual([r["name"] for r in rows], [NAME])
        self.assertEqual((rows[0]["index"], rows[0]["kind"]), (0, "TRIP"))
        self.assertEqual(rows, self.bench.catalog(self.root))
        self.assertEqual([r["name"] for r in self.json("/api/catalog?all=1&rescan=1")], [NAME])
        rows = self.json("/api/catalog" + self.q(root=str(self.root / "meshes")))
        self.assertEqual([r["name"] for r in rows], ["tiny/tiny_0.nif"])

    def test_payload_opens_entry(self):
        """payload by number and by name opens the mesh in the facade and hands out the same
        as WebPage."""
        data = self.json("/api/payload?index=0")
        self.assertEqual([s["name"] for s in data["shapes"]], ["body"])
        # The page builds its frame from these numbers, so they go out without rounding.
        self.assertEqual(data["view"], self.bench.view_state(precise=True))
        self.assertIn("Up", data["deltas"])
        self.assertEqual(Path(self.bench.model.path), self.nif)
        self.assertEqual(Path(self.bench.morph_set.path), self.tri)
        by_name = self.json("/api/payload" + self.q(name=NAME))
        self.assertEqual([s["name"] for s in by_name["shapes"]], ["body"])
        # The mesh is open - payload without a key hands out that same one.
        self.assertEqual([s["name"] for s in self.json("/api/payload")["shapes"]], ["body"])

    def test_page(self):
        """A page with a canvas and not one link outside it; index= opens the body; a refusal
        is shown on the same page with the refusal's code, not as an empty answer."""
        text = self.html("/")
        self.assertIn("<canvas", text)
        self.assertNotIn("https://", text)
        self.assertNotIn("http://", text.replace(self.base, ""))
        self.assertIn("<canvas", self.html("/?index=0"))
        self.assertIn("tiny_0.nif", self.html("/?index=0"))
        self.assertIn("<canvas", self.html("/?name=nothing-like-this", 404))
        self.assertIn("<canvas", self.html("/" + self.q(root=str(self.root / "nowhere")), 404))
        self.assertIn("<canvas", self.html("/?index=zzz", 400))

    def test_page_distinguishes_model_skeletons_from_manually_selected_skeletons(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cfg = common.config(folder, imageWidth=64, imageHeight=64)
            pynifly = common.load_pynifly(cfg)
            rigs = {}
            for name in ("first", "second"):
                directory = root / "meshes" / name
                directory.mkdir(parents=True)
                write_body(cfg, directory)
                rigs[name] = common.write_skeleton(pynifly, directory / "skeleton.nif", {
                    name: (0.0, ((0, 0, 0), (0, 0, 0.1), 0.03))})
            bench = MorphBench(cfg)
            bench.open(root / "meshes" / "first" / "tiny_0.nif", skeleton=rigs["second"])
            server = WebServer(bench, root=root, host="127.0.0.1", port=0).start()
            try:
                def read(**params):
                    status, _, raw = get(server.url + self.q(**params))
                    self.assertEqual(status, 200)
                    block = raw.decode("utf-8").split('<script id="mb-data"', 1)[1]
                    return json.loads(block.split(">", 1)[1].split("</script>", 1)[0])

                def assert_rig(data, name, override):
                    self.assertEqual(Path(data["summary"]["skeleton"]), rigs[name])
                    self.assertEqual([row["bone"] for row in data["colliderEditor"]["capsules"]], [name])
                    self.assertEqual(data["server"]["skeletonOverride"], override)

                assert_rig(read(), "second", str(rigs["second"]))
                assert_rig(read(name="meshes/first/tiny_0.nif"), "first", None)
                assert_rig(read(name="meshes/second/tiny_0.nif"), "second", None)
                assert_rig(read(name="meshes/second/tiny_0.nif", skeleton=str(rigs["first"])),
                           "first", str(rigs["first"]))
            finally:
                server.stop()

    def test_errors_are_json_with_codes(self):
        """A root and an entry that do not exist - 404, a mangled number - 400, a foreign
        path - 404; all of it JSON with an error key."""
        for path, code in (("/api/catalog" + self.q(root=str(self.root / "nowhere")), 404),
                           ("/api/payload?index=99", 404),
                           ("/api/payload?name=nothing-like-this", 404),
                           ("/api/payload?index=zzz", 400),
                           ("/api/nothing", 404)):
            data = self.json(path, code)
            self.assertIn("error", data, path)
            self.assertIsInstance(data["error"], str)

    def test_mo2_forbids_outside_data(self):
        """Under MO2 (pretended) a root outside the game's Data - 403 with JSON; the
        environment knows about it."""
        game = self.root.parent / "Game"
        (game / "Data" / "meshes").mkdir(parents=True)
        with mo2(True), games(game):
            self.assertTrue(self.json("/api/environment")["insideMo2"])
            self.assertEqual(self.json("/api/environment")["dataRoot"], str(game / "Data"))
            data = self.json("/api/catalog" + self.q(root=str(self.root)), 403)
            self.assertIn("error", data)
            self.assertEqual(self.json("/api/catalog" + self.q(root=str(game / "Data"))), [])
        self.assertFalse(self.json("/api/environment")["insideMo2"])

    def test_start_and_stop(self):
        """A second server on port 0: with no mesh open payload is 400 and the page is 200;
        after stop() the port does not answer and the thread has ended."""
        bench = MorphBench(self.cfg)
        server = WebServer(bench, root=self.root, host="127.0.0.1", port=0).start()
        try:
            base = server.url.rstrip("/")
            self.assertNotEqual(server.port, self.server.port)
            code, ctype, body = get(base + "/api/payload")
            self.assertEqual(code, 400, body[:300])
            self.assertIn("error", json.loads(body.decode("utf-8")))
            code, ctype, body = get(base + "/")
            self.assertEqual(code, 200)
            self.assertIn("<canvas", body.decode("utf-8"))
        finally:
            server.stop()
        with self.assertRaises(urllib.error.URLError):
            get(base + "/api/environment")
        # Stopping the second server did not touch the first.
        self.json("/api/environment")


class TestRootlessServer(_ServerFixture):
    with_root = False

    def test_01_starts_without_a_root(self):
        """Outside MO2 and without catalogRoot there is no root - and that is not a refusal
        but an empty list."""
        if self.bench.environment()["insideMo2"]:
            self.skipTest("under MO2 the root has a default - the game's Data")
        self.assertIsNone(self.server.root)
        self.assertIn("not set", repr(self.server))
        self.assertEqual(self.json("/api/root"), {"root": None, "meshes": None})
        self.assertIsNone(self.json("/api/environment")["root"])
        self.assertIn("no browse root", self.json("/api/catalog", 400)["error"])
        self.assertIn("no browse root", self.json("/api/payload?index=0", 400)["error"])
        code, ctype, body = get(self.base + "/")
        self.assertEqual(code, 200)
        self.assertIn(b"<canvas", body)

    def test_02_link_recognises_its_own_server(self):
        self.assertEqual(self.link.probe(), "ours")
        env = self.link.environment()
        self.assertEqual(env["insideMo2"], self.bench.environment()["insideMo2"])
        self.assertEqual(self.link.url, self.server.url)

    def test_03_root_is_checked_before_it_is_taken(self):
        with self.assertRaises(RequestError) as ctx:
            self.link.set_root(str(self.root / "nowhere"))
        self.assertEqual(ctx.exception.status, 404)
        self.assertIn("no folder to browse", ctx.exception.message)
        self.assertEqual(self.json("/api/root")["root"], self.server.root and str(self.server.root))

    def test_03b_probe_does_not_wait_for_the_facade_lock(self):
        """While the server holds the lock on a walk of a large folder, recognition answers
        at once: the environment is read without the lock. The root cannot be learned in
        that time - and that does not make the server a foreigner."""
        with self.server.lock:
            self.assertEqual(self.link.probe(), "ours")
            status = self.link.status()
        self.assertEqual(status["state"], "ours")
        self.assertIn("insideMo2", status)

    def test_03c_second_server_on_the_same_port_fails_loudly(self):
        """SO_REUSEADDR on Windows would have let a second server onto the same port
        quietly."""
        with self.assertRaises(OSError):
            WebServer(self.bench, host="127.0.0.1", port=self.server.port)

    def test_04_handing_over_the_root_fills_the_list(self):
        got = self.link.set_root(str(self.root))
        self.assertEqual((Path(got["root"]), got["meshes"]), (self.root, 1))
        self.assertEqual(Path(self.server.root), self.root)
        rows = self.json("/api/catalog")
        self.assertEqual([r["name"] for r in rows], ["meshes/tiny/tiny_0.nif"])
        self.assertEqual(Path(self.link.environment()["root"]), self.root)
        code, ctype, body = get(self.base + "/?index=0")
        self.assertEqual(code, 200)
        self.assertIn(b"tiny_0.nif", body)


class TestShutdown(unittest.TestCase):
    """Stopping on request: the answer goes out, the loop ends, the port is let go."""

    def test_shutdown_stops_the_loop_and_answers_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = MorphBench(common.config(tmp))
            with quiet():
                server = WebServer(bench, host="127.0.0.1", port=0).start()
                link = ServerLink("127.0.0.1", server.port, timeout=2.0)
                try:
                    status = link.status()
                    self.assertEqual((status["state"], status["url"]), ("ours", server.url))
                    self.assertIsNone(status["root"])
                    got = link.shutdown()
                    self.assertEqual(got, {"stopping": True, "url": server.url})
                    # The serving loop stopped by itself: the thread leaves without stop().
                    server._thread.join(5.0)
                    self.assertFalse(server._thread.is_alive())
                finally:
                    server.stop()
            self.assertEqual(link.probe(), "free")
            self.assertEqual(link.status()["state"], "free")


class TestLinkProbe(unittest.TestCase):
    def test_free_port(self):
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.assertEqual(ServerLink("127.0.0.1", port, timeout=1.0).probe(), "free")

    def test_wildcard_host_is_dialled_on_loopback(self):
        """Listening on 0.0.0.0 is allowed, dialling that address is not: the url and the
        poll go over loopback."""
        with tempfile.TemporaryDirectory() as tmp:
            bench = MorphBench(common.config(tmp))
            with quiet():
                server = WebServer(bench, host="0.0.0.0", port=0).start()
                try:
                    self.assertTrue(server.url.startswith("http://127.0.0.1:"), server.url)
                    link = ServerLink("0.0.0.0", server.port, timeout=2.0)
                    self.assertEqual(link.url, server.url)
                    self.assertEqual(link.probe(), "ours")
                finally:
                    server.stop()

    def test_silent_server_is_slow_not_busy(self):
        """There is a connection and no answer: that is "slow", not "another program"."""
        import socket
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(16)         # a queue for several unanswered connections in a row
        try:
            link = ServerLink("127.0.0.1", listener.getsockname()[1], timeout=0.5)
            self.assertEqual(link.probe(), "slow")
            self.assertEqual(link.status()["state"], "slow")
        finally:
            listener.close()

    def test_stranger_on_the_port(self):
        """A foreign HTTP server answers but does not sign itself morphbench - that is
        "busy"."""
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            link = ServerLink("127.0.0.1", httpd.server_address[1], timeout=2.0)
            self.assertEqual(link.probe(), "busy")
            with self.assertRaises(Exception):
                link.environment()
        finally:
            httpd.shutdown()
            thread.join()
            httpd.server_close()


class TestResponseWrite(unittest.TestCase):
    def test_client_disconnect_closes_response_for_headers_and_body(self):
        for header_failure in (False, True):
            with self.subTest(header_failure=header_failure):
                handler = serve._Handler.__new__(serve._Handler)
                handler.close_connection = False
                handler.send_response = mock.Mock()
                handler.send_header = mock.Mock()
                handler.end_headers = mock.Mock()
                handler.wfile = mock.Mock()
                failed = handler.end_headers if header_failure else handler.wfile.write
                failed.side_effect = ConnectionAbortedError("peer disconnected")
                handler._send(b"reply", "text/plain")
                self.assertTrue(handler.close_connection)
                handler.send_response.assert_called_once_with(200)
                failed.assert_called_once()


class TestDeadJournal(unittest.TestCase):
    """The pipe to whoever started the server has closed - serving goes on.

    That is what a killed launcher window looks like: the server writes a journal line into
    a pipe that has no reader left. It was written inside sending the answer, before the
    headers, so the fall took every served request with it: the client got the connection
    cut without a single word, while the work was in fact done. Now one sink drops out
    instead.
    """

    def test_serving_survives_and_the_other_sink_keeps_the_record(self):
        from morphbench.journal import Journal, ListSink, StreamSink
        from test_journal import DeadStream

        with tempfile.TemporaryDirectory() as tmp:
            bench = common.bench(tmp, common.sample_model(), None)
            dead = StreamSink(DeadStream(), "debug")
            kept = ListSink("debug")
            server = WebServer(bench, root=tmp, host="127.0.0.1", port=0,
                               journal=Journal([dead, kept], "serve")).start()
            try:
                base = server.url.rstrip("/")
                for _ in range(3):
                    code, ctype, body = get(base + "/api/catalog")
                    self.assertEqual(code, 200, body[:300])
                code, ctype, body = get(base + "/")
                self.assertEqual(code, 200)
                # A refusal to send must not fell the server either: a 404 comes as a 404.
                self.assertEqual(get(base + "/api/no-such-path")[0], 404)
            finally:
                server.stop()
                server.close()
            self.assertFalse(dead.alive)
            lines = "\n".join(kept.lines)
            self.assertIn("/api/catalog", lines)
            self.assertIn("dropped out", lines)


class TestParentWatch(unittest.TestCase):
    """The server leaves together with whoever raised it.

    A window closed peacefully stops the server itself; killed hard it does not get the
    chance, and an invisible process is left on a live MO2 substitution, which the next
    launch will quietly attach to, because the entry point is idempotent. So the server
    waits for its parent itself.
    """

    @staticmethod
    def child(seconds: float):
        """A short-lived process instead of the launcher window."""
        return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(%r)" % seconds],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_process_alive_and_wait(self):
        from morphbench.environment import process_alive, wait_process
        p = self.child(1.0)
        self.assertTrue(process_alive(p.pid))
        wait_process(p.pid)                       # comes back exactly when the process died
        self.assertFalse(process_alive(p.pid))
        p.wait(timeout=5)
        self.assertFalse(process_alive(999999))   # a number that does not exist - not alive
        self.assertFalse(process_alive(0))

    def test_server_leaves_with_the_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = MorphBench(common.config(tmp))
            with quiet():
                server = WebServer(bench, root=tmp, host="127.0.0.1", port=0).start()
            base = server.url.rstrip("/")
            parent = self.child(1.5)
            try:
                server.watch_parent(parent.pid)
                self.assertEqual(get(base + "/api/environment")[0], 200)
                parent.wait(timeout=15)
                # The refusal comes in different shapes - connection refused, reset by the
                # host - and they are all OSError; what matters is that no answer comes.
                for _ in range(60):               # the watch wakes on the parent's death
                    try:
                        get(base + "/api/environment")
                    except OSError:
                        break
                    time.sleep(0.2)
                # The port is let go, not left listening without an answer.
                with self.assertRaises(OSError):
                    get(base + "/api/environment")
            finally:
                server.stop()
                server.close()

    def test_no_pid_means_no_watch(self):
        """The old behaviour is kept: without a process number there is no watch at all."""
        with tempfile.TemporaryDirectory() as tmp:
            bench = MorphBench(common.config(tmp))
            with quiet():
                server = WebServer(bench, root=tmp, host="127.0.0.1", port=0).start()
            try:
                server.watch_parent(0)
                self.assertIsNone(server._watcher)
                self.assertEqual(get(server.url.rstrip("/") + "/api/environment")[0], 200)
            finally:
                server.stop()
                server.close()

    def test_already_dead_parent_releases_the_port_even_before_serving(self):
        # Opening a large model can outlast the launcher. The CLI registers its
        # watcher before run(); death during that startup must not leave an orphan.
        parent = self.child(0)
        parent.wait(timeout=5)
        for started in (False, True):
            with self.subTest(started=started), tempfile.TemporaryDirectory() as tmp:
                bench = MorphBench(common.config(tmp))
                server = WebServer(bench, root=tmp, host="127.0.0.1", port=0)
                try:
                    if started:
                        server.start()
                    server.watch_parent(parent.pid)
                    self.assertIsNotNone(server._watcher)
                    if not started:
                        server.start()
                    server._watcher.join(timeout=5)
                    self.assertFalse(server._watcher.is_alive())
                    with self.assertRaises(OSError):
                        get(server.url.rstrip("/") + "/api/environment")
                    replacement = WebServer(bench, root=tmp, host="127.0.0.1",
                                            port=server.port)
                    replacement.close()
                finally:
                    server.stop()


if __name__ == "__main__":
    common.main()
