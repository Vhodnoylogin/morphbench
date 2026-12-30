# Browser assets

[Русский](README.ru.md)

`page.html` and `style.css` define the page. `addon-sdk.js` is the public entry for
plugin authors. Application scripts live with their [domain modules](../morphbench/README.md).
`morphbench/gui/assets.py` maps each public `/web/js/<name>.js` URL to a specific file
in `SOURCES`. This ordered map supplies `PageAssets.SCRIPTS` for both the local server
and the self-contained HTML export. Classic scripts can also run from `file://`.
The viewer needs no external requests or fonts.
The server joins the same sources into `/web/viewer.js` and `/web/viewer.css` at request time.

`gui/web.py` builds the payload. `gui/bench.js` mirrors facade operations and
`gui/app.js` routes user commands through `App.invoke`. In `common/core.js`, keep
`rnd`, `Palette.hsvToRgb` and `vertexNormals` compatible with Python rounding,
`colorsys.hsv_to_rgb` and `common.model.vertex_normals`. The PNG renderer uses
Pillow. The browser renderer uses WebGL2.
