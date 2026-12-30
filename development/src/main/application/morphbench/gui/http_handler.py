"""Transport, launcher compatibility and origin checks for the local HTTP API."""
from __future__ import annotations

import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from ..common.documents import DuplicateKey, unique_keys
from ..common.i18n import t
from .assets import PREFIX
from .request import Query, RequestError, SERVER_NAME, _message, _status_of


# Compatibility adapters are Application-owned, independent of internal/public routes.
_LAUNCHER_ROUTES = {"/api/launcher/v1/" + name: "/api/" + name
                    for name in ("environment", "root", "shutdown")}


class _Server(ThreadingHTTPServer):
    """A second server on the same port has to fail, not sit down quietly beside the first:
    SO_REUSEADDR, which http.server turns on by default, lets that second bind through on
    Windows."""

    allow_reuse_address = False
    # The bundled Python queues only five connections. Chromium can open six
    # at once while fetching the scripts and styles that start the editor.
    request_queue_size = socket.SOMAXCONN


class _Handler(BaseHTTPRequestHandler):
    """Reading the path and sending the answer; the content is WebServer's."""

    server_version = SERVER_NAME

    def __init__(self, owner, *args, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)

    # ---- sending ----------------------------------------------------------------------
    def _send(self, body: bytes, content_type: str, status: int = 200, headers=None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            # The client abandoned this response. There is no socket left to report an error to.
            self.close_connection = True

    def _send_json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self._send(body, "application/json; charset=utf-8", status)

    def _send_html(self, html: str, status: int = 200) -> None:
        self._send(html.encode("utf-8"), "text/html; charset=utf-8", status)

    # ---- routes -----------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - the name is set by http.server
        url = urlsplit(self.path)
        guarded_shutdown = url.path == "/api/launcher/v1/shutdown"
        # Frozen native clients use this adapter, independently of workbench routes.
        # Keep its v1 meanings when internal APIs/layouts evolve.
        path = _LAUNCHER_ROUTES.get(url.path, url.path)
        query = Query(url.query)
        owner = self.owner
        try:
            if (path == "/" or path.startswith("/api/")) and (
                    self._foreign_origin() or self.headers.get("Sec-Fetch-Dest") == "iframe"):
                raise RequestError(403, t("workspace.origin"))
            if path == "/":
                html, status = owner.page(query)
                self._send_html(html, status)
            elif path == "/api/environment":
                self._send_json(owner.api_environment())
            elif path == "/api/catalog":
                self._send_json(owner.api_catalog(query))
            elif path == "/api/payload":
                self._send_json(owner.api_payload(query))
            elif path == "/api/preview-payload":
                self._send_json(owner.api_preview_payload(query))
            elif path == "/api/root":
                self._send_json(owner.api_root(query))
            elif path == "/api/workspace":
                self._send_json(owner.api_workspace(fields=query.workspace_fields))
            elif path == "/api/addons":
                self._send_json(owner.api_addons(rescan=query.flag("rescan")))
            elif path == "/api/shutdown":
                if (guarded_shutdown and "pid" in query.values
                        and query.get("pid") != str(os.getpid())):
                    raise RequestError(409, t("serve.ownerMismatch"))
                self._send_json(owner.api_shutdown())
            elif path.startswith(("/addons/", "/addon-assets/")):
                pinned = path.startswith("/addon-assets/")
                prefix = "/addon-assets/" if pinned else "/addons/"
                relative = path[len(prefix):]
                body, kind = owner.addon_asset(relative, generation=query.get("generation"),
                                               pinned=pinned)
                pieces = unquote(relative).split("/")
                requested = urlsplit("http://" + self.headers.get("Host", ""))
                origin = ("http://" + requested.netloc if requested.hostname in
                          ("localhost", "127.0.0.1", "::1") and requested.port == owner.port
                          else owner.url.rstrip("/"))
                package_url = origin + prefix + "/".join(pieces[:2] if pinned else pieces[:1]) + "/"
                # Browser-only extensions have no direct network, parent DOM, forms,
                # popups, nested frames or native host imports. Packaged JS may compile
                # embedded WebAssembly bytes inside the same opaque frame. This narrow
                # CSP token does not enable JS eval or network loading of modules.
                self._send(body, kind, headers={"Content-Security-Policy":
                    "default-src 'none'; script-src " + package_url + " " + origin + "/web/addon-sdk.js 'unsafe-inline' 'wasm-unsafe-eval'; "
                    "style-src " + package_url + " 'unsafe-inline'; img-src " + package_url + " data:; "
                    "connect-src 'none'; form-action 'none'; base-uri 'none'; "
                    "frame-src 'none'; object-src 'none'; sandbox allow-scripts"})
            elif path.startswith(PREFIX):
                body, kind = owner.assets.blob(path[len(PREFIX):])
                self._send(body, kind)
            elif path == "/favicon.ico":
                # The page carries its own icon; browsers ask anyway - empty, and quietly.
                self.send_response(204)
                self.end_headers()
            else:
                raise RequestError(404, t("serve.noSuchPath", path=path))
        except Exception as exc:  # noqa: BLE001 - HTTP error boundary
            self._failure(exc)

    def _failure(self, exc):
        body = {"error": _message(exc)}
        if hasattr(exc, "code"):
            body["code"] = exc.code
        self._send_json(body, _status_of(exc))

    def _foreign_origin(self):
        origin = self.headers.get("Origin")
        return bool(origin and urlsplit(origin).netloc != self.headers.get("Host")
                    or self.headers.get("Sec-Fetch-Site") == "cross-site")

    def do_POST(self) -> None:  # noqa: N802
        try:
            url = urlsplit(self.path)
            path = url.path
            owner = self.owner
            uploads = {"/api/addons/install": owner.api_addon_install,
                       "/api/addons/update": owner.api_addon_update}
            edits = {"/api/physics/import": owner.api_physics_import,
                     "/api/fields": owner.api_fields,
                     "/api/workspace": lambda body: owner.api_workspace(body, fields=Query(url.query).workspace_fields),
                     "/api/workspace/skeleton": owner.api_skeleton,
                     "/api/workspace/ppb": owner.api_ppb,
                     "/api/addons/enabled": owner.api_addons,
                     "/api/addons/load": owner.api_addon_load}
            uploading = path in uploads
            if not uploading and path not in edits:
                raise RequestError(404, t("serve.noSuchPath", path=path))
            if (self._foreign_origin() or self.headers.get_content_type() !=
                    ("application/zip" if uploading else "application/json")):
                raise RequestError(403, t("workspace.origin"))
            length = int(self.headers.get("Content-Length", "0"))
            limit = (owner.cfg["addonLimits"]["maxArchiveBytes"] if uploading
                     else owner.cfg["workspaceRequestLimit"])
            if length <= 0 or length > int(limit):
                raise RequestError(413, t("workspace.large"))
            if uploading:
                self._send_json(uploads[path](self.rfile.read(length)))
                return

            def bad_constant(value):
                raise ValueError(t("workspace.invalid", field=value))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"), parse_constant=bad_constant,
                                  object_pairs_hook=unique_keys)
            except (UnicodeError, json.JSONDecodeError, DuplicateKey):
                raise ValueError(t("workspace.invalid", field="JSON")) from None
            result = edits[path](body)
            if path == "/api/workspace/skeleton":
                self._send(result, "application/octet-stream")
            else:
                self._send_json(result)
        except Exception as exc:  # noqa: BLE001 - HTTP error boundary
            self._failure(exc)

    # ---- the journal ------------------------------------------------------------------
    def _quiet(self) -> bool:
        # Keep status polls quiet and record changes to the browse root.
        url = urlsplit(getattr(self, "path", "") or "")
        path = _LAUNCHER_ROUTES.get(url.path, url.path)
        return path in ("/api/environment", "/favicon.ico") or (path == "/api/root" and "root=" not in url.query)

    def _write(self, level, text: str) -> None:
        try:
            self.owner.journal.log(level, "%s - %s" % (self.address_string(), text))
        except Exception:                    # noqa: BLE001 - the journal is not the answer's master
            pass

    def log_request(self, code="-", size="-") -> None:
        self._write("debug" if self._quiet() else "info",
                    '"%s" %s %s' % (getattr(self, "requestline", "-"), code, size))

    def log_error(self, fmt, *args) -> None:
        self._write("error", fmt % args)

    def log_message(self, fmt, *args) -> None:
        self._write("info", fmt % args)
