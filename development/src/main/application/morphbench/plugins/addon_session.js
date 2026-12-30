"use strict";

// Versioned add-on operations mirror AddonSessionMixin, through the same facade as
// ordinary controls. No package receives the facade object or live typed arrays.
Object.assign(BenchMirror.prototype, {
  addon_state_limits() {
    const limits={maxBytes:this.settings.addonStateMaxBytes,maxDepth:this.settings.addonStateMaxDepth};
    if(Object.values(limits).some((value)=>!Number.isSafeInteger(value)||value<=0))
      throw Object.assign(Error(T.addonParams),{code:"invalidLimits"});
    return limits;
  },
  addon_validate_state(value) {
    const limits=this.addon_state_limits(),ancestors=new Set();
    const fail=(code="invalidState")=>{throw Object.assign(Error(T.addonParams),{code});};
    const text=(value)=>{
      // Reject unpaired UTF-16 surrogates rather than silently replacing user data.
      for(let i=0;i<value.length;i++){
        const c=value.charCodeAt(i);
        if(c>=0xd800&&c<=0xdbff){const next=value.charCodeAt(++i);if(!(next>=0xdc00&&next<=0xdfff))fail();}
        else if(c>=0xdc00&&c<=0xdfff)fail();
      }
    };
    const check=(item,depth)=>{
      if(depth>limits.maxDepth)fail("limitExceeded");
      if(item===null||typeof item==="boolean")return item;
      if(typeof item==="string"){text(item);return item;}
      if(typeof item==="number"&&Number.isFinite(item))return item||0;
      if(typeof item!=="object"||ancestors.has(item)||(!Array.isArray(item)&&Object.getPrototypeOf(item)!==Object.prototype&&Object.getPrototypeOf(item)!==null))fail();
      ancestors.add(item);
      let copy;
      if(Array.isArray(item)){
        copy=[];
        for(let i=0;i<item.length;i++){if(!Object.hasOwn(item,i))fail();copy.push(check(item[i],depth+1));}
      }else copy=Object.fromEntries(Object.entries(item).map(([key,child])=>{
        text(key);return [key,check(child,depth+1)];
      }));
      ancestors.delete(item);
      return copy;
    };
    return check(value,0);
  },
  addon_state_text(data) {
    if(typeof data!=="string")throw Object.assign(Error(T.addonParams),{code:"invalidState"});
    if(new TextEncoder().encode(data).length>this.addon_state_limits().maxBytes)
      throw Object.assign(Error(T.addonParams),{code:"limitExceeded"});
    return data;
  },
  addon_decode_state(data) {
    this.addon_state_text(data);
    let value;
    try{value=parseDocument(data);}catch{throw Object.assign(Error(T.addonParams),{code:"invalidState"});}
    return this.addon_validate_state(value);
  },
  addon_scene() {
    const visible = new Set(this.visible_shapes());
    return cloneJSON({open:this.is_open(), names:this.names, summary:this.summary,
      shapes:this.shape_names().map((name)=>({name,vertices:this.shape(name).count,
        triangles:this.shape(name).triCount,visible:visible.has(name)})),
      workspace:this.workspace_state(),colliders:this.collider_edit_state(),fileVisibility:this.file_visibility()});
  },
  addon_geometry(name, options=null) {
    if(!this.is_open())throw Object.assign(Error(T.addonNoMesh),{code:"noMesh"});
    const shape=this.shape(name);
    if(shape.addonFrame===null)throw Object.assign(Error(T.addonFrame),{code:"unavailableFrame"});
    const frame=cloneJSON(shape.addonFrame||{}),indices=options?.indices;
    const points=(raw)=>{
      const size=indices?indices.length:shape.count;
      if(!indices&&!frame.shapeToModel)return Array.from(raw);
      const out=new Array(size*3);
      for(let i=0;i<size;i++){
        const j=3*(indices?indices[i]:i);
        for(let k=0;k<3;k++){
          const r=frame.shapeToModel?.[k];
          out[3*i+k]=r?r[0]*raw[j]+r[1]*raw[j+1]+r[2]*raw[j+2]+r[3]:raw[j+k];
        }
      }
      return out;
    };
    const result={name,space:"model",...frame,vertices:points(this.deformed(name))};
    if(options?.includeBase!==false)result.baseVertices=points(shape.base);
    if(!options)return {...result,triangles:Array.from(shape.tris),boneNames:shape.boneNames.slice()};
    if(indices)result.indices=indices.slice();
    // A compact component is transmitted only if its float32 reconstruction is exact.
    const encodings=new Set();
    for(const morph of this._sliders.keys()){
      if(this.deltas[morph]?.[name]?.temporary){encodings.add("float32");continue;}
      const delta=this._payload.deltas?.[morph]?.[name];
      if(delta)encodings.add(delta.exactOffsets?"float32":"int16-exact");
    }
    return {...result,vertexCount:shape.count,triSha256:this._payload.morphSource?.triSha256??null,
      precision:"float32",quantization:encodings.size>1?"mixed-exact":[...encodings][0]??"none"};
  },
  addon_morphs() { return {names:this.morphs(),values:this.sliders()}; },
  _addonStageMorphs(values, {merge=false}={}) {
    if(!this.is_open())throw Object.assign(Error(T.addonNoMesh),{code:"noMesh"});
    // A custom facade can expose fewer names than its TRI contains.
    const names=this.morphs===BenchMirror.prototype.morphs ? this._morphNames : new Set(this.morphs());
    const entries=values && typeof values==="object" && !Array.isArray(values) &&
      [null,Object.prototype].includes(Object.getPrototypeOf(values)) ? Object.entries(values) : null;
    if(!entries || entries.some(([name,value])=>!names.has(name)||typeof value!=="number"||!Number.isFinite(value)))
      throw Object.assign(Error(T.addonParams),{code:"invalidParams"});
    try {
      return this._stageSliderEntries(entries,merge?new Map(this._sliders):new Map());
    } catch(error) {
      if (!(error instanceof RangeError)) throw error;
      throw Object.assign(Error(T.addonParams),{code:"invalidParams"});
    }
  },
  addon_set_morphs(values) {
    this._swapSliderState(this._addonStageMorphs(values,{merge:true}));
    return this.addon_morphs();
  },
  addon_reset_morphs() {this.reset_sliders();return this.addon_morphs();},
  addon_view() {return cloneJSON({state:this.view_state(true),presets:this.presets()});},
  addon_set_view(changes) {
    const numeric=(value)=>typeof value==="number"&&Number.isFinite(value);
    if(!changes||typeof changes!=="object"||Array.isArray(changes)
      ||Object.keys(changes).some((key)=>!["preset","yaw","pitch","zoom","pan","visibleShapes"].includes(key))
      ||["yaw","pitch","zoom"].some((key)=>key in changes&&!numeric(changes[key]))
      ||("zoom" in changes&&changes.zoom<=0)
      ||("preset" in changes&&(typeof changes.preset!=="string"||!Object.hasOwn(this.presets(),changes.preset)))
      ||("pan" in changes&&(!Array.isArray(changes.pan)||changes.pan.length!==2
        ||!changes.pan.every((value)=>numeric(value)&&Number.isFinite(Math.fround(value)))))
      ||("visibleShapes" in changes&&(!Array.isArray(changes.visibleShapes)||changes.visibleShapes.some(
        (name)=>typeof name!=="string"||!this.shapes.has(name)))))throw Object.assign(Error(T.addonParams),{code:"invalidParams"});
    const previous=this.view;
    this.view=new ViewMirror(this.settings,this.presets(),this.view_state(true));
    try {
      if("preset" in changes)this.preset(changes.preset);
      if("yaw" in changes||"pitch" in changes)this.look(changes.yaw??this.view.yaw,changes.pitch??this.view.pitch);
      if("zoom" in changes)this.zoom(changes.zoom);
      if("pan" in changes)this.pan(...changes.pan.map(Math.fround));
      if("visibleShapes" in changes)this.only(changes.visibleShapes);
      return this.addon_view();
    }catch(error){this.view=previous;throw error;}
  }
});
