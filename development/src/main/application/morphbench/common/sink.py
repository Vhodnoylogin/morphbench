from __future__ import annotations

from .i18n import t


LEVELS = {"debug": 10, "info": 20, "warn": 30, "error": 40}
_NAMES = {v: k for k, v in LEVELS.items()}


def level_of(level) -> int:
    """A level as a number: a name from `LEVELS`, or a number already. An unknown name is
    refused at once rather than silently swallowing records."""
    if isinstance(level, (int, float)):
        return int(level)
    key = str(level).strip().lower()
    if key not in LEVELS:
        raise ValueError(t("journal.badLevel", level=level, known=", ".join(LEVELS)))
    return LEVELS[key]


def level_name(level) -> str:
    value = level_of(level)
    return _NAMES.get(value, str(value))


class Sink:
    """A sink: a threshold and a place. Failure takes this one sink out of service.

    A subclass overrides `emit`; it need not catch anything - the journal does that and
    marks the sink as dropped out.
    """

    __slots__ = ("level", "failure")

    def __init__(self, level="info"):
        self.level = level_of(level)
        self.failure: str | None = None      # why it dropped out; None while alive

    @property
    def alive(self) -> bool:
        return self.failure is None

    def accepts(self, level) -> bool:
        return self.alive and level_of(level) >= self.level

    def emit(self, line: str) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def __repr__(self) -> str:
        return "%s(%s%s)" % (type(self).__name__, level_name(self.level),
                             "" if self.alive else ", down: %s" % self.failure)
