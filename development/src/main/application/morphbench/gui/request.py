"""Loopback query parameters."""
from __future__ import annotations

from urllib.parse import parse_qs

from ..common.i18n import t
from .request_error import RequestError


# Keep the legacy Russian "yes" spelling in links in every UI language.
_TRUE = ("1", "true", "yes", "on", "\u0434\u0430")
#: The signature in the Server: header - `ServerLink` tells our own server from another
#: program on the same port by it.
SERVER_NAME = "morphbench/1"
#: The "listen on every interface" addresses: such an address cannot be dialled - Windows
#: answers WSAEADDRNOTAVAIL - so a server on one of them is reached over loopback.
_WILDCARD = ("0.0.0.0", "", "::", "*")


def dial_host(host) -> str:
    """The address the server is reached at when it listens on `host`."""
    host = str(host or "").strip()
    return "127.0.0.1" if host in _WILDCARD else host


class Query:
    """A parsed query string: the root, the key of the entry, the flags. Every value is the
    last of the repeated ones, an empty one counts as absent."""

    def __init__(self, raw: str):
        params = parse_qs(raw, keep_blank_values=True)
        self.values = {k: v[-1] for k, v in params.items()}
        self._fields = params.get("fields", [None])

    @property
    def workspace_fields(self):
        if len(self._fields) != 1:
            raise ValueError(t("workspace.invalid", field="fields"))
        return self._fields[0]

    def get(self, key: str, default=None):
        value = self.values.get(key)
        return default if value is None or value == "" else value

    def flag(self, key: str) -> bool:
        return str(self.get(key, "0")).strip().lower() in _TRUE

    @property
    def root(self) -> str | None:
        """The browse folder from the request, or None - the server's root."""
        return self.get("root")

    @property
    def key(self):
        """What to open: the number of the entry (`index`) or its name (`name`); None -
        nothing."""
        index = self.get("index")
        if index is not None:
            try:
                return int(index)
            except ValueError:
                raise RequestError(400, t("serve.indexNotANumber", value=index))
        return self.get("name")
