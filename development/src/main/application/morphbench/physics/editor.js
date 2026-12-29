"use strict";
// Numerical browser facade for mode and body-local capsule edits. Text formats
// are recognized by the server adapter; this owner keeps normalized documents.
const PHYSICS_KINDS = ["cbpc","fsmp"];
const PHYSICS_TABS = ["havok",...PHYSICS_KINDS];
const WORKSPACE_TABS = {morphs:["sliders","display"],colliders:["edit","display"],physics:["configuration","ranges"],slots:["author","display"]};
// Retained PPB links, payloads and recipes now open the common capsule editor.
const editorWorkspaceTab = (mode,tab) => mode==="colliders"&&tab==="ppb"?"edit":tab;
const editorError = (field) => { throw new Error(say(T["edInvalid"] || T.slotsInvalid,{field})); };

class EditorState {
  constructor(bench) {
    this.bench=bench;
    const data=bench._payload;
    this.mode=(data.workspace||{}).mode||(bench.placements.mode==="slots"?"slots":"morphs");
    this.tabs={};this.tabs[this.mode]=editorWorkspaceTab(this.mode,(data.workspace||{}).tab||WORKSPACE_TABS[this.mode][0]);
    this.original=cloneJSON(data.colliderEditor||{capsules:[],bodies:[],selected:null,bodyMatrices:{},nodeMatrices:{}});
    this.state=cloneJSON(this.original);this.actions=cloneJSON(this.original.editActions||[]);
    if(this.original.originalCapsules)this.original.capsules=cloneJSON(this.original.originalCapsules);
    this.original.selected=null;this.original.changed=[];
    for(const body of this.original.bodies){body.changed=false;body.count=this.original.capsules.filter((cap)=>cap.bone===body.bone).length;}
    this.limits={max_chars:bench.settings.physicsMaxChars,max_fields:bench.settings.physicsMaxFields};
    this.kind=data.physics?.document?.kind??"fsmp";
    this.layers={havok:this.mode!=="physics"||bench.view.colliders,cbpc:true,fsmp:true};
    this.documents=this.makeDocuments(data.physics,data.otherPhysics);
    this.physicsWeight=data.physics?.previewWeight??0;
    this.ppb=new PpbDocumentMirror(data.ppb?.document??null,data.physicsTexts,this.limits);
    for(const [id,value] of Object.entries(data.ppb?.edits||{}))this.ppb._edit(id,value);
    this.binding=cloneJSON((data.ppb||{}).binding||null);
  }
  makeDocuments(...sources) {
    return Object.fromEntries(PHYSICS_KINDS.map(kind=>{
      const source=sources.find(row=>row?.document?.kind===kind);
      const doc=new PhysicsWorkspaceMirror(source?.document??null,this.bench._payload.physicsTexts,this.limits);
      for(const [id,value] of Object.entries(source?.edits||{}))doc._edit(id,value);
      return [kind,doc];
    }));
  }
  document(kind=this.kind) {
    if(!PHYSICS_KINDS.includes(kind))editorError("kind");
    return this.documents[kind];
  }
  checkRecipeSize({actionCount=this.actions.length,kind=this.kind,physics=this.document(kind),ppb=this.ppb,binding=this.binding}={}) {
    // The saved recipe also carries owner setup, selection and display state. Reserve
    // those actions before accepting an edit, otherwise the page can create a session
    // that its own replay API (and the NIF download endpoint) must reject.
    if(this.replaying)return;
    const count=4+(this.state.available?actionCount+2:0)
      +physics.recipeSize()+this.document(kind==="cbpc"?"fsmp":"cbpc").recipeSize()+ppb.recipeSize()+(binding?1:0);
    if(count>this.bench.settings.workspaceActionLimit)editorError("actions");
  }
  record(method,args,owners={}) {
    let last=null;
    if(method==="collider_set")for(let index=this.actions.length-1;index>=0;index--){
      const action=this.actions[index];if(action.args[0]!==args[0])continue;
      // A topology edit changes child identities and material inheritance. Keep it
      // and all geometry leading up to it; only independent numeric edits commute.
      if(["collider_add","collider_remove"].includes(action.method))break;
      if(action.method===method&&action.args[1]===args[1]){last=action;break;}
    }
    const merge=last!==null;
    this.checkRecipeSize({...owners,actionCount:this.actions.length+(merge?0:1)});
    if(merge) {
      Object.assign(last.args[2],cloneJSON(args[2]));return;
    }
    this.actions.push({method,args:cloneJSON(args)});
  }
  capsule(bone,index,editable=true) {
    const cap=this.state.capsules.find((c)=>c.bone===bone&&c.index===index);
    if(!Number.isInteger(index)||!cap||(editable&&!cap.editable)) editorError("capsule");return cap;
  }
  rebuild() {
    if(this.bench._colliderMeshes===null)return;
    for(const body of this.state.bodies) {
      const current=this.state.capsules.filter((cap)=>cap.bone===body.bone),original=this.original.capsules.filter((cap)=>cap.bone===body.bone);
      // A replacement can keep the same visible geometry and still drop native fields.
      const shapes=(caps)=>caps.map((cap)=>[cap.p1,cap.p2,cap.radius,cap.material??0,cap.sourceBlock??-1]);
      body.changed=JSON.stringify(shapes(current))!==JSON.stringify(shapes(original));body.count=current.length;
      for(const cap of current) {
        cap.changed=body.changed;
        if(cap.sourceRadii)cap.normalizesRadii=cap.radius!==cap.sourceRadii[1];
        const length=norm(cap.p2.map((x,i)=>x-cap.p1[i]));
        cap.length=rnd(length,3);cap.total=rnd(length+2*cap.radius,3);
      }
    }
    this.state.changed=this.state.bodies.filter((body)=>body.changed).map((body)=>body.bone).sort();
    const bodies=new Set(this.state.bodies.filter((b)=>b.editable).map((b)=>b.bone));
    const untouched=this.bench._colliderMeshes.filter((mesh)=>!bodies.has(mesh.bone));
    const placed=this.state.capsules.filter(cap=>cap.editable && Object.hasOwn(this.state.bodyMatrices,cap.bone));
    this.bench._colliderMeshes=untouched.concat(placed.map(cap=>
      editorCapsuleMesh(cap,this.state.bodyMatrices[cap.bone],this.bench.settings.colliderSegments)));
  }
  physicsRecipe() {
    const actions=[];
    // v1 edits target the most recent replacement. Keep the active format last.
    for(const kind of PHYSICS_KINDS)if(kind!==this.kind)this.document(kind).appendRecipe(actions,"physics");
    this.document().appendRecipe(actions,"physics");
    actions.push({method:"physics_weight",args:[this.physicsWeight]});
    return {actions,physicsView:{kind:this.kind,layers:this.bench.physics_layers()}};
  }
  recipe() {
    this.checkRecipeSize();
    const actions=[];
    if(this.state.available) {
      actions.push({method:"collider_reset",args:[]});
      actions.push(...cloneJSON(this.actions));
    }
    const {actions:physics,physicsView}=this.physicsRecipe();
    actions.push(...physics);
    this.ppb.appendRecipe(actions,"ppb");
    if(this.binding)actions.push({method:"ppb_link",args:[this.binding.capsule,this.binding.bone,this.binding.index]});
    if(this.state.available){const selected=this.state.selected;actions.push({method:"collider_select",args:selected?[selected.bone,selected.index]:[null]});}
    actions.push({method:"respect_file_visibility",args:[this.bench.view.respectFileVisibility,this.bench.view.showFileHidden]},
      {method:"workspace_mode",args:[this.mode]},{method:"workspace_tab",args:[editorWorkspaceTab(this.mode,this.tabs[this.mode]||WORKSPACE_TABS[this.mode][0])]});
    return {format:"morphbench-workspace",version:1,source:cloneJSON(this.bench._payload.source||null),actions,physicsView};
  }
}
const editorOwner = (bench) => bench._editor||(bench._editor=new EditorState(bench));
Object.assign(BenchMirror.prototype,{
  workspace_state() {const owner=editorOwner(this);return {mode:owner.mode,tab:editorWorkspaceTab(owner.mode,owner.tabs[owner.mode]||WORKSPACE_TABS[owner.mode][0]),tabs:WORKSPACE_TABS[owner.mode].slice()};},
  workspace_mode(mode="morphs",layer) {
    mode=mode==="mesh"?"morphs":mode;if(typeof mode!=="string"||!Object.hasOwn(WORKSPACE_TABS,mode)) editorError("mode");
    const owner=editorOwner(this);
    if(layer!==undefined) {
      if(mode==="physics"&&PHYSICS_KINDS.includes(layer)) {
        if(owner.kind!==layer)owner.tabs.physics="configuration";
        owner.kind=layer;
      }
      else if(mode!=="colliders"||layer!=="havok")editorError("layer");
    }
    owner.mode=mode;this.slots_mode(mode==="slots"?"slots":"mesh");
    const physics=mode==="colliders"||mode==="physics";
    if(layer===undefined&&physics)owner.layers={...owner.layers,havok:mode==="colliders"};
    this.show_colliders(physics&&owner.layers.havok,layer===undefined?false:null);
    return this.workspace_state();
  },
  workspace_tab(tab) {const owner=editorOwner(this);tab=editorWorkspaceTab(owner.mode,tab);if(!WORKSPACE_TABS[owner.mode].includes(tab)) editorError("tab");owner.tabs[owner.mode]=tab;return this.workspace_state();},
  physics_replace(document) {
    if(!document||!["fsmp","cbpc"].includes(document.kind))editorError("document");
    const owner=editorOwner(this),candidate=new PhysicsWorkspaceMirror(null,this._payload.physicsTexts,owner.limits);
    const identity=this._payload.physics?.nifIdentity;
    if(document.kind==="fsmp"&&identity&&!Object.hasOwn(document,"sourceMesh")) {
      document={...document,sourceMesh:identity};
      const digest=this._payload.morphBinding?.nifSha256;
      if(digest)document.sourceMeshSha256=digest;
    }
    const state=candidate.replace(document),kind=document.kind;
    owner.checkRecipeSize({kind,physics:candidate});
    owner.documents[kind]=candidate;owner.kind=kind;return state;
  },
  physics_set(id,value) {
    if(typeof id!=="string")editorError("field");
    return this.physics_update({[id]:value});
  },
  physics_update(values) {
    if(!values||![null,Object.prototype].includes(Object.getPrototypeOf(values)))editorError("values");
    const owner=editorOwner(this),candidate=owner.document()._stage();
    for(const [id,value] of Object.entries(values))candidate._edit(id,value);
    owner.checkRecipeSize({physics:candidate});
    owner.documents[owner.kind]=candidate;
    return candidate.state();
  },
  physics_recipe() {return editorOwner(this).physicsRecipe();},
  physics_kind() {return editorOwner(this).kind;},
  physics_layers() {
    const owner=editorOwner(this),layers={...owner.layers};
    if(["colliders","physics"].includes(owner.mode))layers.havok=this.view.colliders;
    return layers;
  },
  physics_visible(kind,visible) {
    if(!PHYSICS_TABS.includes(kind)||typeof visible!=="boolean")editorError("layer");
    editorOwner(this).layers[kind]=visible;
    if(kind==="havok"&&["colliders","physics"].includes(editorOwner(this).mode))this.show_colliders(visible,null);
  },
  physics_edits(kind) {return editorOwner(this).document(kind).edits();},
  physics_state(kind) {
    const owner=editorOwner(this);
    return {...owner.document(kind).state(),previewWeight:owner.physicsWeight,
      nifFsmpBindings:this._payload.physics?.nifFsmpBindings?.slice() ?? null,
      nifIdentity:cloneJSON(this._payload.physics?.nifIdentity ?? null)};
  },
  physics_weight(value) {
    if(typeof value!=="number"||!Number.isFinite(value)||value<0||value>100)editorError("weight");
    const owner=editorOwner(this),before=owner.physicsWeight;owner.physicsWeight=value;
    try{owner.checkRecipeSize();}catch(error){owner.physicsWeight=before;throw error;}return value;
  },
  physics_export(kind) {return editorOwner(this).document(kind).export_text();},
  physics_envelopes(kind) {
    const owner=editorOwner(this);
    return owner.document(kind).envelopes(this.slots_anchors(),{
      weight:owner.physicsWeight,meshSource:this._payload.fsmpMeshSource,reference:this._payload.fsmpReference
    });
  },
  workspace_recipe() {return editorOwner(this).recipe();},
  morph_recipe() {
    const source=this._payload.morphSource;
    if(!source)throw Error(T.edMorphSource);
    return {format:"morphbench-workspace",version:1,source:null,
      actions:[{method:"morph_restore",args:[cloneJSON(source),Array.from(this._sliders)]}]};
  },
  morph_restore(source, sliders) {
    const active=this._payload.morphSource;
    if(!active||!source||Object.keys(source).length!==2||
      source.nifSha256!==active.nifSha256||source.triSha256!==active.triSha256)throw Error(T.edMorphSource);
    if(!Array.isArray(sliders))editorError("sliders");
    const names=new Set();
    for(const row of sliders) {
      if(!Array.isArray(row)||row.length!==2||typeof row[0]!=="string"||typeof row[1]!=="number"||names.has(row[0]))editorError("sliders");
      names.add(row[0]);
    }
    return this._applySliderEntries(sliders,new Map());
  },
  workspace_replay(actions,physicsView,{preservePPB=false}={}) {
    const allowed={workspace_mode:[1,1],workspace_tab:[1,1],morph_restore:[2,2],respect_file_visibility:[1,2],physics_replace:[1,1],physics_set:[2,2],physics_weight:[1,1],ppb_replace:[1,1],ppb_set:[2,2],ppb_link:[3,3],ppb_unlink:[0,0],ppb_to_collider:[3,3],ppb_from_collider:[3,3],collider_select:[1,2],collider_set:[3,3],collider_translate:[3,3],collider_add:[4,4],collider_remove:[1,2],collider_reset:[0,0]};
    if(!Array.isArray(actions)||actions.length>this.settings.workspaceActionLimit) editorError("actions");
    for(const action of actions) {
      if(!action||Object.keys(action).sort().join()!=="args,method"||typeof action.method!=="string"||!Object.hasOwn(allowed,action.method)||!Array.isArray(action.args)) editorError("action");
      const range=allowed[action.method];if(action.args.length<range[0]||action.args.length>range[1]) editorError("arguments");
    }
    const owner=editorOwner(this),before={state:cloneJSON(owner.state),actions:cloneJSON(owner.actions),mode:owner.mode,tabs:cloneJSON(owner.tabs),documents:{...owner.documents},kind:owner.kind,layers:owner.layers,physicsWeight:owner.physicsWeight,ppb:owner.ppb,binding:cloneJSON(owner.binding),placementMode:this.placements.mode,colliders:this.view.colliders,bumper:this.view.bumper,respectFileVisibility:this.view.respectFileVisibility,showFileHidden:this.view.showFileHidden};
    const sliders=actions.some(({method})=>method==="morph_restore")?Array.from(this._sliders):null;
    const replaying=owner.replaying;owner.replaying=true;
    try {
      if(physicsView!==undefined) {
        if(!PHYSICS_KINDS.includes(physicsView?.kind)||!PHYSICS_TABS.every(k=>typeof physicsView.layers?.[k]==="boolean"))editorError("layers");
        owner.documents=owner.makeDocuments();
        // A model switch transfers only the two portable configuration files.
        // Any PPB association belongs to the destination skeleton.
        if(!preservePPB) {
          owner.ppb=new PpbDocumentMirror(null,this._payload.physicsTexts,owner.limits);
          owner.binding=null;
        }
      }
      // A saved recipe can replace old source documents after restoring geometry.
      // Check its final budget, not temporary overlap with the receiver's old edits.
      for(const {method,args} of actions) {
        if(method==="physics_set") {
          if(owner.document()===before.documents[owner.kind])owner.documents[owner.kind]=owner.document()._stage();
          owner.document()._edit(...args);
        } else if(method==="ppb_set") {
          if(owner.ppb===before.ppb)owner.ppb=before.ppb._stage();
          this._ppb_edit(owner.ppb,...args);
        } else this[method](...args);
      }
      if(physicsView!==undefined) {
        owner.kind=physicsView.kind;
        owner.layers=Object.fromEntries(PHYSICS_TABS.map(k=>[k,physicsView.layers[k]]));
        if(["colliders","physics"].includes(owner.mode))this.show_colliders(owner.layers.havok,false);
      }
      owner.replaying=replaying;owner.checkRecipeSize();
    }
    catch(error) {
      owner.replaying=replaying;
      Object.assign(owner,{state:before.state,actions:before.actions,mode:before.mode,tabs:before.tabs,binding:before.binding,physicsWeight:before.physicsWeight});
      owner.documents=before.documents;owner.kind=before.kind;owner.layers=before.layers;
      owner.ppb=before.ppb;
      if(sliders)this._applySliderEntries(sliders,new Map());
      this.slots_mode(before.placementMode);this.view.colliders=before.colliders;this.view.bumper=before.bumper;this.view.respectFileVisibility=before.respectFileVisibility;this.view.showFileHidden=before.showFileHidden;owner.rebuild();throw error;
    }
    return this.workspace_state();
  }
});
