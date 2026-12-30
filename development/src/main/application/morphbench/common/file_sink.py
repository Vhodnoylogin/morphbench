from __future__ import annotations

from pathlib import Path

from .sink import Sink


class FileSink(Sink):
    """A file next to the settings. Opened on the first write and kept open: the server
    runs for hours, and reopening the file for every line buys nothing."""

    __slots__ = ("path", "_handle")

    def __init__(self, path, level="debug"):
        super().__init__(level)
        self.path = Path(path)
        self._handle = None

    def emit(self, line: str) -> None:
        if self._handle is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._handle = open(self.path, "a", encoding="utf-8")
        self._handle.write(line + "\n")
        self._handle.flush()

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
