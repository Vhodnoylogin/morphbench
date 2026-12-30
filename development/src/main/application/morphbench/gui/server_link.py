"""Client of the loopback server, including launcher handover."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from ..common.i18n import t
from .request import RequestError, SERVER_NAME, dial_host


class ServerLink:
    """The client side: is a server alive at this address, and is it ours.

    The launch needs it: `mb.py serve` first asks whether a server is up already, and if it
    is, does not raise a second one but hands it the root and opens the page. From inside
    MO2 that is the handing over of the path: the process MO2 started sees the game's Data
    through usvfs and names it to the server.
    """

    def __init__(self, host: str, port: int, timeout: float = 2.0):
        self.host = dial_host(host)
        self.port = int(port)
        self.timeout = float(timeout)
        # No proxy: the address is local, and the environment variables could send it out.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @property
    def url(self) -> str:
        return "http://%s:%d/" % (self.host, self.port)

    def _get(self, path: str) -> dict:
        with self._opener.open(self.url.rstrip("/") + path, timeout=self.timeout) as r:
            if not str(r.headers.get("Server", "")).startswith(SERVER_NAME):
                raise RequestError(502, t("serve.notMorphbench", url=self.url))
            return json.loads(r.read().decode("utf-8"))

    def probe(self) -> str:
        """`free` - the port is free, `ours` - our server is there, `busy` - another program,
        `slow` - there is a connection but no answer in the time allowed: who is there
        cannot be told."""
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout):
                pass
        except OSError:
            return "free"
        try:
            self._get("/api/environment")
        except urllib.error.URLError as e:
            return "slow" if isinstance(e.reason, (TimeoutError, socket.timeout)) else "busy"
        except (TimeoutError, socket.timeout):
            return "slow"
        except Exception:  # noqa: BLE001 - any answer that is not ours means another program
            return "busy"
        return "ours"

    def environment(self) -> dict:
        """The environment of the running server: is it under MO2 and what root it has."""
        return self._get("/api/environment")

    def _call(self, path: str) -> dict:
        """A request to the server; its refusal is a RequestError with the server's code and
        text."""
        try:
            return self._get(path)
        except urllib.error.HTTPError as e:
            try:
                message = json.loads(e.read().decode("utf-8")).get("error") or str(e)
            except Exception:  # noqa: BLE001
                message = str(e)
            raise RequestError(e.code, message) from None

    def set_root(self, root) -> dict:
        """Hand the browse root to the server. A refusal of the server is a RequestError
        with its text."""
        return self._call("/api/root?" + urllib.parse.urlencode({"root": str(root)}))

    def root(self) -> dict:
        """The server's root and the number of meshes under it."""
        return self._call("/api/root")

    def shutdown(self) -> dict:
        """Ask the server to stop."""
        return self._call("/api/shutdown")

    def status(self) -> dict:
        """In one dictionary: is the port free, is the server ours, what it knows about
        itself. `state` is free, ours or busy; the rest is filled in for ours only."""
        state = self.probe()
        out = {"state": state, "url": self.url, "insideMo2": None, "root": None, "meshes": None}
        if state == "ours":
            env = self.environment()
            out["insideMo2"] = env.get("insideMo2")
            out["dataRoot"] = env.get("dataRoot")
            try:
                out.update(self.root())
            except Exception:  # noqa: BLE001 - the root is not required for the state
                out["root"] = env.get("root")
        return out

    def open_page(self, mode=None) -> None:
        webbrowser.open(self.url + ("?mode=" + urllib.parse.quote(str(mode)) if mode else ""))
