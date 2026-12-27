"use strict";
// Havok and PPB share body-local capsule bindings and the same edit transaction.
const editorVector = (value) => {
  if(!Array.isArray(value)||value.length!==3||value.some((x)=>typeof x!=="number"||!Number.isFinite(x)||!Number.isFinite(Math.fround(x)))) editorError("vector");
  return value.map(Math.fround);
};
const editorPoint = (matrix,point) => physicsProjection(matrix)(point);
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
  const points=[],indices=[],project=physicsProjection(matrix);
  for(const [base,radius] of levels) for(let i=0;i<seg;i++) {
    const angle=2*Math.PI*i/seg;
    points.push(...project(base.map((x,j)=>x+cap.radius*radius*(Math.cos(angle)*u[j]+Math.sin(angle)*v[j]))));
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

Object.assign(BenchMirror.prototype,{
  collider_edit_state() {return cloneJSON(editorOwner(this).state);},
  collider_select(bone,index=0) {const owner=editorOwner(this);if(bone===null)owner.state.selected=null;else{owner.capsule(bone,index,false);owner.state.selected={bone,index};}return this.collider_edit_state();},
  collider_set(bone,index,changes) {
    const owner=editorOwner(this),cap=owner.capsule(bone,index);
    if(!changes||typeof changes!=="object"||Array.isArray(changes)||Object.keys(changes).some((key)=>!["p1","p2","radius"].includes(key))) editorError("changes");
    const next=cloneJSON(cap);
    for(const key of ["p1","p2"]) if(Object.hasOwn(changes,key)) next[key]=editorVector(changes[key]);
    if(Object.hasOwn(changes,"radius")) {if(typeof changes.radius!=="number"||!Number.isFinite(changes.radius)||!Number.isFinite(Math.fround(changes.radius))||changes.radius<0) editorError("radius");next.radius=changes.radius;}
    const ppb=this._ppb_collider_source(bone,index,next,changes);
    owner.record("collider_set",[bone,index,changes],ppb?{ppb}:{});Object.assign(cap,next);if(ppb)owner.ppb=ppb;owner.state.selected={bone,index};owner.rebuild();return cloneJSON(cap);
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
    const cap={bone,index,p1,p2,radius,material:existing[0]?.material??0,sourceBlock:-1,kind:body.kind,shapeKind:body.shapeKind,editable:true,fixedTopology:false,changed:true};owner.state.capsules.push(cap);owner.state.selected={bone,index};owner.binding=null;owner.rebuild();return cloneJSON(cap);
  },
  collider_remove(bone,index=0) {
    const owner=editorOwner(this),cap=owner.capsule(bone,index);
    if(cap.fixedTopology) throw new Error(T.edFixedTopology);
    const caps=owner.state.capsules.filter((c)=>c.bone===bone);if(caps.length<=1) editorError("last capsule");
    owner.record("collider_remove",[bone,index],{binding:null});owner.state.capsules=owner.state.capsules.filter((c)=>!(c.bone===bone&&c.index===index));
    owner.state.capsules.filter((c)=>c.bone===bone).forEach((c,i)=>c.index=i);owner.state.selected={bone,index:0};owner.binding=null;owner.rebuild();return this.collider_edit_state();
  },
  collider_reset() {const owner=editorOwner(this);if(!owner.state.available)editorError("skeleton");owner.state=cloneJSON(owner.original);owner.actions=[];owner.binding=null;owner.rebuild();return this.collider_edit_state();},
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
    return {...owner.ppb.state(),binding:cloneJSON(owner.binding)};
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
});
