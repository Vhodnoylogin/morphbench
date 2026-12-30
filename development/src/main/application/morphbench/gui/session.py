"""Display state and camera commands shared by the CLI, rasterizer and web client."""
from __future__ import annotations

import numpy as np

from ..common.bounds import rounded_point
from ..common.mesh import vector_lengths, vertex_rows
from ..common.i18n import t
from ..common.model import sphere_of
from ..morphs import _offset_rows


class ViewSession:
    # ---- colouring keys: numbers, not colours -----------------------------------------
    def bone_key(self, shape_name: str) -> np.ndarray:
        """The number of the dominant bone of every vertex; -1 where there are no weights."""
        self._require()
        return self.model.shape(shape_name).dominant_bone()

    def morph_key(self, shape_name: str, morph: str) -> np.ndarray:
        """How far this morph moves each vertex; zero where it does not touch it."""
        self._require()
        shape = self.model.shape(shape_name)
        out = np.zeros(shape.vertex_count, dtype=np.float32)
        m = self.morph_set.get(shape_name, morph) if self.morph_set else None
        if m is not None and not m.is_empty:
            keep = _offset_rows(m.indices, shape.vertex_count)
            out[m.indices[keep]] = vector_lengths(m.offsets[keep])
        return out

    def strain_key(self, shape_name: str, morph: str) -> np.ndarray:
        """The largest edge strain at each vertex under this morph."""
        self._require()
        if self.analyzer is None:
            return np.zeros(self.model.shape(shape_name).vertex_count, dtype=np.float32)
        return self.analyzer.vertex_strain(shape_name, morph)

    def vertex_colour_key(self, shape_name: str) -> np.ndarray | None:
        """The key a presenter paints the vertices by - a number, not a colour.

        `bone` is the number of the vertex's dominant bone; `morph` is whether the chosen
        slider moves it; `strain` is the largest edge strain at the vertex. Turning that into
        a colour is a presenter's job.
        """
        self._require()
        mode = self.view.colouring
        if mode == "shade":
            return None
        if mode == "bone":
            return self.bone_key(shape_name)
        if self.morph_set is None or not self.view.highlight_morph:
            return np.zeros(self.model.shape(shape_name).vertex_count, dtype=np.float32)
        if mode == "morph":
            return self.morph_key(shape_name, self.view.highlight_morph)
        return self.strain_key(shape_name, self.view.highlight_morph)

    # ---- the view state: the same methods a future button will press ------------------
    def orbit(self, d_yaw: float, d_pitch: float) -> dict:
        return self.view.orbit(d_yaw, d_pitch).as_dict()

    def look(self, yaw: float, pitch: float) -> dict:
        return self.view.look(yaw, pitch).as_dict()

    def preset(self, name: str) -> dict:
        return self.view.preset(name).as_dict()

    def preset_name(self) -> str | None:
        """Name of the view from the settings that the camera matches, or None."""
        return self.view.preset_name()

    def zoom(self, factor: float) -> dict:
        return self.view.set_zoom(factor).as_dict()

    def resize(self, width: int, height: int) -> dict:
        """The size of the frame in pixels - view state as well, not a presenter's own
        business."""
        return self.view.resize(width, height).as_dict()

    def zoom_at(self, factor: float, fx: float, fy: float) -> dict:
        """Zoom towards the point under the cursor: `fx`, `fy` are its position from the
        centre of the frame, in fractions of half the shorter side of the canvas (right and
        up). The frame is worked out right here, so that the point is taken from the frame
        that is on the screen."""
        self.framing()
        return self.view.zoom_at(factor, fx, fy).as_dict()

    # ---- light: view state as well ----------------------------------------------------
    def light_follow_camera(self, on: bool) -> dict:
        return self.view.light_follow_camera(on).as_dict()

    def light_direction(self, x: float, y: float, z: float) -> dict:
        return self.view.light_direction(x, y, z).as_dict()

    def light_power(self, ambient: float | None = None, diffuse: float | None = None,
                    fill: float | None = None) -> dict:
        return self.view.light_power(ambient, diffuse, fill).as_dict()

    def light_reset(self) -> dict:
        """The light as the settings have it."""
        return self.view.light_reset().as_dict()

    def light_vector(self) -> list[float]:
        """Unit vector towards the light in world coordinates, for the camera as it stands."""
        return [float(x) for x in self.view.light_vector()]

    def pan(self, dx: float, dy: float) -> dict:
        """Shift the frame along the axes of the screen - right and up - in the units of the
        model."""
        return self.view.set_pan(dx, dy).as_dict()

    def pan_by(self, dx: float, dy: float) -> dict:
        return self.view.pan_by(dx, dy).as_dict()

    def colour_by(self, mode: str, morph: str | None = None) -> dict:
        return self.view.colour_by(mode, morph).as_dict()

    def only(self, names) -> dict:
        return self.view.only(names).as_dict()

    def show_all(self) -> dict:
        return self.view.show_all().as_dict()

    def hide(self, name: str) -> dict:
        """Hide one shape. The core keeps "everything is visible" as None, and `ViewState`
        does not know the names of the shapes, so the list of visible ones is spelled out
        here."""
        self._require()
        if self.view.visible is None:
            self.view.only(self.model.shape_names())
        return self.view.hide(name).as_dict()

    def show(self, name: str) -> dict:
        """Show one shape, leaving the rest as they are."""
        self._require()
        return self.view.show(name).as_dict()

    def view_state(self, precise: bool = False) -> dict:
        """The view state; `precise` gives the numbers unrounded, for a layer that builds its
        frame from them and has to agree with the rasteriser to the last digit."""
        return self.view.as_dict(precise)

    # ---- aiming the camera: looking at a body part, not at the whole model ------------
    def focus_bone(self, needle: str, shape: str | None = None) -> dict:
        """Look at a bone: the exact name, or a substring with no regard to case ("Finger" is
        every finger). The extent is taken from the vertices those bones hold."""
        self._require()
        pts = self.model.bone_points(needle, exact=True, shape=shape)
        if pts.shape[0] == 0:
            pts = self.model.bone_points(needle, exact=False, shape=shape)
        if pts.shape[0] == 0:
            raise KeyError(t("core.noBoneMatches", needle=needle))
        centre, radius = sphere_of(pts)
        return self.view.focus_on(centre, radius, "bone:" + needle).as_dict()

    def _morph_points(self, morph: str) -> np.ndarray | None:
        """Use the same clipped cloud for an explicit focus and the camera target list."""
        chunks = []
        for shape_name, m in self.morph_set.for_morph(morph).items():
            if m.is_empty or shape_name not in self.model.shapes:
                continue
            s = self.model.shape(shape_name)
            indices = m.indices[_offset_rows(m.indices, s.vertex_count)]
            chunks.append(vertex_rows(s.verts, indices))
        if not chunks:
            return None
        return chunks[0] if len(chunks) == 1 else np.vstack(chunks)

    def focus_morph(self, morph: str) -> dict:
        """Look at the region this slider moves, across every shape of the mesh."""
        self._require_morphs()
        points = self._morph_points(morph)
        if points is None:
            raise KeyError(t("core.morphMovesNothing", morph=morph))
        centre, radius = sphere_of(points)
        return self.view.focus_on(centre, radius, "morph:" + morph).as_dict()

    def focus_shape(self, name: str) -> dict:
        """Look at one shape of the mesh, whole."""
        self._require()
        centre, radius = self.model.shape(name).sphere()
        return self.view.focus_on(centre, radius, "shape:" + name).as_dict()

    def focus_sphere(self, x: float, y: float, z: float, radius: float) -> dict:
        """Replay a saved view's unnamed focus in model coordinates."""
        self._require()
        limit = float(np.finfo(np.float32).max)
        if not (0 < radius <= limit and all(abs(value) <= limit for value in (x, y, z))):
            raise ValueError(t("view.badFocusSphere"))
        return self.view.focus_on((x, y, z), radius).as_dict()

    def focus_all(self) -> dict:
        """Take in the whole model again."""
        return self.view.focus_all().as_dict()

    def focus_targets(self, precise: bool = False) -> dict:
        """Every target to aim at, as numbers - the centre and radius of each bone, morph and
        shape. That is enough for a presenter to aim the camera without going back to the
        core. Targets without a single vertex are left out - `focus_*` cannot aim at them
        either. `precise` gives the numbers unrounded: that is how the page's frame comes out
        the same as the PNG."""
        self._require()

        def entry(name, pts):
            centre, radius = sphere_of(pts)
            return {"name": name, "centre": centre.tolist() if precise else rounded_point(centre, 2),
                    "radius": radius if precise else round(radius, 2)}

        bones = []
        for b in self.model.bone_names():
            pts = self.model.bone_points(b, exact=True)
            if pts.shape[0]:
                bones.append(entry(b, pts))
        morphs = []
        if self.morph_set is not None:
            for morph in self.morph_set.names():
                points = self._morph_points(morph)
                if points is not None:
                    morphs.append(entry(morph, points))
        shapes = [entry(n, shape.verts) for n in self.model.shape_names()
                  if (shape := self.model.shape(n)).vertex_count]
        return {"bones": bones, "morphs": morphs, "shapes": shapes}
