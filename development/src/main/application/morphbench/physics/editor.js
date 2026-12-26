"use strict";
// Numerical browser facade for mode and body-local capsule edits. Text formats
// are recognized by the server adapter; this owner keeps normalized documents.
const PHYSICS_KINDS = ["cbpc","fsmp"];
const PHYSICS_TABS = ["havok",...PHYSICS_KINDS];
const WORKSPACE_TABS = {morphs:["sliders","display"],colliders:["edit","display"],physics:["configuration","ranges"],slots:["author","display"]};
// Retained PPB links, payloads and recipes now open the common capsule editor.
const editorWorkspaceTab = (mode,tab) => mode==="colliders"&&tab==="ppb"?"edit":tab;
const editorClone = (value) => JSON.parse(JSON.stringify(value));
const editorError = (field) => { throw new Error(say(T["edInvalid"] || T.slotsInvalid,{field})); };
const editorVector = (value) => {
  if(!Array.isArray(value)||value.length!==3||value.some((x)=>typeof x!=="number"||!Number.isFinite(x)||!Number.isFinite(Math.fround(x)))) editorError("vector");
  return value.map(Math.fround);
};
const editorPoint = (matrix,point) => matrix.slice(0,3).map((row)=>row[0]*point[0]+row[1]*point[1]+row[2]*point[2]+row[3]);
function editorLocalDelta(matrix,world) {
  const a=matrix.slice(0,3).map((row)=>row.slice(0,3)),det=dot(a[0],cross(a[1],a[2]));
  if(!Number.isFinite(det)||Math.abs(det)<1e-10) editorError("frame");
  const cols=[cross(a[1],a[2]),cross(a[2],a[0]),cross(a[0],a[1])];
  return [0,1,2].map((axis)=>(cols[0][axis]*world[0]+cols[1][axis]*world[1]+cols[2][axis]*world[2])/det);
}
function editorCapsuleMesh(cap,matrix,segments) {
  const seg=Math.max(4,segments|0),rings=Math.max(2,Math.floor(seg/3));
  const axis=cap.p2.map((x,i)=>x-cap.p1[i]),length=norm(axis),w=length>1e-6?axis.map((x)=>x/length):[0,0,1];
  const tmp=[0,0,0];tmp[w.map(Math.abs).indexOf(Math.min(...w.map(Math.abs)))]=1;
  let u=cross(w,tmp);const ul=norm(u);u=u.map((x)=>x/ul);const v=cross(w,u);
  const levels=[];
  for(let i=0;i<=rings;i++) {const angle=-Math.PI/2+i*Math.PI/(2*rings);levels.push([cap.p1.map((x,j)=>x+w[j]*Math.sin(angle)*cap.radius),Math.cos(angle)]);}
  for(let i=rings;i>=0;i--) {const angle=-Math.PI/2+i*Math.PI/(2*rings);levels.push([cap.p2.map((x,j)=>x-w[j]*Math.sin(angle)*cap.radius),Math.cos(angle)]);}
  const points=[],indices=[];
  for(const [base,radius] of levels) for(let i=0;i<seg;i++) {
    const angle=2*Math.PI*i/seg;
    points.push(...editorPoint(matrix,base.map((x,j)=>x+cap.radius*radius*(Math.cos(angle)*u[j]+Math.sin(angle)*v[j]))));
  }
  for(let row=0;row<levels.length-1;row++) for(let i=0;i<seg;i++) {
    const j=(i+1)%seg,a=row*seg,b=(row+1)*seg;indices.push(a+i,b+i,b+j,a+i,b+j,a+j);
  }
  const pos=new Float32Array(points),tris=new Uint32Array(indices);
  return {name:"editable:"+cap.bone+":"+cap.index,bone:cap.bone,index:cap.index,pos,tris,count:pos.length/3,triCount:tris.length/3,nrm:vertexNormals(pos,tris,new Float32Array(pos.length))};
}
// Validate PPB bindings once. Staged edits share the same source and span IDs.
class PpbDocumentMirror extends PhysicsWorkspaceMirror {
  _validate(document) {
    const data=super._validate(document);
    const {_document:normalized,_fields:fields}=data;
    const byCapsule=new Map();
    const groups=new Set(normalized.groups.map(group=>group.id));
    for(const field of fields.values())this.number(field.value);
    if(normalized.kind!=="ppb"||!Array.isArray(normalized.capsules))editorError("PPB capsules");
    for(const cap of normalized.capsules) {
      if(!cap||typeof cap.id!=="string"||byCapsule.has(cap.id)||!groups.has(cap.id)||
         typeof cap.geometry_supported!=="boolean"||!cap.fields||Array.isArray(cap.fields)||
         typeof cap.fields!=="object"||!cap.geometry||Array.isArray(cap.geometry)||
         typeof cap.geometry!=="object")editorError("PPB capsule");
      byCapsule.set(cap.id,null);
      const bindings=Object.values(cap.fields),geometry=cap.geometry;
      if(bindings.some((id)=>typeof id!=="string"||!fields.has(id)||fields.get(id).group!==cap.id||fields.get(id).active!==true))editorError("PPB binding");
      if(["p1","p2"].some((key)=>!Array.isArray(geometry[key])||geometry[key].length!==3))editorError("PPB geometry");
      if(cap.geometry_supported) {
        const ids=geometry.p1.concat(geometry.p2,[geometry.radius,geometry.enabled]);
        if(new Set(ids.filter((id)=>typeof id==="string")).size!==8||ids.some((id)=>typeof id!=="string"||!bindings.includes(id)))editorError("PPB binding");
        const spans=ids.slice(0,7);
        if(cap.frame==="body-local" && spans.every(id=>fields.get(id).editable!==false))
          byCapsule.set(cap.id,spans);
      }
    }
    return {...data,_bindings:byCapsule};
  }
  number(value) {
    if(typeof value!=="number" || !Number.isFinite(value) || Math.abs(value)>PHYSICS_PROVIDER_FLOAT_MAX ||
       (value!==0 && Math.fround(value)===0))this._fail("ppbw.float");
    return value;
  }
  _edit(id,value) {super._edit(id,this.number(value));}
  geometry(capsuleId) {
    const ids=this._bindings?.get(capsuleId);
    if(!ids)this._fail("ppbw.transfer");
    const values=ids.map(id=>this._value(id));
    if(values[6]<=0)this._fail("ppbw.transfer");
    return {ids,values};
  }
  state() {
    const state=super.state();
    for(const cap of state.capsules||[])
      cap.transfer_supported=cap.geometry_supported && this._value(cap.geometry.radius)>0;
    return state;
  }
}

