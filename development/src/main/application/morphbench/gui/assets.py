"""Read the same ordered set of browser assets for live and standalone pages."""
from __future__ import annotations

import re
from pathlib import Path

from ..common.i18n import t

#: Where the page's files live: one folder beside the code, mirrored into the release.
FOLDER = Path(__file__).resolve().parents[2] / "web"
#: The path the server offers them under. Absolute, so a page opened with a query
#: (`/?root=...`) asks for the same file as one opened at the root.
PREFIX = "/web/"

# Maintain one ordered, finite mapping. HTTP callers never supply a module path.
MODEL_SOURCES = (
    "common/core.js",
    "common/documents.js",
    "morphs/shapes.js",
    "morphs/shape_buffer.js",
    "morphs/strain.js",
    "physics/havok/collider_mesh.js",
    "gui/view.js",
    "slots/placements.js",
    "slots/body_slots.js",
    "gui/bench.js",
    "gui/viewport.js",
)
SOURCES = {"js/" + Path(path).name: path for path in (
    *MODEL_SOURCES,
    "physics/common/geometry.js",
    "physics/cbpc/contact.js",
    "physics/fsmp/limits.js",
    "physics/physics_workspace.js",
    "physics/havok/capsules.js",
    "physics/editor.js",
    "plugins/addon_session.js",
    "gui/render.js",
    "morphs/field_projection.js",
    "morphs/field_pane.js",
    "morphs/field_view.js",
    "morphs/field_controls.js",
    "morphs/field_project.js",
    "morphs/field_studio.js",
    "plugins/addon_previews.js",
    "slots/slots_panel.js",
    "gui/workspace_ui.js",
    "morphs/sliders.js",
    "gui/panel.js",
    "physics/havok/ppb_motion_view.js",
    "physics/havok/ppb_panel.js",
    "gui/skeleton_panel.js",
    "physics/editor_panel.js",
    "gui/app.js",
    "plugins/addon_fields.js",
    "plugins/addon_preview_host.js",
    "plugins/addon_exports.js",
    "plugins/addons.js",
    "gui/boot.js",
)}


class PageAssets:
    """The files the page is made of, and the two ways of putting them together."""

    #: The markup, with `__MB_*` placeholders for everything that varies.
    MARKUP = "page.html"
    #: Styles, in cascade order.
    STYLES = ("style.css", "fields.css")
    #: Scripts, in load order. Order matters at boot only: `core.js` defines the data and
    #: the texts, `boot.js` starts the page, and everything in between is classes that are
    #: not touched until then.
    SCRIPTS = tuple(SOURCES)
    BUNDLES = {"viewer.js": SCRIPTS, "viewer.css": STYLES}
    #: What to tell the browser a file is. Anything not listed is not served at all -
    #: the folder holds the page, not a file store.
    TYPES = {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
    }

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder is not None else FOLDER

    # ---- files ------------------------------------------------------------------------
    def path(self, name: str) -> Path:
        """The file behind a name, and never anything outside the folder.

        The name arrives from a request in the linked case, so it is checked rather than
        trusted: `..`, a drive letter or a leading slash must not be able to walk out of
        the page's own folder.
        """
        if self.folder == FOLDER and name in SOURCES:
            root = FOLDER.parent / "morphbench"
            path = (root / SOURCES[name]).resolve()
            if not path.is_relative_to(root) or path.suffix != ".js":
                raise FileNotFoundError(t("assets.outside", name=name))
            return path
        wanted = (self.folder / str(name).lstrip("/\\")).resolve()
        home = self.folder.resolve()
        if wanted != home and home not in wanted.parents:
            raise FileNotFoundError(t("assets.outside", name=name))
        return wanted

    def read(self, name: str) -> str:
        path = self.path(name)
        if not path.is_file():
            raise FileNotFoundError(t("assets.missing", name=name, folder=str(self.folder)))
        return path.read_text(encoding="utf-8")

    def blob(self, name: str) -> tuple[bytes, str]:
        """Serve the two fixed bundles, preserving the original file and SDK URLs."""
        if name in self.BUNDLES:
            return self.bundle(name).encode("utf-8"), self.TYPES[Path(name).suffix]
        path = self.path(name)
        kind = self.TYPES.get(path.suffix.lower())
        if kind is None or not path.is_file():
            raise FileNotFoundError(t("assets.missing", name=name, folder=str(self.folder)))
        return path.read_bytes(), kind

    def files(self) -> list[str]:
        """Everything the page is made of, in the order it is put together."""
        return [self.MARKUP, *self.STYLES, *self.SCRIPTS]

    # ---- the page ---------------------------------------------------------------------
    def bundle(self, name):
        """Share order, whitespace and refresh behaviour with standalone output."""
        return "\n".join(self.read(item).rstrip("\n") for item in self.BUNDLES[name])

    def styles(self, linked: bool) -> str:
        if linked:
            return f'<link rel="stylesheet" href="{PREFIX}viewer.css">'
        return f"<style>\n{self.bundle('viewer.css')}\n</style>"

    def scripts(self, linked: bool) -> str:
        if linked:
            return f'<script src="{PREFIX}viewer.js"></script>'
        return f"<script>\n{self.bundle('viewer.js')}\n</script>"

    def page(self, fields: dict, linked: bool = False) -> str:
        """Replace markup tokens once. Never scan inserted model, script or text content."""
        values = dict(fields, __MB_STYLES__=self.styles(linked), __MB_SCRIPTS__=self.scripts(linked))
        return re.sub(r"__MB_[A-Z_]+?__", lambda m: values.get(m[0], m[0]), self.read(self.MARKUP))
