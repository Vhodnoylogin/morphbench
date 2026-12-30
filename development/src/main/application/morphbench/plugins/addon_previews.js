"use strict";

// A host-owned canvas, never an add-on-owned iframe or another whole App. Each
// surface owns its facade, GPU context, input state and scheduled render work.
class AddonPreviewSurface {
  constructor(container, payload, options = {}) {
    this.disposed = false;
    this.renderer = null;
    this.observer = null;
    this.pendingDraw = null;
    this.scale = 1;
    this.onCameraChange = options.onCameraChange || null;
    this.element = el("section", {class:"addon-preview-surface"});
    const caption = payload.names.nif || payload.names.skeleton || T.noMesh;
    this.element.appendChild(el("h3", {class:"addon-preview-caption", text:caption}));
    this.canvas = el("canvas", {class:"addon-preview-canvas", "aria-label":caption, role:"img", tabindex:"0"});
    this.element.appendChild(this.canvas);
    try {
      this.bench = new BenchMirror(payload);
      // This preview surface renders body geometry. Capsule/node-only NIFs need
      // the ordinary collider workspace rather than a successful blank canvas.
      if (!this.bench.shape_names().some((name) => {
        const shape = this.bench.shape(name);
        return shape.count > 0 && shape.triCount > 0;
      })) throw Object.assign(Error(T.addonPreviewMesh), {code:"noMesh"});
      this.bench.workspace_mode("morphs");
      this.renderer = new Renderer(this.canvas, this.bench.settings);
      for (const name of this.bench.shape_names()) this.renderer.upload(this.bench.shape(name));
      this.refreshPositions();
      this.refreshColours();
      this.pointer = ViewportDrawing.bind(this, {
        target:window, reset:()=>this.invoke("addon_set_view", {pan:[0, 0], zoom:1})
      });
      container.appendChild(this.element);
      this.observer = new ResizeObserver(() => this.requestDraw());
      this.observer.observe(this.element);
      this.draw();
    } catch (error) {
      this.dispose();
      throw error;
    }
  }
  refreshPositions() { ViewportDrawing.refreshPositions(this.bench, this.renderer); }
  refreshColours() { ViewportDrawing.refreshColours(this.bench, this.renderer); }
  cameraKey(state) {
    // Viewport dimensions and derived lighting are not new camera gestures.
    return JSON.stringify([state.yaw, state.pitch, state.zoom, state.pan, state.preset, state.focus]);
  }
  invoke(method, ...args) { return this.perform(method, args, true); }
  invokeSilent(method, ...args) { return this.perform(method, args, false); }
  perform(method, args, notify) {
    if (this.disposed) throw Object.assign(Error(T.addonFailure), {code:"closedPreview"});
    const before = this.bench.addon_view().state;
    const result = this.bench[method](...args);
    if (["set_slider", "set_sliders", "reset_sliders", "addon_set_morphs", "addon_reset_morphs"].includes(method)) this.refreshPositions();
    if (method === "colour_by") this.refreshColours();
    this.requestDraw();
    const after = this.bench.addon_view().state;
    if (notify && this.onCameraChange && this.cameraKey(before) !== this.cameraKey(after)) this.onCameraChange(after, method);
    return result;
  }
  resize() {
    if (this.disposed) return;
    this.renderer.resize();
    const width = this.canvas.width, height = this.canvas.height;
    if (width !== this.bench.view.width || height !== this.bench.view.height) this.bench.resize(width, height);
  }
  draw() {
    if (this.disposed) return;
    this.resize();
    const result = this.renderer.draw(this.bench);
    if (result) this.scale = result.scale;
  }
  async capture(width,height) {
    const unavailable=()=>Object.assign(Error(T.addonCapture),{code:"captureUnavailable"});
    const source=this.canvas;
    if(this.disposed||this.renderer.gl.isContextLost()||!source.width||!source.height)throw unavailable();
    const w=source.width,h=source.height;
    this.draw();
    if(this.renderer.gl.isContextLost()||w!==source.width||h!==source.height)throw unavailable();
    let output=source;
    if(width!==undefined&&(width!==w||height!==h)){
      output=document.createElement("canvas");
      output.width=width;output.height=height;
      const context=output.getContext("2d"),k=Math.min(width/w,height/h);
      if(!context)throw unavailable();
      context.drawImage(source,(width-w*k)/2,(height-h*k)/2,w*k,h*k);
    }
    const blob=await new Promise(resolve=>output.toBlob(resolve,"image/png"));
    if(!blob||!blob.size||blob.type!=="image/png")throw unavailable();
    return {width:output.width,height:output.height,png:await blob.arrayBuffer()};
  }
  requestDraw() {
    if (this.disposed || this.pendingDraw !== null) return;
    this.pendingDraw = window.requestAnimationFrame(() => {
      this.pendingDraw = null;
      if (!this.disposed) this.draw();
    });
  }
  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.pointer?.dispose();
    if (this.pendingDraw !== null) window.cancelAnimationFrame(this.pendingDraw);
    this.pendingDraw = null;
    if (this.observer) this.observer.disconnect();
    this.observer = null;
    if (this.renderer) this.renderer.dispose();
    this.onCameraChange = null;
    this.element.remove();
  }
}
