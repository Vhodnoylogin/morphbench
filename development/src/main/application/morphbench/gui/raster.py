"""Orthographic PNG rendering using the same positions, camera and lighting as the viewer."""
from __future__ import annotations

import colorsys
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from PIL import Image

from ..common.mesh import face_vectors, vertex_normals
from ..common.i18n import t

_SAMPLE_BATCH = 131072


class Raster:
    """The rasteriser on top of the facade."""

    def __init__(self, bench):
        self.bench = bench
        self.cfg = bench.cfg

    # ---- colours ----------------------------------------------------------------------
    @staticmethod
    def _bone_palette(count: int) -> np.ndarray:
        """Different bones - visibly different colours. The golden angle around the hue
        circle gives neighbours contrast, not the next shade of the same colour."""
        out = np.zeros((max(count, 1), 3), dtype=np.float32)
        for i in range(max(count, 1)):
            h = (i * 0.61803398875) % 1.0
            s = 0.55 + 0.25 * ((i * 7) % 3) / 2.0
            v = 0.70 + 0.25 * ((i * 5) % 2)
            out[i] = colorsys.hsv_to_rgb(h, s, v)
        return out

    @staticmethod
    def _heat(values: np.ndarray) -> np.ndarray:
        """Grey is zero, then yellow and red. For the size of a shift and for strain."""
        v = np.asarray(values, dtype=np.float32)
        top = float(v.max()) if v.size else 0.0
        share = np.zeros_like(v) if top <= 1e-6 else np.clip(v / top, 0.0, 1.0)
        rgb = np.zeros((v.shape[0], 3), dtype=np.float32)
        rgb[:, 0] = 0.35 + 0.65 * share
        rgb[:, 1] = 0.35 + 0.55 * np.clip(1.6 * share, 0, 1) * (1.0 - 0.85 * share)
        rgb[:, 2] = 0.35 * (1.0 - share)
        return rgb

    def _vertex_colours(self, shape_name: str, count: int) -> np.ndarray | None:
        key = self.bench.vertex_colour_key(shape_name)
        if key is None:
            return None
        if self.bench.view.colouring == "bone":
            shape = self.bench.model.shape(shape_name)
            palette = self._bone_palette(len(shape.bones))
            idx = np.clip(key, 0, max(len(palette) - 1, 0))
            col = palette[idx]
            col[key < 0] = np.array([0.30, 0.30, 0.33], np.float32)
            return col
        return self._heat(key)

    # ---- the geometry of the scene ----------------------------------------------------
    def _collect(self):
        """Every visible shape in one array: vertices, normals, triangles, vertex colours."""
        verts, norms, tris, cols = [], [], [], []
        base = 0
        for name in self.bench.visible_shapes():
            shape = self.bench.model.shape(name)
            if shape.triangle_count == 0:
                continue
            v = self.bench.display_vertices(name)
            c = self._vertex_colours(name, shape.vertex_count)
            verts.append(v)
            norms.append(self.bench.vertex_normals(name))
            tris.append(shape.tris + base)
            cols.append(np.full((shape.vertex_count, 3), 0.72, np.float32) if c is None else c)
            base += shape.vertex_count
        if not verts:
            raise RuntimeError(t("core.nothingToDraw"))
        return (np.vstack(verts), np.vstack(norms), np.vstack(tris), np.vstack(cols))

    # ---- light ------------------------------------------------------------------------
    def _lit(self, normals: np.ndarray) -> np.ndarray:
        """The power of the light on a normal: ambient, plus directional from the side the
        light comes from, plus a fill from the opposite one - so the shadow is not blind."""
        view = self.bench.view
        light = np.asarray(view.light_vector(), dtype=np.float32)
        lam = normals @ light
        return (view.ambient + view.diffuse * np.clip(lam, 0.0, 1.0)
                + view.fill * np.clip(-lam, 0.0, 1.0)).astype(np.float32)

    # ---- drawing ----------------------------------------------------------------------
    def _screen(self, verts: np.ndarray):
        """Vertices in canvas coordinates: right, down, and depth away from the viewer."""
        view = self.bench.view
        w, h = view.width, view.height
        basis = view.basis()
        # The frame - the whole model, the focus sphere or a pan - is the core's decision.
        centre, half = self.bench.framing()
        local = (verts - centre) @ basis.T          # x right, y up, z away from the viewer
        scale = ((min(w, h) * float(self.cfg["frameFill"]))
                 / max(half * 2.0, 1e-3) * view.zoom)
        return (local[:, 0] * scale + w * 0.5,
                h * 0.5 - local[:, 1] * scale,
                local[:, 2])

    @staticmethod
    def _face_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
        n = face_vectors(verts, tris)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)

    def _paint(self, colour: np.ndarray, zbuf: np.ndarray, verts: np.ndarray,
               normals: np.ndarray, tris: np.ndarray, vcols: np.ndarray,
               alpha: float = 1.0) -> None:
        """Triangles onto the canvas with a depth test - one path for the skin and for the
        capsules alike.

        Shading. Smooth - the light is worked out at the vertices and stretched across the
        triangle together with the colour; flat - one power of light per triangle, from its
        own normal. An `alpha` below one blends the colour into what is on the canvas already.
        """
        h, w = zbuf.shape
        sx, sy, depth = self._screen(verts)
        a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
        ax, ay, bx, by, cx, cy = sx[a], sy[a], sx[b], sy[b], sx[c], sy[c]
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

        if str(self.cfg["shading"]) == "flat":
            shade = self._lit(self._face_normals(verts, tris))
        else:
            vcols = vcols * self._lit(normals)[:, None]
            shade = np.ones(tris.shape[0], dtype=np.float32)

        def bounds(p, q, r, size):
            lo = np.floor(np.minimum(np.minimum(p, q), r)).clip(0, size - 1).astype(np.intp)
            hi = np.ceil(np.maximum(np.maximum(p, q), r)).clip(0, size - 1).astype(np.intp)
            return lo, hi - lo + 1

        # Treat the bounding rectangles as one stream of samples. Even a single
        # triangle covering a large canvas can be split across bounded batches.
        x0, widths = bounds(ax, bx, cx, w)
        y0, heights = bounds(ay, by, cy, h)
        offsets = np.r_[0, np.cumsum(np.where(np.abs(area) > 1e-9, widths * heights, 0))]
        total = int(offsets[-1])
        for start in range(0, total, _SAMPLE_BATCH):
            samples = np.arange(start, min(total, start + _SAMPLE_BATCH))
            tri = offsets.searchsorted(samples, side="right") - 1
            row, col = np.divmod(samples - offsets[tri], widths[tri])
            x, y = x0[tri] + col, y0[tri] + row
            dx = x.astype(np.float32) + 0.5 - ax[tri]
            dy = y.astype(np.float32) + 0.5 - ay[tri]
            inv = 1.0 / area[tri]
            u = (dx * (cy[tri] - ay[tri]) - dy * (cx[tri] - ax[tri])) * inv
            v = ((bx[tri] - ax[tri]) * dy - (by[tri] - ay[tri]) * dx) * inv
            keep = (u >= 0) & (v >= 0) & (u + v <= 1.0)
            if not keep.any():
                continue
            x, y, tri, u, v = x[keep], y[keep], tri[keep], u[keep], v[keep]
            s = 1.0 - u - v
            z = s * depth[a[tri]] + u * depth[b[tri]] + v * depth[c[tri]]
            pixel = y * w + x
            # Stable order preserves the first depth tie. For translucent capsules
            # blend one layer per pixel at a time in the original triangle order.
            blend = float(alpha) < 1.0
            order = pixel.argsort(kind="stable") if blend else np.lexsort((z, pixel))
            keys = pixel[order]
            layer = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
            while layer.size:
                i = order[layer]
                i = i[z[i] < zbuf[y[i], x[i]]]
                k = tri[i]
                base = (s[i, None] * vcols[a[k]] + u[i, None] * vcols[b[k]] + v[i, None] * vcols[c[k]])
                rgb = np.clip(base * shade[k, None], 0.0, 1.0)
                dst = y[i], x[i]
                zbuf[dst] = z[i]
                colour[dst] = colour[dst] * (1.0 - alpha) + rgb * alpha if blend else rgb
                if not blend:
                    break
                layer = layer[layer + 1 < len(keys)]
                layer = layer[keys[layer] == keys[layer + 1]] + 1

    def image(self) -> Image.Image:
        from PIL import Image

        view = self.bench.view
        w, h = view.width, view.height
        verts, normals, tris, vcols = self._collect()

        bg = np.array(self.cfg["background"], dtype=np.float32) / 255.0
        colour = np.broadcast_to(bg, (h, w, 3)).copy()
        zbuf = np.full((h, w), np.inf, dtype=np.float32)
        self._paint(colour, zbuf, verts, normals, tris, vcols)

        if view.colliders and self.bench.has_skeleton():
            self._overlay_colliders(colour)
        return Image.fromarray((colour * 255.0).astype(np.uint8), mode="RGB")

    def _overlay_colliders(self, colour: np.ndarray) -> None:
        """The capsules over the body - half transparent, with a depth of their own.

        The point of the transparency is that both shells are seen at once: where a capsule
        lies inside the body it shows through the skin, and where it pokes out it lands
        straight on the background and catches the eye. That is why the capsules do NOT
        write into the shared depth buffer - they would otherwise hide the very thing we
        want to compare them with. The bumper is laid down only when asked for: it is four
        times the size of any part of the body.
        """
        view = self.bench.view
        chunks = [self.bench.collider_mesh()]
        if view.bumper:
            chunks.append(self.bench.bumper_mesh())
        alpha = float(self.cfg["colliderOpacity"])
        tint = np.array(self.cfg["colliderColour"], dtype=np.float32) / 255.0
        for verts, tris in chunks:
            if tris.shape[0] == 0:
                continue
            own = np.full(colour.shape[:2], np.inf, dtype=np.float32)
            self._paint(colour, own, verts, vertex_normals(verts, tris), tris,
                        np.broadcast_to(tint, verts.shape), alpha)

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.image().save(path)
        return path

    def contact_sheet(self, out_dir, views=None, prefix="view") -> list[Path]:
        """Several views one after another - the usual way of seeing what came out."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        names = list(views) if views else self.bench.view.preset_names()
        saved = []
        for name in names:
            self.bench.preset(name)
            saved.append(self.save(out_dir / ("%s-%s.png" % (prefix, name))))
        return saved
