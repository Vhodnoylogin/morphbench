"use strict";

// Additive API v1: each handle owns one independent model, camera and canvas.
// Domain mapping belongs to the add-on. The existing single-view methods keep
// their original target and schemas.
const ADDON_PREVIEW_METHODS = Object.freeze([
  "previews.create", "previews.list", "previews.close", "previews.scene.get",
  "previews.geometry", "previews.morphs.get", "previews.morphs.set", "previews.morphs.batch",
  "previews.morphs.reset", "previews.view.get", "previews.view.set",
  "previews.link", "previews.unlink", "previews.snapshot", "previews.capture",
  "previews.fields.get", "previews.fields.getMany", "previews.fields.apply", "previews.fields.reset", "previews.fields.recipe"
]);

// At most two flat xyz arrays per vertex. The limit is across the complete response.
const ADDON_SNAPSHOT_LIMITS=Object.freeze({maxVertices:524288,maxShapes:256,maxCapturePixels:8388608});
const ADDON_FIELD_LIMITS=Object.freeze({maxFields:64,maxVertices:131072});

class AddonPreviewHost {
  constructor(host) {
    this.host=host;this.items=new Map();this.pending=new Map();this.serial=0;
    this.epoch=0;this.revision=0;this.links=new Set();this.linkCamera=false;this.stage=null;this.hidden=[];
  }
  limits() {
    const settings=this.host.app.bench.settings;
    const maxPreviews=settings.addonMaxPreviews,loadTimeoutMs=settings.addonPreviewLoadTimeoutMs;
    // The SDK v1 request timeout is 10 seconds. The entire create operation,
    // including authorization, must have a shorter budget.
    if(!Number.isSafeInteger(maxPreviews)||maxPreviews<1
      ||!Number.isSafeInteger(loadTimeoutMs)||loadTimeoutMs<1||loadTimeoutMs>=10000)
      throw this.host.failure("invalidParams",T.addonPreviewConfig);
    return {maxPreviews,loadTimeoutMs};
  }
  async authorize(scope,signal) {
    this.host.requireCurrent(this,scope);
    const installed=await this.host.json("/api/addons",{signal});
    this.host.requireCurrent(this,scope);
    const entry=installed.addons.find(row=>row.id===scope.identifier&&row.enabled&&row.compatible);
    if(!entry)throw this.host.failure("disabled",T.addonDisabled);
    if(entry.generation!==scope.generation)throw this.host.failure("staleGeneration",T.addonDisabled);
  }
  target(preview) {
    const item=typeof preview==="string"&&this.items.get(preview);
    if(!item)throw this.host.failure("unknownPreview",T.addonUnknownPreview);
    this.host.requireCurrent(this,item.scope);return item;
  }
  descriptor(item) {return {preview:item.id,name:item.name};}
  notify(item,event,data) {
    if(this.host.isCurrent(this,item.scope))this.host.notify(event,data);
  }
  changed(item,method) {
    this.revision++;
    this.notify(item,"previews.changed",{preview:item.id,method});
  }
  cameraEvent(item,state,source,method) {
    item.revision++;this.revision++;
    this.notify(item,"previews.view.changed",{
      preview:item.id,state,revision:item.revision,source,method
    });
  }
  cameraChanged(item,state,method) {
    if(this.items.get(item.id)!==item||!this.host.isCurrent(this,item.scope))return;
    this.cameraEvent(item,state,item.id,method);
    if(this.links.has(item.id))this.synchronize(item,state,method);
  }
  synchronize(source,state,method) {
    const change={yaw:state.yaw,pitch:state.pitch};
    if(this.linkCamera)Object.assign(change,{zoom:state.zoom,pan:state.pan});
    for(const id of this.links) {
      if(id===source.id)continue;
      const target=this.target(id),before=target.surface.bench.addon_view().state;
      const after=target.surface.invokeSilent("addon_set_view",change).state;
      if(target.surface.cameraKey(before)!==target.surface.cameraKey(after))this.cameraEvent(target,after,source.id,method);
    }
  }
  ensureStage() {
    if(this.stage)return;
    const app=this.host.app,viewport=document.getElementById("viewport");
    // Pause the hidden main renderer before its canvas loses CSS dimensions;
    // otherwise ResizeObserver could change the main camera's viewport state.
    app.previewStageActive=true;
    this.hidden=Array.from(viewport.children).map(node=>({node,hidden:node.hidden}));
    for(const {node} of this.hidden)node.hidden=true;
    this.stage=el("div",{class:"addon-preview-grid"});
    viewport.classList.add("has-addon-previews");viewport.appendChild(this.stage);
  }
  restoreStage() {
    if(this.stage)this.stage.remove();this.stage=null;
    for(const {node,hidden} of this.hidden)node.hidden=hidden;
    this.hidden=[];
    const viewport=document.getElementById("viewport");
    if(viewport)viewport.classList.remove("has-addon-previews");
    this.host.app.previewStageActive=false;
    if(this.host.app.draw)this.host.app.draw();
  }
  async create(params,identity,receivedAt) {
    this.host.params(params,["name","before"],["name"]);
    if(typeof params.name!=="string"||!params.name)throw this.host.failure("invalidParams");
    if(Object.hasOwn(params,"before")&&(typeof params.before!=="string"||!params.before))
      throw this.host.failure("invalidParams");
    const before=Object.hasOwn(params,"before")?this.target(params.before):null;
    const limits=this.limits(),deadline=receivedAt+limits.loadTimeoutMs;
    const remaining=deadline-Date.now();
    if(remaining<=0)throw this.host.failure("previewTimeout",T.addonPreviewTimeout);
    if(this.items.size+this.pending.size>=limits.maxPreviews)throw this.host.failure("previewLimit",T.addonPreviewLimit);
    const root=this.host.app.bench.server?.root;
    if(typeof root!=="string"||!root)throw this.host.failure("noMesh",T.addonNoMesh);
    const scope={...identity,epoch:this.epoch};this.host.requireCurrent(this,scope);
    const item={id:"preview-"+(++this.serial),name:params.name,scope,revision:0,morphRevision:0,surface:null};
    const controller=new AbortController();let timer,rejectCancellation;
    const cancellation=new Promise((resolve,reject)=>{rejectCancellation=reject;});
    const token={cancel:()=>{rejectCancellation(this.host.failure("staleGeneration",T.addonDisabled));controller.abort();}};
    this.pending.set(item.id,token);
    const timeout=new Promise((resolve,reject)=>{
      timer=setTimeout(()=>{reject(this.host.failure("previewTimeout",T.addonPreviewTimeout));controller.abort();},remaining);
    });
    try {
      const load=(async()=>{
        const payload=await this.host.json("/api/preview-payload?"+new URLSearchParams({root,name:params.name,all:"1"}),{signal:controller.signal});
        await this.authorize(scope,controller.signal);return payload;
      })();
      const payload=await Promise.race([load,timeout,cancellation]);
      this.host.requireCurrent(this,scope);
      if(this.pending.get(item.id)!==token||Date.now()>=deadline)
        throw this.host.failure("previewTimeout",T.addonPreviewTimeout);
      if(before)this.target(before.id);
      this.ensureStage();
      item.surface=new AddonPreviewSurface(this.stage,payload,{
        onCameraChange:(state,method)=>this.cameraChanged(item,state,method)
      });
      this.host.requireCurrent(this,scope);
      if(Date.now()>=deadline)throw this.host.failure("previewTimeout",T.addonPreviewTimeout);
      // Staged replacement keeps its original screen position. The opaque
      // anchor is checked again after loading and surface construction; closing
      // it while pending never reorders another preview or publishes a late one.
      if(before)this.stage.insertBefore(item.surface.element,this.target(before.id).surface.element);
      this.items.set(item.id,item);this.changed(item,"previews.create");
      return this.descriptor(item);
    } catch(error) {
      if(this.items.get(item.id)===item)this.items.delete(item.id);
      if(item.surface)item.surface.dispose();
      if(!this.items.size&&this.stage)this.restoreStage();
      throw error;
    } finally {
      clearTimeout(timer);if(this.pending.get(item.id)===token)this.pending.delete(item.id);
    }
  }
  close(preview) {
    const item=this.target(preview);this.items.delete(preview);this.links.delete(preview);
    if(this.links.size<2)this.links.clear();
    item.surface.dispose();if(!this.items.size)this.restoreStage();
    this.changed(item,"previews.close");return {closed:true};
  }
  reset() {
    this.epoch++;
    for(const token of this.pending.values())token.cancel();this.pending.clear();
    for(const item of this.items.values())item.surface.dispose();this.items.clear();this.links.clear();
    if(this.stage)this.restoreStage();
  }
  commitMorphs(items,staged,immediate=false) {
    // Hold the old buffers until every synchronous upload and draw request succeeds.
    // No event or await can expose the candidate before that point.
    const previous=items.map((item,index)=>item.surface.bench._swapSliderState(staged[index]));
    try {
      for(const {surface} of items)surface.refreshPositions();
      for(const {surface} of items) {
        if (immediate && surface.draw) {
          if (surface.renderer?.gl?.isContextLost?.()) throw this.host.failure("operationFailed");
          surface.draw();
        } else surface.requestDraw();
      }
    } catch(error) {
      items.forEach((item,index)=>item.surface.bench._swapSliderState(previous[index]));
      for(const {surface} of items) {
        try {surface.refreshPositions();surface.requestDraw();}
        catch { /* Preserve the original upload failure even on a lost GPU context. */ }
      }
      throw error;
    }
  }
  applyMorphPair({inputRevision,updates}) {
    if(!Number.isSafeInteger(inputRevision) || inputRevision<=0 || !Array.isArray(updates) ||
       updates.length!==2 || !Object.hasOwn(updates,0) || !Object.hasOwn(updates,1))
      throw this.host.failure("invalidParams");
    const items=updates.map(update=>{
      this.host.params(update,["preview","values"],["preview","values"]);
      return this.target(update.preview);
    });
    if(items[0]===items[1])throw this.host.failure("invalidParams");
    if(items.some(item=>inputRevision<=item.morphRevision))throw this.host.failure("staleRevision",T.addonStaleRevision);
    const staged=items.map((item,index)=>item.surface.bench._addonStageMorphs(updates[index].values));
    this.commitMorphs(items,staged);
    const batch={inputRevision};
    this.revision++;
    for(const item of items){item.morphRevision=inputRevision;item.batch=batch;}
    for(const item of items)this.notify(item,"previews.changed",{
      preview:item.id,method:"previews.morphs.batch",revision:inputRevision
    });
    return {revision:inputRevision,updates:items.map(item=>({preview:item.id,...item.surface.bench.addon_morphs()}))};
  }
  selection(previews,minimum=1) {
    if(!Array.isArray(previews)||previews.length<minimum||new Set(previews).size!==previews.length)
      throw this.host.failure("invalidParams");
    return Array.from(previews,id=>this.target(id));
  }
  readSelection(params) {
    const {previews,inputRevision}=params;
    const selected=this.selection(previews),revision=this.revision;
    this.host.checkRevision(params,revision);
    // A numeric revision may be reused for a different pair. Require the same commit.
    const batch=selected[0].batch;
    const common=batch&&selected.every(item=>item.batch===batch)?batch.inputRevision:null;
    if(Object.hasOwn(params,"inputRevision")){
      if(!Number.isSafeInteger(inputRevision)||inputRevision<=0)throw this.host.failure("invalidParams");
      if(common!==inputRevision)throw this.host.failure("staleRevision",T.addonStaleRevision);
    }
    return {selected,revision,common};
  }
  async capture(params) {
    this.host.params(params,["previews","revision","inputRevision","width","height"],["previews","revision"]);
    const {selected,revision,common}=this.readSelection(params);
    const {width,height}=params;
    if(Object.hasOwn(params,"width")||Object.hasOwn(params,"height")){
      if(![width,height].every(n=>Number.isSafeInteger(n)&&n>0&&n<=8192))throw this.host.failure("invalidParams");
    }
    if(this.capturing)throw this.host.failure("captureBusy",T.addonCaptureBusy);
    const pixels=selected.reduce((total,{surface})=>total+(width??surface.canvas.width)*(height??surface.canvas.height),0);
    if(pixels>ADDON_SNAPSHOT_LIMITS.maxCapturePixels)throw this.host.failure("limitExceeded",T.addonSnapshotLimit);
    this.capturing=true;
    try{
      // Read only canvases owned by this frame. Copy both before yielding to the event loop.
      const pending=selected.map(item=>item.surface.capture(width,height));
      const images=await Promise.all(pending);
      await this.authorize(selected[0].scope);
      this.host.checkRevision(params,this.revision);
      return {revision,inputRevision:common,
        previews:selected.map(({id},i)=>({preview:id,...images[i]}))};
    }finally{this.capturing=false;}
  }
  snapshot(params) {
    this.host.params(params,["previews","include","inputRevision","revision","items","includeBase"],["previews"]);
    const {include=["view","morphs","shapes"],items,includeBase=true}=params;
    const invalid=()=>{throw this.host.failure("invalidParams");};
    const tooLarge=()=>{throw this.host.failure("limitExceeded",T.addonSnapshotLimit);};
    if(!Array.isArray(include)||!include.length||new Set(include).size!==include.length||
       Array.from(include).some(k=>!["view","morphs","shapes","geometry"].includes(k)))invalid();
    const geometry=include.includes("geometry");
    if(typeof includeBase!=="boolean"||(!geometry&&(items!==undefined||Object.hasOwn(params,"includeBase"))))invalid();
    const {selected,revision,common}=this.readSelection(params);
    const plan=new Map(selected.map(item=>[item.id,{item,shapes:new Map()}]));
    const {maxShapes,maxVertices}=ADDON_SNAPSHOT_LIMITS;
    let shapes=0,vertices=0;
    const add=(entry,name,indices)=>{
      if(!entry||entry.shapes.has(name))invalid();
      const shape=entry.item.surface.bench.shapes.get(name);
      if(!shape)throw this.host.failure("unknownShape");
      if(++shapes>maxShapes)tooLarge();
      if(indices!==undefined&&(!Array.isArray(indices)||!indices.length))invalid();
      if(geometry&&(vertices+=indices?indices.length:shape.count)>maxVertices)tooLarge();
      if(indices)for(const i of indices)if(!Number.isSafeInteger(i)||i<0||i>=shape.count)invalid();
      entry.shapes.set(name,indices);
    };
    if(items!==undefined) {
      if(!Array.isArray(items)||!items.length)invalid();
      if(items.length>maxShapes)tooLarge();
      for(const row of items) {
        this.host.params(row,["preview","shape","indices"],["preview","shape"]);
        add(plan.get(row.preview),row.shape,row.indices);
      }
      for(const entry of plan.values())if(!entry.shapes.size)invalid();
    } else if(geometry||include.includes("shapes")){
      for(const entry of plan.values())
        for(const name of entry.item.surface.bench.shape_names())add(entry,name);
    }
    // No await between identity validation and copying the last selected coordinate.
    const results=[];
    for(const {item,shapes:chosen} of plan.values()){
      const bench=item.surface.bench;
      const row={...this.descriptor(item),revision,inputRevision:item.batch?.inputRevision??null};
      if(include.includes("view")){
        row.view=bench.addon_view().state;
        row.view.visibleShapes=bench.visible_shapes();
      }
      if(include.includes("morphs"))row.morphs=bench.addon_morphs();
      if(geometry||include.includes("shapes")){
        const visible=new Set(bench.visible_shapes());
        row.shapes=Array.from(chosen,([name,indices])=>{
          const shape=bench.shape(name);
          const data=geometry?bench.addon_geometry(name,{indices,includeBase}):
            {name,shapeBlock:shape.addonFrame?.shapeBlock??null,vertexCount:shape.count};
          return {...data,visible:visible.has(name)};
        });
      }
      results.push(row);
    }
    return {revision,inputRevision:common,previews:results};
  }
  async request(method,params,identity,receivedAt) {
    const check=(keys,required=keys)=>this.host.params(params,keys,required);
    switch(method) {
      case "previews.create":return this.create(params,identity,receivedAt);
      case "previews.list":check([]);return {previews:Array.from(this.items.values(),item=>this.descriptor(item))};
      case "previews.close":check(["preview"]);return this.close(params.preview);
      case "previews.unlink":check([]);this.links.clear();return {previews:[],properties:[]};
      case "previews.snapshot":return this.snapshot(params);
      case "previews.capture":return this.capture(params);
      case "previews.fields.get":case "previews.fields.getMany":case "previews.fields.apply":
      case "previews.fields.reset":case "previews.fields.recipe": {
        const item=this.target(params.preview);
        this.host.checkRevision(params,this.revision);
        if(!item.surface.bench._payload.fieldSource)throw this.host.failure("unavailableFieldSource");
        item.fields??=new PreviewFields(this,item);
        return item.fields.request(method,params);
      }
      case "previews.link": {
        check(["previews","properties"]);
        const items=this.selection(params.previews,2),properties=params.properties;
        if(!Array.isArray(properties)||!properties.includes("orientation")||
           !(properties.length===1||properties.length===3&&properties.includes("pan")&&properties.includes("zoom")))
          throw this.host.failure("invalidParams");
        this.links=new Set(params.previews);
        this.linkCamera=properties.length===3;
        this.synchronize(items[0],items[0].surface.bench.addon_view().state,"previews.link");
        const result={previews:Array.from(this.links),properties:properties.slice()};
        if(this.linkCamera)result.views=items.map(({id,surface})=>({preview:id,view:surface.bench.addon_view().state}));
        return result;
      }
      case "previews.scene.get":check(["preview"]);return this.target(params.preview).surface.bench.addon_scene();
      case "previews.geometry": {
        check(["preview","shape"]);const bench=this.target(params.preview).surface.bench;
        if(typeof params.shape!=="string"||!bench.shapes.has(params.shape))throw this.host.failure("unknownShape");
        return bench.addon_geometry(params.shape);
      }
      case "previews.morphs.get":check(["preview"]);return this.target(params.preview).surface.bench.addon_morphs();
      case "previews.morphs.batch":check(["inputRevision","updates"]);return this.applyMorphPair(params);
      case "previews.morphs.set":case "previews.morphs.reset": {
        const merge=method==="previews.morphs.set";
        check(merge?["preview","values"]:["preview"]);
        const item=this.target(params.preview),bench=item.surface.bench;
        const before=JSON.stringify(bench.sliders());
        this.commitMorphs([item],[bench._addonStageMorphs(merge?params.values:{},{merge})]);
        const result=bench.addon_morphs();
        if(before!==JSON.stringify(result.values)){item.batch=null;this.changed(item,method);}
        return result;
      }
      case "previews.view.get":check(["preview"]);return this.target(params.preview).surface.bench.addon_view();
      case "previews.view.set": {
        check(["preview","preset","yaw","pitch","zoom","pan","visibleShapes"],["preview"]);
        const item=this.target(params.preview),{preview,...changes}=params;
        const revision=this.revision,result=item.surface.invoke("addon_set_view",changes);
        if(this.revision===revision&&Object.hasOwn(changes,"visibleShapes"))this.revision++;
        return result;
      }
      default:throw this.host.failure("unknownMethod",T.addonMethod);
    }
  }
}
