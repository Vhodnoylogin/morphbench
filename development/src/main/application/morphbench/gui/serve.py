"""Loopback page, scene APIs and the frozen launcher protocol.

Requests selecting the main scene share one facade. Previews have their own,
but both hold the same lock through the native reader. A launcher inside MO2
can supply the browse root later via ServerLink. See docs/http.md for routes.
"""
from __future__ import annotations

import tempfile
import threading
import webbrowser
from functools import partial
from pathlib import Path
from urllib.parse import unquote

from ..common.environment import process_alive, verify_source, wait_process
from ..common.i18n import t
from ..common.journal import Journal, from_config
from .assets import PageAssets
from .field_service import FieldService
from .http_handler import _Handler
from .http_server import _Server
from .request_error import RequestError, _message, _status_of
from .request import Query, SERVER_NAME, dial_host
from .server_link import ServerLink
from .web import WebPage


_NO_BODY = object()


class WebServer:
    """The page server on top of the facade.

    The browse root: the folder named outright, otherwise the default of the environment
    (under MO2 - the game's Data), otherwise none at all - the server comes up with an empty
    list, and the folder is named on the page or through `/api/root`. A folder named
    outright is checked by the facade at once: outside MO2 one that does not exist refuses
    with FileNotFoundError, under MO2 a foreign one with PermissionError, and whoever
    started the server sees it. The port is taken straight away so that `url` is right
    before `run()` - including for port 0, which the system picks.
    """

    def __init__(self, bench, root=None, host=None, port=None, with_morphs: bool = True,
                 journal: Journal | None = None):
        self.bench = bench
        self.cfg = bench.cfg
        # The journal is built from the settings: the pipe to whoever started this, and a
        # file beside it. One of their own is passed in by the checks and by layers that
        # need the journal in hand.
        self.journal = journal if journal is not None else from_config(self.cfg, "serve")
        self.with_morphs = bool(with_morphs)
        # The server hands out the page's files one by one: an edit to a script shows on a
        # reload, and the browser's own tools point at the real file with real line numbers.
        self.assets = PageAssets()
        self.host = str(host or self.cfg["serveHost"])
        self.lock = threading.Lock()
        self.fields = FieldService(bench, self.lock)
        self.root: Path | None = None
        if root is None:
            root = bench.environment()["dataRoot"]
        if root is not None:
            self.set_root(root)
        self.httpd = _Server(
            (self.host, int(self.cfg["servePort"] if port is None else port)),
            partial(_Handler, self))
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])
        self._thread: threading.Thread | None = None
        self._watcher: threading.Thread | None = None

    @property
    def url(self) -> str:
        return "http://%s:%d/" % (dial_host(self.host), self.port)

    def set_root(self, root) -> dict:
        """Make a folder the server's root. The facade checks it and walks it once - the
        page will ask for the listing anyway."""
        count = self.bench.catalog_count(root, self.with_morphs)
        self.root = Path(root)
        return {"root": str(self.root), "meshes": count}

    # ---- the life of the server -------------------------------------------------------
    def run(self, open_browser: bool = True) -> None:
        """Serve until Ctrl+C; open the page in a browser straight away if asked."""
        if open_browser:
            webbrowser.open(self.url)
        try:
            self.httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            self.close()

    def start(self) -> "WebServer":
        """Serve on a background thread - for the checks, and for clients that need both a
        server and their own work beside it."""
        if self._thread is None:
            self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
            self._thread.start()
        return self

    def watch_parent(self, pid: int) -> None:
        """Stop orphaned servers before a later launch reuses a stale MO2 view."""
        pid = int(pid)
        if pid <= 0:
            return
        if not process_alive(pid):
            self.journal.warn(t("serve.parentGone", pid=pid))
        # Startup may outlast the launcher. wait_process also returns immediately
        # for a dead parent, so it must take the same shutdown path below.

        def watch() -> None:
            wait_process(pid)
            self.journal.warn(t("serve.leavingWithParent", pid=pid))
            self._shutdown()

        self._watcher = threading.Thread(target=watch, daemon=True, name="parent-watch")
        self._watcher.start()

    def _shutdown(self) -> None:
        # A stopped loop still accepts connections until the socket is closed.
        self.httpd.shutdown()
        self.close()

    def stop(self) -> None:
        if self._thread is not None:
            self.httpd.shutdown()
            self._thread.join()
            self._thread = None
        self.close()

    def close(self) -> None:
        self.httpd.server_close()
        self.fields.close()
        self.journal.close()

    # ---- answers: every one of them facade calls under the lock ------------------------
    def _root_of(self, query: Query) -> str | None:
        """The browse folder for a request: the one named in it or the server's root; None -
        neither of them. To the facade None would mean "the default of the environment", and
        the server has a default of its own - its root - so the facade never gets None from
        here."""
        return query.root if query.root is not None else (
            None if self.root is None else str(self.root))

    def _root_required(self, query: Query) -> str:
        root = self._root_of(query)
        if root is None:
            raise RequestError(400, t("serve.rootNotGiven"))
        return root

    def api_environment(self) -> dict:
        """Without the lock: the environment is read from the registry, not from the facade,
        and telling this server apart from another program must not wait for a walk of a
        large folder going on under the lock."""
        return dict(self.bench.environment(),
                    root=None if self.root is None else str(self.root))

    def api_catalog(self, query: Query) -> list[dict]:
        with self.lock:
            return self.bench.catalog(self._root_required(query),
                                      with_morphs=not query.flag("all"),
                                      rescan=query.flag("rescan"))

    def api_payload(self, query: Query) -> dict:
        with self.lock:
            key = query.key
            if key is not None:
                self.bench.open_entry(key, self._root_required(query), not query.flag("all"))
            if not self.bench.is_open():
                raise RequestError(400, t("serve.meshNotOpen"))
            return WebPage(self.bench).payload()

    def api_preview_payload(self, query: Query) -> dict:
        with self.lock:
            key = query.key
            if key is None:
                raise RequestError(400, t("serve.meshNotOpen"))
            preview = self.bench.preview_entry(key, self._root_required(query), not query.flag("all"))
            payload = WebPage(preview).payload()
            if preview.morph_set is not None:
                from ..morphs.fields import preview_source
                payload["fieldSource"] = preview_source(preview.model, preview.morph_set)
            return payload

    def api_root(self, query: Query) -> dict:
        """The server's root: name a new one, or ask which it is now."""
        with self.lock:
            if query.root is not None:
                return self.set_root(query.root)
            return {"root": None if self.root is None else str(self.root),
                    "meshes": None if self.root is None else self.bench.catalog_count(
                        self.root, self.with_morphs)}

    def api_shutdown(self) -> dict:
        """Let the request return while another thread waits for the loop to stop."""
        threading.Thread(target=self._shutdown, daemon=True).start()
        return {"stopping": True, "url": self.url}

    def api_physics_import(self, body):
        from ..physics.document import parse_document
        if not isinstance(body, dict) or set(body) not in ({"kind", "text"}, {"kind", "text", "sourceName"}):
            raise ValueError(t("workspace.invalid", field="document"))
        document = parse_document(body["kind"], body["text"],
                                  max_chars=int(self.cfg["physicsMaxChars"]),
                                  max_fields=int(self.cfg["physicsMaxFields"]),
                                  source_name=body.get("sourceName"))
        return {"document": document}

    def api_addons(self, body=None, *, rescan=False):
        with self.lock:
            if body is not None:
                if not isinstance(body, dict) or set(body) != {"id", "enabled"}:
                    raise ValueError(t("err.addonParams"))
                self.bench.addon_enable(body["id"], body["enabled"])
            return self.bench.addons(rescan=rescan)

    def api_addon_load(self, body):
        if not isinstance(body, dict) or set(body) != {"path"} or not isinstance(body["path"], str):
            raise ValueError(t("err.addonParams"))
        with self.lock:
            return self.bench.addon_load(body["path"])

    def api_addon_install(self, data):
        with self.lock:
            return self.bench.addon_install_bytes(data)

    def api_addon_update(self, data):
        with self.lock:
            return self.bench.addon_update_bytes(data)

    def addon_asset(self, path, *, generation=None, pinned=False):
        identifier, separator, name = unquote(path).partition("/")
        if pinned:
            generation, separator, name = name.partition("/")
        if not separator:
            raise FileNotFoundError(t("err.addonParams"))
        with self.lock:
            return self.bench.addon_asset(identifier, name, generation=generation)

    def api_workspace(self, body=_NO_BODY, *, fields=None):
        """Validate the projection before any changes. Read only the requested sections."""
        with self.lock:
            bench = self.bench
            readers = {
                "workspace": bench.workspace_state,
                "colliders": bench.collider_editor_payload,
                "physics": bench.physics_state,
                "ppb": bench.ppb_state,
                "fileVisibility": bench.file_visibility,
                "ppbText": lambda: bench.ppb_export(if_loaded=True),
                "envelopes": bench.physics_envelopes,
                "text": lambda: bench.physics_export(if_loaded=True),
            }
            if fields is None:
                requested = readers.keys()
            else:
                readers.update(sliders=bench.sliders, edits=bench.physics_edits)
                requested = fields.split(",") if isinstance(fields, str) else []
                unique = set(requested)
                if not requested or len(unique) != len(requested) or not unique <= readers.keys():
                    raise ValueError(t("workspace.invalid", field="fields"))
            if body is not _NO_BODY:
                if not isinstance(body, dict) or set(body) != {"actions"}:
                    raise ValueError(t("workspace.invalid", field="actions"))
                bench.workspace_replay(body["actions"])
            return {key: readers[key]() for key in requested}

    def _replay_clone(self, recipe, *, verify_hkx=False):
        with self.lock:
            actions = self.bench.workspace_actions(recipe, require_source=True)
            source = self.bench.workspace_source()
            verify_source(source["skeleton"], source["sha256"])
            ragdoll = self.bench.rig.ragdoll
            if verify_hkx and ragdoll is not None and ragdoll.source_sha256:
                verify_source(ragdoll.path, ragdoll.source_sha256)
            clone = self.bench.edit_session(editors=True).candidate
            clone.collider_reset()
            clone.workspace_replay(actions)
            return clone

    def api_fields(self, body):
        return self.fields.request(body)

    def api_ppb(self, body):
        if not isinstance(body, dict) or set(body) != {"recipe", "options"}:
            raise ValueError(t("workspace.invalid", field="ppb"))
        options = body["options"]
        params = {"bone", "index", "files", "context", "scope", "activate", "tilt", "discover",
                  "observations", "actor"}
        if not isinstance(options, dict) or not {"bone", "index"} <= options.keys() <= params:
            raise ValueError(t("workspace.invalid", field="ppb"))
        return self._replay_clone(body["recipe"], verify_hkx=True).ppb_plan(**options)

    def api_nodes(self, recipe, *, export=False):
        with self.lock:
            pose = self.bench.skeleton_plan(recipe)
            return pose.export() if export else pose.report()

    def api_skeleton(self, recipe):
        clone = self._replay_clone(recipe)
        directory = self.cfg["editorTempDirectory"] or None
        with tempfile.TemporaryDirectory(prefix="morphbench-export-", dir=directory) as temporary:
            path = Path(temporary) / "skeleton.nif"
            clone.collider_save(path)
            return path.read_bytes()

    def page(self, query: Query) -> tuple[str, int]:
        """The page for a request: the meshes under the root, the named body opened, and
        whatever did not work - as text on the panel, not as an empty answer. On a failure
        the listing is taken by the server's root, so that there is something to choose
        from; without a root the listing is empty, and that is not a failure - the folder is
        named on the page."""
        with_morphs = not query.flag("all") if "all" in query.values else self.with_morphs
        error, status = None, 200
        with self.lock:
            # Query options and a rig association belong to the same selection. Keep the
            # current workspace when a later part of that selection cannot be opened.
            selection = self.bench.edit_session()
            bench = selection.candidate
            root = self._root_of(query)
            shown_root = root
            catalog: list[dict] = []
            try:
                if root is not None:
                    catalog = bench.catalog(root, with_morphs)
                key = query.key
                if key is not None:
                    bench.open_entry(key, self._root_required(query), with_morphs)
                skeleton = query.get("skeleton")
                hkx = query.get("hkx")
                if hkx and (not skeleton or Path(hkx).suffix.lower() != ".hkx" or not bench.env.allows(hkx)):
                    raise PermissionError(t("workspace.invalid", field="HKX path"))
                if skeleton:
                    if not bench.env.allows(skeleton):
                        raise PermissionError(t("workspace.invalid", field="skeleton path"))
                    bench.open_skeleton(skeleton)
                    if hkx:
                        bench.open_ragdoll(hkx)
                if query.get("mode") is not None:
                    bench.workspace_mode(query.get("mode"))
                enabled_mode = bench.workspace_state()["mode"] in bench.workspace_modes()
                if not enabled_mode:
                    bench.workspace_mode("morphs")
                if query.get("tab") is not None and enabled_mode:
                    bench.workspace_tab(query.get("tab"))
            except Exception as e:  # noqa: BLE001 - any refusal of the facade is shown as text
                error, status = _message(e), _status_of(e)
                bench = self.bench
                catalog = []
                if self.root is not None:
                    try:
                        catalog = bench.catalog(str(self.root), with_morphs)
                    except Exception:  # noqa: BLE001
                        catalog = []
                shown_root = None if self.root is None else str(self.root)
            page = WebPage(bench, server=True, catalog=catalog, environment=bench.environment(),
                           root=shown_root, with_morphs=with_morphs, error=error)
            html = page.html(linked=True)
            if error is None:
                selection.commit()
            return html, status

    def __repr__(self) -> str:
        return "WebServer(%s, root=%s)" % (self.url, self.root or "not set")
