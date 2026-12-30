from __future__ import annotations

from .sink import Sink


class ListSink(Sink):
    """A sink into memory: for the tests, and for presenters that draw the journal
    themselves."""

    __slots__ = ("lines", "limit")

    def __init__(self, level="debug", limit: int = 1000):
        super().__init__(level)
        self.lines: list[str] = []
        self.limit = int(limit)

    def emit(self, line: str) -> None:
        self.lines.append(line)
        if len(self.lines) > self.limit:
            del self.lines[:-self.limit]