class EditorState {
  constructor(bench) {
    this.bench=bench;
    const data=bench._payload;
    this.mode=(data.workspace||{}).mode||(bench.placements.mode==="slots"?"slots":"morphs");
    this.tabs={};this.tabs[this.mode]=editorWorkspaceTab(this.mode,(data.workspace||{}).tab||WORKSPACE_TABS[this.mode][0]);
    this.original=editorClone(data.colliderEditor||{capsules:[],bodies:[],selected:null,bodyMatrices:{},nodeMatrices:{}});
    this.state=editorClone(this.original);this.actions=editorClone(this.original.editActions||[]);
    if(this.original.originalCapsules)this.original.capsules=editorClone(this.original.originalCapsules);
    this.original.selected=null;this.original.changed=[];
    for(const body of this.original.bodies){body.changed=false;body.count=this.original.capsules.filter((cap)=>cap.bone===body.bone).length;}
    this.limits={max_chars:bench.settings.physicsMaxChars,max_fields:bench.settings.physicsMaxFields};
    this.kind=data.physics?.document?.kind??"fsmp";
    this.layers={havok:this.mode!=="physics"||bench.view.colliders,cbpc:true,fsmp:true};
    this.documents=this.makeDocuments(data.physics,data.otherPhysics);
    this.physicsWeight=data.physics?.previewWeight??0;
    this.ppb=new PpbDocumentMirror(data.ppb?.document??null,data.physicsTexts,this.limits);
    for(const [id,value] of Object.entries(data.ppb?.edits||{}))this.ppb._edit(id,value);
    this.binding=editorClone((data.ppb||{}).binding||null);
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
      Object.assign(last.args[2],editorClone(args[2]));return;
    }
    this.actions.push({method,args:editorClone(args)});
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
      for(const cap of current) {cap.changed=body.changed;const length=norm(cap.p2.map((x,i)=>x-cap.p1[i]));cap.length=rnd(length,3);cap.total=rnd(length+2*cap.radius,3);}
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
      actions.push(...editorClone(this.actions));
    }
    const {actions:physics,physicsView}=this.physicsRecipe();
    actions.push(...physics);
    this.ppb.appendRecipe(actions,"ppb");
    if(this.binding)actions.push({method:"ppb_link",args:[this.binding.capsule,this.binding.bone,this.binding.index]});
    if(this.state.available){const selected=this.state.selected;actions.push({method:"collider_select",args:selected?[selected.bone,selected.index]:[null]});}
    actions.push({method:"respect_file_visibility",args:[this.bench.view.respectFileVisibility,this.bench.view.showFileHidden]},
      {method:"workspace_mode",args:[this.mode]},{method:"workspace_tab",args:[editorWorkspaceTab(this.mode,this.tabs[this.mode]||WORKSPACE_TABS[this.mode][0])]});
    return {format:"morphbench-workspace",version:1,source:editorClone(this.bench._payload.source||null),actions,physicsView};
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
  collider_edit_state() {return editorClone(editorOwner(this).state);},
  collider_select(bone,index=0) {const owner=editorOwner(this);if(bone===null)owner.state.selected=null;else{owner.capsule(bone,index,false);owner.state.selected={bone,index};}return this.collider_edit_state();},
  collider_set(bone,index,changes) {
    const owner=editorOwner(this),cap=owner.capsule(bone,index);
    if(!changes||typeof changes!=="object"||Array.isArray(changes)||Object.keys(changes).some((key)=>!["p1","p2","radius"].includes(key))) editorError("changes");
    const next=editorClone(cap);
    for(const key of ["p1","p2"]) if(Object.hasOwn(changes,key)) next[key]=editorVector(changes[key]);
    if(Object.hasOwn(changes,"radius")) {if(typeof changes.radius!=="number"||!Number.isFinite(changes.radius)||!Number.isFinite(Math.fround(changes.radius))||changes.radius<0) editorError("radius");next.radius=changes.radius;}
    const ppb=this._ppb_collider_source(bone,index,next,changes);
    owner.record("collider_set",[bone,index,changes],ppb?{ppb}:{});Object.assign(cap,next);if(ppb)owner.ppb=ppb;owner.state.selected={bone,index};owner.rebuild();return editorClone(cap);
  },
  collider_translate(bone,index,delta) {
    const owner=editorOwner(this),cap=owner.capsule(bone,index),vec=editorVector(delta);
    const p1=cap.p1.map((x,i)=>x+vec[i]),p2=cap.p2.map((x,i)=>x+vec[i]);
    if(this._ppb_target(bone,index)){delta.forEach((value)=>owner.ppb.number(value));p1.concat(p2).forEach((value)=>owner.ppb.number(value));}
    return this.collider_set(bone,index,{p1,p2});
  },
  collider_add(bone,p1,p2,radius) {
    const owner=editorOwner(this),body=owner.state.bodies.find((b)=>b.bone===bone&&b.editable);
    if(!body) editorError("bone");
    if(body.fixedTopology) throw new Error(T.edFixedTopology);
    p1=editorVector(p1);p2=editorVector(p2);
    if(typeof radius!=="number"||!Number.isFinite(radius)||!Number.isFinite(Math.fround(radius))||radius<0) editorError("radius");
    const existing=owner.state.capsules.filter((c)=>c.bone===bone),index=existing.length;
    owner.record("collider_add",[bone,p1,p2,radius],{binding:null});
    const cap={bone,index,p1,p2,radius,material:existing[0]?.material??0,sourceBlock:-1,kind:body.kind,shapeKind:body.shapeKind,editable:true,fixedTopology:false,changed:true};owner.state.capsules.push(cap);owner.state.selected={bone,index};owner.binding=null;owner.rebuild();return editorClone(cap);
  },
  collider_remove(bone,index=0) {
    const owner=editorOwner(this),cap=owner.capsule(bone,index);
    if(cap.fixedTopology) throw new Error(T.edFixedTopology);
    const caps=owner.state.capsules.filter((c)=>c.bone===bone);if(caps.length<=1) editorError("last capsule");
    owner.record("collider_remove",[bone,index],{binding:null});owner.state.capsules=owner.state.capsules.filter((c)=>!(c.bone===bone&&c.index===index));
    owner.state.capsules.filter((c)=>c.bone===bone).forEach((c,i)=>c.index=i);owner.state.selected={bone,index:0};owner.binding=null;owner.rebuild();return this.collider_edit_state();
  },
  collider_reset() {const owner=editorOwner(this);if(!owner.state.available)editorError("skeleton");owner.state=editorClone(owner.original);owner.actions=[];owner.binding=null;owner.rebuild();return this.collider_edit_state();},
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
      nifIdentity:editorClone(this._payload.physics?.nifIdentity ?? null)};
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
  ppb_replace(document) {
    if(!document||document.kind!=="ppb")editorError("document");
    const owner=editorOwner(this);
    const candidate=new PpbDocumentMirror(document,this._payload.physicsTexts,owner.limits);
    owner.checkRecipeSize({ppb:candidate,binding:null});
    owner.ppb=candidate;
    owner.binding=null;
    return this.ppb_state();
  },
  ppb_set(id,value) {
    this._ppb_edit(editorOwner(this).ppb._stage(),id,value);
    return this.ppb_state();
  },
  _ppb_edit(candidate,id,value) {
    candidate._edit(id,value);
    this._ppb_commit_source(candidate,[id]);
  },
  _ppb_commit_source(candidate,changedIds) {
    const owner=editorOwner(this);
    owner.checkRecipeSize({ppb:candidate});
    if(owner.binding){
      const {ids,values}=candidate.geometry(owner.binding.capsule);
      if(changedIds.some((id)=>ids.includes(id))){
        const {bone,index}=owner.binding,cap=owner.capsule(bone,index);
        const changes={p1:editorVector(values.slice(0,3)),p2:editorVector(values.slice(3,6)),radius:values[6]};
        owner.record("collider_set",[bone,index,changes],{ppb:candidate});Object.assign(cap,changes);owner.state.selected={bone,index};owner.rebuild();
      }
    }
    owner.ppb=candidate;
  },
  ppb_state() {
    const owner=editorOwner(this);
    return {...owner.ppb.state(),binding:editorClone(owner.binding)};
  },
  ppb_export() {return editorOwner(this).ppb.export_text();},
  ppb_link(capsuleId,bone,index) {
    const owner=editorOwner(this),{values}=owner.ppb.geometry(capsuleId),cap=owner.capsule(bone,index),changes={p1:editorVector(values.slice(0,3)),p2:editorVector(values.slice(3,6)),radius:values[6]};
    const binding={capsule:capsuleId,bone,index};owner.record("collider_set",[bone,index,changes],{binding});Object.assign(cap,changes);owner.state.selected={bone,index};owner.binding=binding;owner.rebuild();return this.ppb_state();
  },
  ppb_unlink() {editorOwner(this).binding=null;return this.ppb_state();},
  _ppb_target(bone,index) {const binding=editorOwner(this).binding;return !!binding&&binding.bone===bone&&binding.index===index;},
  _ppb_collider_source(bone,index,next,changes) {
    if(!this._ppb_target(bone,index))return null;
    const owner=editorOwner(this),{ids}=owner.ppb.geometry(owner.binding.capsule),candidate=owner.ppb._stage(),values=next.p1.concat(next.p2,[next.radius]).map((value)=>owner.ppb.number(value));
    if(values[6]<=0)owner.ppb._fail("ppbw.transfer");
    for(const [key,indices] of [["p1",[0,1,2]],["p2",[3,4,5]],["radius",[6]]])if(Object.hasOwn(changes,key)){
      (key==="radius"?[changes[key]]:changes[key]).forEach((value)=>owner.ppb.number(value));
      indices.forEach((i)=>candidate._edit(ids[i],values[i]));
    }
    return candidate;
  },
  ppb_to_collider(capsuleId,bone,index) {const {values}=editorOwner(this).ppb.geometry(capsuleId);return this.collider_set(bone,index,{p1:values.slice(0,3),p2:values.slice(3,6),radius:values[6]});},
  ppb_from_collider(capsuleId,bone,index) {
    const owner=editorOwner(this),{ids}=owner.ppb.geometry(capsuleId),cap=owner.capsule(bone,index,false),values=cap.p1.concat(cap.p2,[cap.radius]).map((value)=>owner.ppb.number(value));
    if(cap.radius<=0)editorError("PPB radius");
    const candidate=owner.ppb._stage();ids.forEach((id,i)=>candidate._edit(id,values[i]));
    this._ppb_commit_source(candidate,ids);
    return this.ppb_state();
  },
  workspace_recipe() {return editorOwner(this).recipe();},
  morph_recipe() {
    const source=this._payload.morphSource;
    if(!source)throw Error(T.edMorphSource);
    return {format:"morphbench-workspace",version:1,source:null,
      actions:[{method:"morph_restore",args:[editorClone(source),Array.from(this._sliders)]}]};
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
    const owner=editorOwner(this),before={state:editorClone(owner.state),actions:editorClone(owner.actions),mode:owner.mode,tabs:editorClone(owner.tabs),documents:{...owner.documents},kind:owner.kind,layers:owner.layers,physicsWeight:owner.physicsWeight,ppb:owner.ppb,binding:editorClone(owner.binding),placementMode:this.placements.mode,colliders:this.view.colliders,bumper:this.view.bumper,respectFileVisibility:this.view.respectFileVisibility,showFileHidden:this.view.showFileHidden};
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
