from __future__ import annotations

import sys

from .i18n import t
from .sink import Sink


class StreamSink(Sink):
    """A stream: the pipe back to the launcher window, or a console.

    A console on a legacy code page chokes on anything but its own alphabet, so an encoding
    failure is not a failure of the sink - it is a reason to write the same line with
    replacements. A broken pipe (the window is gone) is a real failure, and the journal
    handles it.
    """

    __slots__ = ("stream",)

    def __init__(self, stream=None, level="info"):
        super().__init__(level)
        self.stream = stream

    def _target(self):
        # sys.stderr is taken at write time, not at construction: tests replace it.
        return self.stream if self.stream is not None else sys.stderr

    def emit(self, line: str) -> None:
        target = self._target()
        if target is None:
            raise OSError(t("journal.noStream"))
        try:
            target.write(line + "\n")
        except UnicodeEncodeError:
            target.write(line.encode("ascii", "replace").decode("ascii") + "\n")
        target.flush()
