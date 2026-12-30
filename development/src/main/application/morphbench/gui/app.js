"use strict";

// ---- the page as a whole ---------------------------------------------------------------------
const POSITION_METHODS = new Set(["set_slider", "set_sliders", "reset_sliders", "morph_restore", "addon_set_morphs", "addon_reset_morphs"]);
const CAMERA_METHODS = new Set(["orbit", "pan", "pan_by", "zoom", "zoom_at"]);
const COLOUR_METHODS = new Set(["colour_by"]);
const PHYSICS_NAVIGATION_KEY = "morphbench.physics-next-model.v2";

function restorePhysicsForModel(bench) {
  if (!bench.server) return false;
  let storage, raw;
  try {
    storage=window.sessionStorage;
    raw=storage.getItem(PHYSICS_NAVIGATION_KEY);
  } catch (_) {
    return false;
  }
  if (!raw) return false;
  try {
    storage.removeItem(PHYSICS_NAVIGATION_KEY);
    const {target,actions,physicsView}=JSON.parse(raw);
    const url=new URL(window.location.href);
    if(target!==url.pathname+url.search)return false;
    if(actions.some(a=>!["physics_replace","physics_set","physics_weight"].includes(a.method)))return true;
    bench.workspace_replay(actions,physicsView,{preservePPB:true});
    return false;
  } catch (_) {
    return true;
  }
}

