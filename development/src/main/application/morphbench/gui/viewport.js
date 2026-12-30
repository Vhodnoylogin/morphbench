"use strict";

// Drawing helpers shared by the main workspace and independent preview surfaces.
// Geometry, camera and colouring keys still come through the facade; these helpers
// only transfer its answers to a renderer or translate canvas input coordinates.
const ViewportDrawing = {
  refreshPositions(bench, renderer) {
    for (const name of bench.shape_names()) {
      const shape = bench.shape(name);
      bench.vertex_normals(name);
      renderer.setPositions(shape, bench.display_vertices(name));
      renderer.setNormals(shape);
    }
  },
  refreshColours(bench, renderer) {
    for (const name of bench.shape_names()) {
      const shape = bench.shape(name);
      if (!shape.triCount) continue;
      const key = bench.vertex_colour_key(name);
      let colours;
      if (key === null) {
        colours = new Float32Array(shape.count * 3).fill(Palette.SHADE);
      } else if (bench.view.colouring === "bone") {
        const palette = Palette.bones(shape.boneNames.length), last = Math.max(shape.boneNames.length - 1, 0);
        colours = new Float32Array(shape.count * 3);
        for (let i = 0; i < shape.count; i++) {
          const bone = key[i];
          const offset = clamp(bone, 0, last) * 3;
          if (bone < 0) colours.set(Palette.NO_BONE, i * 3);
          else for (let c = 0; c < 3; c++) colours[i * 3 + c] = palette[offset + c];
        }
      } else {
        colours = Palette.heat(key);
      }
      renderer.setColours(shape, colours);
    }
  },
  // Account for independent rounding of the two dimensions of the WebGL buffer.
  pixels(canvas, rect=canvas.getBoundingClientRect()) {
    const ratio = window.devicePixelRatio || 1;
    return [rect.width ? canvas.width / rect.width : ratio, rect.height ? canvas.height / rect.height : ratio];
  },
  units(surface, dx, dy) {
    const [x, y] = this.pixels(surface.canvas);
    return [dx * x / surface.scale, -dy * y / surface.scale];
  },
  bind(surface, {target=surface.canvas, press, reset}) {
    const {canvas, bench} = surface, removers = [];
    let drag = null;
    const on = (element, name, fn, options) => {
      element.addEventListener(name, fn, options);
      removers.push(()=>element.removeEventListener(name, fn, options));
    };
    function stop(event) {
      if (!drag || (event && event.pointerId !== drag.pointerId)) return;
      const {pointerId} = drag;
      drag = null;
      if (canvas.style) canvas.style.cursor = "";
      try { canvas.releasePointerCapture(pointerId); } catch (_) { /* already released */ }
    }
    function begin(event, move) {
      if (drag && drag.pointerId !== event.pointerId) return false;
      event.preventDefault();
      drag = {pointerId:event.pointerId, x:event.clientX, y:event.clientY, move};
      try { canvas.setPointerCapture(event.pointerId); } catch (_) { /* track events inside target */ }
      return true;
    }
    const pan = (dx, dy) => {
      const [x, y] = this.units(surface, dx, dy);
      surface.invoke("pan_by", rnd(x, 3), rnd(y, 3));
    };
    const orbit = (dx, dy) => {
      const k = bench.settings.orbitSensitivity;
      surface.invoke("orbit", rnd(dx * k, 2), rnd(dy * k, 2));
    };
    on(canvas, "contextmenu", e=>e.preventDefault());
    on(canvas, "pointerdown", e=>{
      if (surface.disposed || (drag && drag.pointerId !== e.pointerId) || press?.(e)) return;
      if (e.button === 0 || e.button === 2) begin(e, e.button === 0 ? orbit : pan);
    });
    on(target, "pointermove", e=>{
      if (!drag || drag.pointerId !== e.pointerId) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.x = e.clientX; drag.y = e.clientY;
      drag.move(dx, dy, stop);
    });
    for (const name of ["pointerup", "pointercancel"]) on(target, name, stop);
    on(canvas, "lostpointercapture", stop);
    if (target === window) on(window, "blur", ()=>stop());
    on(canvas, "wheel", e=>{
      e.preventDefault();
      const rect = canvas.getBoundingClientRect(), [x, y] = ViewportDrawing.pixels(canvas, rect);
      const half = Math.min(canvas.width, canvas.height) / 2;
      const zoom = bench.view.zoom * Math.exp(-e.deltaY * bench.settings.wheelZoomRate);
      surface.invoke("zoom_at", rnd(zoom, 3), rnd(((e.clientX - rect.left)*x - canvas.width/2)/half, 3),
                     rnd((canvas.height/2 - (e.clientY - rect.top)*y)/half, 3));
    }, {passive:false});
    on(canvas, "dblclick", reset);
    return {begin, dispose() { stop(); for (const remove of removers) remove(); }};
  }
};
