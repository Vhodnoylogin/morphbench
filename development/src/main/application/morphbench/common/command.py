"""CLI command registration and the shared mesh arguments."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass

from .i18n import t


MESH_REQUIRED = "required"
MESH_OPTIONAL = "optional"
MESH_NONE = "none"


@dataclass(slots=True, eq=False)
class Command:
    """A named CLI operation with a shared mesh preamble and ordered arguments."""

    name: str
    help_key: str
    handler: Callable
    mesh: str = MESH_REQUIRED
    args: tuple = ()

    def __post_init__(self):
        self.args = tuple(self.args)

    def add_to(self, sub) -> None:
        parser = sub.add_parser(self.name, help=t(self.help_key))
        if self.mesh != MESH_NONE:
            parser.add_argument("nif", nargs=None if self.mesh == MESH_REQUIRED else "?")
            parser.add_argument("--tri")
            parser.add_argument("--skeleton", help=t("cli.opt.top.skeleton"))
            parser.add_argument("--hkx", help=t("cli.opt.top.hkx"))
            parser.add_argument("--respect-file-visibility", action="store_true", help=t("cli.opt.top.fileVisibility"))
            parser.add_argument("--show-file-hidden", action="store_true", help=t("cli.opt.top.fileHidden"))
            self._json(parser)
        arguments = parser.add_mutually_exclusive_group() if self.name == "addons" else parser
        for arg in self.args:
            arg.add_to(arguments)
        if self.mesh == MESH_NONE:
            # Keep --json last in help for commands without a mesh preamble.
            self._json(parser)
        parser.set_defaults(func=self.handler)

    @staticmethod
    def _json(parser) -> None:
        # No default: otherwise --json put BEFORE the name of the command would be wiped.
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