class App {
  constructor(data) {
    this.data = data;
    this.bench = new BenchMirror(data);
    const failedPhysicsRestore = restorePhysicsForModel(this.bench);
    // Old links and saved experimental pages must not activate withheld tabs.
    if (!this.bench.workspace_modes().includes(this.bench.workspace_state().mode)) this.bench.workspace_mode("morphs");
    this.lastCall = "";
    this.scale = 1.0;
    this.canvas = document.getElementById("canvas");
    this.renderer = new Renderer(this.canvas, data.settings);
    for (const name of this.bench.shape_names()) this.renderer.upload(this.bench.shape(name));
    // Capsules go into the buffers once, every chunk of every bone: the sliders do not move
    // them and they all share one colour, while which of them to draw is decided by
    // collider_mesh() on every frame.
    for (const chunk of this.bench.collider_meshes()) this.renderer.uploadColliders(chunk);
    this.renderer.uploadColliders(this.bench.bumper_mesh());
    this.refreshSlots();
    this.refreshPositions();
    this.refreshColours();
    this.panel = new Panel(this, document.getElementById("panel"));
    this.editorPanel = new EditorPanel(this, document.getElementById("panel"));
    this.workspace = new WorkspaceUI(this);
    this.bindMouse();
    new ResizeObserver(() => this.draw()).observe(this.canvas.parentElement);
    this.panel.refresh();
    this.editorPanel.refresh();
    this.workspace.refresh();
    if (failedPhysicsRestore) this.panel.error.textContent = T.edFsmpRestoreError;
    this.draw();
    this.updateWorkspaceUrl();
    this.addons = new AddonHost(this);
  }
  preservePhysicsForModel(target) {
    if(this.editorPanel?.hasDraft()) {
      this.panel.error.textContent=T.edApplyBeforeExport;
      return false;
    }
    const recipe=this.bench.physics_recipe();
    if(!recipe.actions.some(a=>a.method==="physics_replace")&&this.bench.workspace_state().mode!=="physics")return true;
    try {
      const url=new URL(target,window.location.href);
      for(const {method,args} of recipe.actions) {
        if(method==="physics_replace"&&args[0].kind==="fsmp"&&!Object.hasOwn(args[0],"sourceMesh"))args[0].sourceMesh=null;
      }
      window.sessionStorage.setItem(PHYSICS_NAVIGATION_KEY,JSON.stringify({
        target:url.pathname+url.search,...recipe}));
      return true;
    } catch (_) {
      this.panel.error.textContent=T.edFsmpStoreError;
      return false;
    }
  }
  // The one door to every action: the name of a facade method and its arguments.
  invoke(method, ...args) {
    this.panel.error.textContent = "";
    let result;
    try {
      if (method === "workspace_mode" && !this.bench.workspace_modes().includes(args[0] === "mesh" ? "morphs" : args[0])) throw new Error(T.wsUnavailable);
      result = this.bench[method](...args);
      if (method === "workspace_replay" && !this.bench.workspace_modes().includes(this.bench.workspace_state().mode)) this.bench.workspace_mode("morphs");
    } catch (e) {
      this.panel.error.textContent = String(e.message || e);
      return;
    }
    this.lastCall = "bench." + method + "(" + args.map((a) => JSON.stringify(a)).join(", ") + ")";
    const positions = POSITION_METHODS.has(method) ||
      (["workspace_mode", "workspace_replay"].includes(method) &&
       this.bench.shape_names().some(name=>this.bench.shape(name).restPose)) ||
      (method === "workspace_replay" && args[0].some(action => action.method === "morph_restore"));
    if (positions) this.refreshPositions();
    if (COLOUR_METHODS.has(method)) this.refreshColours();
    if (method.startsWith("slots_") && !["slots_project","slots_state","slots_effective","slots_preview","slots_meshes","slots_anchors","slots_validate","slots_session","slots_recipe","slots_variants","slots_variant_preset"].includes(method)) {
      this.refreshSlots();
    }
    if ((method.startsWith("collider_") && !["collider_select","collider_edit_state"].includes(method)) || ["ppb_to_collider","ppb_from_collider","ppb_link","ppb_set","workspace_replay"].includes(method)) this.refreshColliders();
    this.panel.refresh(positions);
    if (!CAMERA_METHODS.has(method) && !POSITION_METHODS.has(method)) {
      if(this.editorPanel) this.editorPanel.refresh(method);
      if(this.workspace) this.workspace.refresh();
    }
    if (["workspace_mode", "workspace_tab", "workspace_replay"].includes(method)) this.updateWorkspaceUrl();
    this.draw();
    if(this.addons)this.addons.changed(method);
    return result;
  }
  updateWorkspaceUrl() {
    if (!this.bench.server) return;
    const url = new URL(window.location.href), state = this.bench.workspace_state();
    url.searchParams.set("mode", state.mode); url.searchParams.set("tab", state.tab);
    window.history.replaceState(null, "", url);
  }
  refreshSlots() { this.renderer.uploadSlots(this.bench.slots_meshes()); }
  refreshColliders() {
    if(!this.renderer) return;
    for(const name of [...this.renderer.meshes.keys()]) if(name.startsWith("colliders:")||name.startsWith("editable:")) this.renderer.removeMesh(name);
    for(const chunk of this.bench.collider_meshes()) this.renderer.uploadColliders(chunk);
    this.renderer.uploadColliders(this.bench.bumper_mesh());
  }
  // Positions with the sliders applied, and the normals that follow from them, into the
  // buffers; the normals are recomputed after every slider move, because the shading is
  // taken off the deformed body.
  refreshPositions() { ViewportDrawing.refreshPositions(this.bench, this.renderer); }
  // The value comes from the facade, the colour is made here - by the same rule the rasteriser uses.
  refreshColours() { ViewportDrawing.refreshColours(this.bench, this.renderer); }
  // The canvas size is part of the view state as well: it reaches the core through the same
  // resize that --size goes through.
  draw() {
    if (this.previewStageActive) return;
    this.renderer.resize();
    const w = this.canvas.width, h = this.canvas.height, view = this.bench.view;
    if (w !== view.width || h !== view.height) { this.invoke("resize", w, h); return; }
    const r = this.renderer.draw(this.bench);
    if (r) this.scale = r.scale;
    if(this.editorPanel) this.editorPanel.drawOverlay();
  }
  bindMouse() {
    const {canvas, bench} = this;
    const pointer = ViewportDrawing.bind(this, {
      reset:()=>{ this.invoke("pan", 0, 0); this.invoke("zoom", 1.0); },
      press:e=>{
        if (e.button !== 0 || bench.workspace_state().mode !== "colliders" || !(e.altKey || e.shiftKey)) return false;
        const cap = this.editorPanel.pick(e);
        if (!e.altKey) this.startColliderDrag(e, cap, true);
        return true;
      }
    });
    this.startColliderDrag = (e, cap, selected=false) => {
      if (e.button !== 0 || bench.workspace_state().mode !== "colliders" || !cap?.editable) return;
      if (!pointer.begin(e, (dx, dy, stop)=>{
        if (bench.workspace_state().mode !== "colliders") return stop();
        const basis = bench.view.basis(), [x, y] = ViewportDrawing.units(this, dx, dy);
        const world = basis.right.map((value, i)=>value * x + basis.up[i] * y);
        const frame = bench.collider_edit_state().bodyMatrices[cap.bone];
        this.invoke("collider_translate", cap.bone, cap.index, editorLocalDelta(frame, world));
      })) return;
      if (!selected) this.invoke("collider_select", cap.bone, cap.index);
      canvas.style.cursor = "grabbing";
    };
  }
}
