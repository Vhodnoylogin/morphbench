"""One localizable CLI option."""
from __future__ import annotations

from .i18n import t


class Arg:
    """One argparse declaration. Help lookup is deferred until parser construction."""

    __slots__ = ("flags", "help_key", "options")

    def __init__(self, *flags, help_key: str | None = None, **options):
        self.flags = flags
        self.help_key = help_key
        self.options = options

    def add_to(self, parser) -> None:
        options = dict(self.options)
        if self.help_key:
            options["help"] = t(self.help_key)
        parser.add_argument(*self.flags, **options)
