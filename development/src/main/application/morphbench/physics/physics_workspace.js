"use strict";
// Numeric owner for normalized source spans; raw provider formats are parsed by the server.
// Static configured geometry only. Keep the generic math in sync with PhysicsWorkspace.
const CONTACT_CONTEXT_HOLDS=["actor_specific_config","nondefault_scale_weight","ambiguous_role","undeclared_node","late_role_declaration"];
const PHYSICS_PROVIDER_FLOAT_MAX=3.4028234663852886e38;
const FSMP_SPRING_VECTORS=["linear","angular"].flatMap((kind)=>["Stiffness","Damping","Equilibrium"].map(
  (parameter)=>[`${kind}_${parameter.toLowerCase()}`,kind+parameter]));

function validPhysicsSourceName(name) {
  return typeof name === "string" && !!name.trim() && name !== "." && name !== ".." &&
    Array.from(name).length <= 255 && !/[<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]/u.test(name);
}

function cbpcContactComponent(low, high, weight, mix, radius) {
  const lo = Math.fround(low), hi = Math.fround(high);
  if (radius && (weight === 0 || weight === 100)) return weight === 0 ? lo : hi;
  return Math.fround(lo + Math.fround(Math.fround(hi - lo) * mix));
}

// Shared by node-local contacts and constraint frames. The fourth component of a
// contact endpoint is a radius and is scaled separately from the coordinates.
function physicsProjection(basis,origin) {
  const rows=basis.slice(0,3);
  return ([x,y,z])=>rows.map((r,i)=>(origin?origin[i]:r[3])+(r[0]*x+r[1]*y+r[2]*z));
}

function projectedCurve(points, world, emit) {
  let a=world(points[0]);
  for(let i=1;i<points.length;i++) {
    const b=world(points[i]);
    emit(a.slice(),b);
    a=b;
  }
}

class PhysicsWorkspaceMirror {
  constructor(document=null,texts={},limits={}) {
    this._document=null;this._edits=Object.create(null);this._source=[];this._texts=texts;this._contactRadii=new Set();
    this._maxChars=limits.max_chars===undefined?2000000:limits.max_chars;this._maxFields=limits.max_fields===undefined?20000:limits.max_fields;
    if(!Number.isInteger(this._maxChars)||!Number.isInteger(this._maxFields)||this._maxChars<=0||this._maxFields<=0)this._fail("physicsw.size");
    if(document!==null)Object.assign(this,this._validate(document));
  }
  _clone(value) {return JSON.parse(JSON.stringify(value));}
  _message(key,values={}) {
    return String(this._texts[key]||key).replace(/%\((\w+)\)[sdfg]/g,(match,name)=>Object.prototype.hasOwnProperty.call(values,name)?String(values[name]):match);
  }
  _fail(key,values={}) {throw new Error(this._message(key,values));}
  _finite(value) {
    if(typeof value!=="number"||!Number.isFinite(value))this._fail("physicsw.finite");
    return value;
  }
  replace(document) {
    Object.assign(this,this._validate(document));
    return this.state();
  }
  _validate(document) {
    const plain=(value)=>value===null||typeof value==="string"||typeof value==="boolean"||
      (typeof value==="number"&&Number.isFinite(value))||(Array.isArray(value)&&value.every(plain))||
      (value&&Object.getPrototypeOf(value)===Object.prototype&&Object.values(value).every(plain));
    if(!document||!plain(document)||typeof document.text!=="string"||!["fsmp","cbpc","ppb"].includes(document.kind)||
      !Array.isArray(document.fields)||!["records","groups","warnings"].every((key)=>document[key]===undefined||Array.isArray(document[key])))this._fail("physicsw.document");
    const candidate=this._clone(document),source=Array.from(candidate.text),ids=new Set(),spans=[];
    if(source.length>this._maxChars||candidate.fields.length>this._maxFields)this._fail("physicsw.size");
    if ("sourceName" in candidate && !validPhysicsSourceName(candidate.sourceName)) this._fail("physicsw.document");
    if ("sourceMeshSha256" in candidate && (typeof candidate.sourceMeshSha256!=="string" ||
        !/^[a-f0-9]{64}$/.test(candidate.sourceMeshSha256)))this._fail("physicsw.document");
    if ("sourceMesh" in candidate && candidate.sourceMesh !== null) {
      const mesh = candidate.sourceMesh;
      if (!mesh || typeof mesh !== "object" || Array.isArray(mesh) || Object.keys(mesh).length !== 2 ||
          typeof mesh.id !== "string" || mesh.id.length !== 64 || /[^a-f0-9]/.test(mesh.id) ||
          !validPhysicsSourceName(mesh.name)) this._fail("physicsw.document");
    }
    for(const field of candidate.fields) {
      if(!field||typeof field!=="object"||typeof field.id!=="string"||!field.id||ids.has(field.id)||
        !Number.isInteger(field.start)||!Number.isInteger(field.end)||field.start<0||field.start>=field.end||field.end>source.length||
        !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(source.slice(field.start,field.end).join("")))this._fail("physicsw.document");
      this._finite(field.value);
      if(field.minimum!==undefined)this._finite(field.minimum);
      if(field.value!==Number(source.slice(field.start,field.end).join("")))this._fail("physicsw.document");
      ids.add(field.id);spans.push([field.start,field.end]);
    }
    spans.sort((a,b)=>a[0]-b[0]);
    if(spans.some((span,index)=>index>0&&spans[index-1][1]>span[0]))this._fail("physicsw.document");
    const groupIds=new Set(),recordIds=new Set(),contactRadii=new Set(),contactCoordinates=new Set(),fieldsById=new Map(candidate.fields.map((field)=>[field.id,field]));
    for(const group of candidate.groups||[]) {
      if(!group||typeof group!=="object"||typeof group.id!=="string"||groupIds.has(group.id))this._fail("physicsw.document");
      groupIds.add(group.id);
    }
    for(const record of candidate.records||[]) {
      if(!record||typeof record!=="object"||!["raw","limits","contact"].includes(record.type)||typeof record.id!=="string"||recordIds.has(record.id))this._fail("physicsw.document");
      recordIds.add(record.id);
      if(record.type==="limits"&&(typeof record.range_supported!=="boolean"||typeof record.frame_supported!=="boolean"||
        !record.frame||Array.isArray(record.frame)||typeof record.frame!=="object"||
        (record.frame.body!==undefined&&typeof record.frame.body!=="string")||
        ["body_a","body_b"].some((key)=>record[key]!==undefined&&typeof record[key]!=="string")||
        ["linear","angular"].some((key)=>!record[key]||Array.isArray(record[key])||typeof record[key]!=="object")))this._fail("physicsw.document");
      for(const key of ["setup_node_joint_frames","setup_on_nif","rest_node_joint_frames","world_origin","world_axes","mesh_guide","attachment_setup"])delete record[key];
      if(record.type==="limits") {
        const requested=record.requested_linear_reference===undefined?(record.linear_reference===undefined?null:record.linear_reference):record.requested_linear_reference;
        if(requested!==null&&!["A","B"].includes(requested))this._fail("physicsw.document");
        for(const [name,tag] of FSMP_SPRING_VECTORS) {
          const binding=record[name+"_fields"];
          if(binding===undefined||binding===null)continue;
          if(!Array.isArray(binding)||binding.length!==3)this._fail("physicsw.document");
          for(const [index,id] of binding.entries()) {
            if(id===null)continue;
            const field=fieldsById.get(id);
            if(!field||field.label!==`${tag}.${"xyz"[index]}`||field.group!==record.group)this._fail("physicsw.document");
          }
        }
        Object.assign(record,{linear_reference:requested,requested_linear_reference:requested,
          effective_linear_reference:null,linear_reference_scope:"source_request_only"});
      }
      if(record.type==="contact") {
        if(record.contact_context!==undefined&&![null,"source_snippet","declared",...CONTACT_CONTEXT_HOLDS].includes(record.contact_context))this._fail("physicsw.document");
        const count=record.shape==="sphere"?1:record.shape==="capsule"?2:null,geometry=record.geometry;
        if(!count||typeof record.node!=="string"||!record.node||!geometry||typeof geometry!=="object"||Array.isArray(geometry)||typeof record.weighted!=="boolean")this._fail("physicsw.document");
        for(const side of ["low","high"]) {
          if(!Array.isArray(geometry[side])||geometry[side].length!==count||geometry[side].some((end)=>!Array.isArray(end)||end.length!==4||end.some((value)=>value!==null&&(typeof value!=="string"||!ids.has(value)))))this._fail("physicsw.document");
          const bound=geometry[side].flat().filter((id)=>id!==null);
          if(new Set(bound).size!==bound.length)this._fail("physicsw.document");
          for(const end of geometry[side]){end.slice(0,3).filter((id)=>id!==null).forEach((id)=>contactCoordinates.add(id));if(end[3]!==null)contactRadii.add(end[3]);}
        }
        if(!record.weighted&&JSON.stringify(geometry.low)!==JSON.stringify(geometry.high))this._fail("physicsw.document");
      }
    }
    for(const id of contactRadii)if(contactCoordinates.has(id)||(fieldsById.get(id).minimum!==undefined&&fieldsById.get(id).minimum!==0))this._fail("physicsw.document");
    if((candidate.warnings||[]).some((row)=>!row||Array.isArray(row)||typeof row!=="object"))this._fail("physicsw.document");
    candidate.groups=candidate.groups||[];candidate.records=candidate.records||[];candidate.warnings=candidate.warnings||[];
    return {_fields:fieldsById, _document:candidate, _source:source,
            _edits:Object.create(null), _contactRadii:contactRadii};
  }
  _stage() {
    // The source and its lookup table are read-only. Only the numeric overrides change.
    const staged=Object.assign(Object.create(Object.getPrototypeOf(this)),this);
    staged._edits=Object.assign(Object.create(null),this._edits);
    return staged;
  }
  recipeSize() {return this._document ? 1+Object.keys(this._edits).length : 0;}
  appendRecipe(actions, prefix) {
    if (!this._document) return;
    actions.push({method:prefix+"_replace", args:[this._clone(this._document)]});
    for (const args of Object.entries(this._edits)) actions.push({method:prefix+"_set",args});
  }
  edits() {return {...this._edits};}
  _value(id) {return this._edits[id] ?? this._fields.get(id).value;}
  set(fieldId,value) {
    this._edit(fieldId,value);
    return this.state();
  }
  _edit(fieldId,value) {
    this._finite(value);
    if(!this._document)this._fail("physicsw.empty");
    const field=this._fields.get(fieldId);
    if(!field)this._fail("physicsw.field",{field:fieldId});
    if(field.editable===false)this._fail("physicsw.readonly",{field:fieldId});
    if((this._contactRadii.has(fieldId)&&value<0)||(field.minimum!==undefined&&value<field.minimum))this._fail("physicsw.contactRadius");
    if(value===field.value)delete this._edits[fieldId];
    else {
      if(this._document.kind!=="ppb"&&Math.abs(value)>PHYSICS_PROVIDER_FLOAT_MAX)this._fail("physicsw.providerFloat");
      this._edits[fieldId]=value;
    }
  }
  state() {
    if(!this._document)return {kind:null,text:"",fields:[],groups:[],records:[],warnings:[],dirty:false,document:null,edits:{}};
    const result=this._clone(this._document);
    for(const field of result.fields) {
      field.changed=Object.prototype.hasOwnProperty.call(this._edits,field.id);
      if(field.changed)field.value=this._edits[field.id];
    }
    result.dirty=Object.keys(this._edits).length>0;result.document=this._clone(this._document);result.edits=this.edits();return result;
  }
  export_text() {
    if(!this._document)this._fail("physicsw.empty");
    const edits=this._document.fields.filter((field)=>Object.prototype.hasOwnProperty.call(this._edits,field.id)).sort((a,b)=>a.start-b.start);
    const parts=[];let cursor=0;
    for(const field of edits) {
      const value=this._edits[field.id],replacement=Object.is(value,-0)?"-0":String(value);
      parts.push(this._source.slice(cursor,field.start).join(""),replacement);cursor=field.end;
    }
    parts.push(this._source.slice(cursor).join(""));return parts.join("");
  }
  _matrix(frame) {
    if(frame&&!Array.isArray(frame)){if(["ragdoll","havok","body"].includes(frame.source))return null;frame=frame.matrix;}
    if(!Array.isArray(frame)||frame.length!==4||frame.some((row)=>!Array.isArray(row)||row.length!==4||row.some((value)=>typeof value!=="number"||!Number.isFinite(value))))return null;
    if(frame[3].some((value,index)=>value!==[0,0,0,1][index]))return null;
    const columns=[0,1,2].map((col)=>[0,1,2].map((row)=>frame[row][col]));
    const lengths=columns.map((col)=>Math.sqrt(col.reduce((total,value)=>total+value*value,0))),epsilon=1e-6;
    if(lengths.some((size)=>!Number.isFinite(size)||size<=0)||Math.max(...lengths)-Math.min(...lengths)>epsilon*Math.max(...lengths))return null;
    for(let a=0;a<3;a++)for(let b=a+1;b<3;b++)if(Math.abs(columns[a].reduce((total,value,index)=>total+value*columns[b][index],0))>epsilon*lengths[a]*lengths[b])return null;
    const m=frame,det=m[0][0]*(m[1][1]*m[2][2]-m[1][2]*m[2][1])-m[0][1]*(m[1][0]*m[2][2]-m[1][2]*m[2][0])+m[0][2]*(m[1][0]*m[2][1]-m[1][1]*m[2][0]);
    return det>0?frame:null;
  }
  _rotate(quaternion) {
    const size=Math.sqrt(quaternion.reduce((total,value)=>total+value*value,0));
    if(!Number.isFinite(size)||size===0)return null;
    const [x,y,z,w]=quaternion.map((value)=>value/size);
    return [[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
      [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
      [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]];
  }
  _jointFrame(node,origin,rotation) {
    const axes=[0,1,2].map((row)=>[0,1,2].map((col)=>[0,1,2].reduce((sum,k)=>sum+node[row][k]*rotation[k][col],0)));
    return {axes,centre:physicsProjection(node)(origin)};
  }
  _localFrames(record,frames,{axes,centre}) {
    const localJoint=(frame)=>{
      const node=this._matrix(frame);if(!node)return null;
      const columns=[0,1,2].map((col)=>[0,1,2].map((rowno)=>node[rowno][col]));
      const cofactors=[0,1,2].map((rowno)=>{const a=columns[(rowno+1)%3],b=columns[(rowno+2)%3];
        return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];});
      const determinant=columns[0].reduce((sum,value,k)=>sum+value*cofactors[0][k],0);
      if(!Number.isFinite(determinant)||determinant<=0)return null;
      const inverse=cofactors.map((row)=>row.map((value)=>value/determinant));
      const matrix=[0,1,2].map((rowno)=>[0,1,2].map((col)=>[0,1,2].reduce((sum,k)=>sum+inverse[rowno][k]*axes[k][col],0))
        .concat([0,1,2].reduce((sum,k)=>sum+inverse[rowno][k]*(centre[k]-node[k][3]),0)));
      matrix.push([0,0,0,1]);return matrix.flat().every(Number.isFinite)?matrix:null;
    };
    return Object.fromEntries(["a","b"].map((side)=>{
      const body=record["body_"+side]||"";
      return [side,{body,matrix:localJoint(frames[body])}];
    }));
  }
  _setup(row,frames,reference,origin,rotation,out=row) {
    if(reference?.info.state!=="ready")return;
    const rest=out.rest_node_joint_frames,{a,b}=rest,source=row.frame.source,setup=reference.frames;
    if(a.body===b.body||!["frameInA","frameInB"].includes(source)||!a.matrix||!b.matrix||
       !Object.hasOwn(setup,a.body)||!Object.hasOwn(setup,b.body)||setup[a.body].root!==setup[b.body].root||
       !(setup[a.body].affected||setup[b.body].affected))return;
    const side=source==="frameInA"?"b":"a",anchor=side==="b"?a.body:b.body;
    const node=this._matrix(setup[anchor]);
    if(!node||row.frame.body!==anchor)return;
    const joint=this._localFrames(row,setup,this._jointFrame(node,origin,rotation));
    const xyz=[0,1,2];
    const unit=(matrix)=>xyz.map((col)=>{
      const size=Math.hypot(...xyz.map((r)=>matrix[r][col]));
      return xyz.map((r)=>matrix[r][col]/size);
    });
    for(const item of Object.values(joint)) {
      if(!this._matrix(item.matrix))return;
      const axes=unit(item.matrix);
      for(const col of xyz)for(const r of xyz)item.matrix[r][col]=axes[col][r];
      item.local_source=setup[item.body].local;
    }
    const before=rest[side].matrix,after=joint[side].matrix,L=unit(before);
    const d=L.map((axis)=>xyz.map((col)=>xyz.reduce((sum,k)=>sum+axis[k]*after[k][col],0)));
    const sine=Math.hypot(d[0][1]-d[1][0],d[0][2]-d[2][0],d[1][2]-d[2][1])/2;
    const turn_deg=Math.atan2(sine,(d[0][0]+d[1][1]+d[2][2]-1)/2)*180/Math.PI;
    const shift_gu=Math.hypot(...xyz.map((r)=>after[r][3]-before[r][3]));
    const display=physicsProjection(this._matrix(frames[joint[side].body]))(xyz.map((r)=>after[r][3]));
    if(![turn_deg,shift_gu,...display].every(Number.isFinite))return;
    out.setup_node_joint_frames=joint;
    out.setup_on_nif={side,origin:display,shift_gu,turn_deg};
  }
  _attachment(row,frames,reference,mesh,binding,origin,rotation) {
    if(typeof binding!=="string"||reference?.info.state!=="ready")return;
    const rest=Object.create(null),setup=Object.create(null),parents=Object.create(null);
    for(const body of [row.body_a,row.body_b]) {
      if(Object.hasOwn(frames,body)&&Object.hasOwn(reference.frames,body)) {
        rest[body]=frames[body]; setup[body]=reference.frames[body];
      } else {
        const extra=Object.hasOwn(mesh.frames,body)?mesh.frames[body]:null,mount=extra?.attachment;
        if(!mount)return;
        rest[body]=mount.rest; setup[body]=mount.setup;
        parents[body]={parent:mount.parent,block:extra.block};
      }
    }
    const anchor=this._matrix(rest[row.frame.body]);
    if(!anchor||!Object.keys(parents).length)return;
    const joint=this._jointFrame(anchor,origin,rotation);
    const trial={rest_node_joint_frames:this._localFrames(row,rest,joint)};
    this._setup(row,rest,{info:reference.info,frames:setup},origin,rotation,trial);
    if(trial.setup_on_nif) {
      row.attachment_setup={...trial,parents,nif_origin:joint.centre,nifSha256:mesh.sha256,binding};
    }
  }
  _contactWire(endpoints,segments,world,record) {
    const lines=[],kind="contact_"+record.shape;
    const curve=(points,axis)=>projectedCurve(points,world,(a,b)=>lines.push({kind,record:record.id,axis,a,b}));
    const sphere=(endpoint)=>{
      for(let axis=0;axis<3;axis++) {
        const points=[];
        for(let step=0;step<=segments;step++){const angle=2*Math.PI*step/segments,point=endpoint.slice(0,3);point[(axis+1)%3]+=endpoint[3]*Math.cos(angle);point[(axis+2)%3]+=endpoint[3]*Math.sin(angle);points.push(point);}
        curve(points,["x","y","z"][axis]);
      }
    };
    if(endpoints.length===1){sphere(endpoints[0]);return lines;}
    const [a,b]=endpoints,delta=[0,1,2].map((index)=>b[index]-a[index]),length=Math.sqrt(delta.reduce((total,value)=>total+value*value,0));
    if(!Number.isFinite(length))return null;
    if(length<=Math.abs(a[3]-b[3])){sphere(a[3]>=b[3]?a:b);return lines;}
    const u=delta.map((value)=>value/length),reference=[0,0,0];let least=0;
    for(let index=1;index<3;index++)if(Math.abs(u[index])<Math.abs(u[least]))least=index;
    reference[least]=1;
    const cross=(left,right)=>[left[1]*right[2]-left[2]*right[1],left[2]*right[0]-left[0]*right[2],left[0]*right[1]-left[1]*right[0]];
    let v=cross(u,reference);const vlength=Math.sqrt(v.reduce((total,value)=>total+value*value,0));v=v.map((value)=>value/vlength);
    const w=cross(u,v),cosine=(a[3]-b[3])/length,sine=Math.sqrt(Math.max(0,1-cosine*cosine)),rings=[[],[]];
    for(let step=0;step<=segments;step++) {
      const angle=2*Math.PI*step/segments,normal=[0,1,2].map((index)=>cosine*u[index]+sine*(Math.cos(angle)*v[index]+Math.sin(angle)*w[index]));
      endpoints.forEach((endpoint,index)=>rings[index].push([0,1,2].map((axis)=>endpoint[axis]+endpoint[3]*normal[axis])));
    }
    rings.forEach((ring)=>curve(ring,"surface"));
    for(let index=0;index<segments;index++)lines.push({kind,record:record.id,axis:"surface",a:world(rings[0][index]),b:world(rings[1][index])});
    const tangent=Math.acos(Math.max(-1,Math.min(1,cosine)));
    for(const [endpoint,lower,upper] of [[a,tangent,Math.PI],[b,0,tangent]])for(const direction of [v,w,v.map((value)=>-value),w.map((value)=>-value)]) {
      const points=[];
      for(let step=0;step<=segments;step++){const angle=lower+(upper-lower)*step/segments;points.push([0,1,2].map((index)=>endpoint[index]+endpoint[3]*(Math.cos(angle)*u[index]+Math.sin(angle)*direction[index])));}
      curve(points,"surface");
    }
    return lines;
  }
  envelopes(frames={},options={}) {
    frames=frames||{};
    const radius=this._finite(options.angular_radius===undefined?1:options.angular_radius),segments=options.angular_segments===undefined?24:options.angular_segments;
    const weight=this._finite(options.weight===undefined?0:options.weight),contactSegments=options.contact_segments===undefined?24:options.contact_segments;
    if(weight<0||weight>100)this._fail("physicsw.contactWeight");
    if(radius<=0||!Number.isInteger(segments)||segments<1||segments>256||!Number.isInteger(contactSegments)||contactSegments<3||contactSegments>256)this._fail("physicsw.geometry");
    const state=this._document||{fields:[],records:[],warnings:[]};
    const values=Object.fromEntries(state.fields.map(({id})=>[id,this._value(id)]));
    const source=state.sourceMesh,mesh=options.meshSource;
    let meshBinding;
    if(mesh && state.kind==="fsmp" && source?.id===mesh.identity.id && source.name===mesh.identity.name &&
       state.sourceMeshSha256===mesh.sha256 && state.sourceName)meshBinding=mesh.bindings[state.sourceName.toLowerCase()];
    const contactWeight = Math.fround(weight), contactMix = Math.fround(contactWeight * Math.fround(0.01));
    const contactContexts=new Map(state.records.filter((row)=>row.type==="contact").map((row)=>[row.node,row.contact_context]));
    const result={mode:"configured_limits",weight,records:[],lines:[],warnings:this._clone(state.warnings)};
    const reference=state.kind==="fsmp"?options.reference:null;
    if(reference)result.fsmp_reference={...reference.info};
    const vector=(items,size)=>{
      if(!Array.isArray(items)||items.length!==size)return null;
      const out=[];
      for(const item of items) {
        const value=typeof item==="string"&&Object.prototype.hasOwnProperty.call(values,item)?values[item]:item;
        if(!Number.isFinite(value)||Math.abs(value)>PHYSICS_PROVIDER_FLOAT_MAX)return null;
        out.push(value);
      }
      return out;
    };
    const warning=(code,key,record,args={})=>result.warnings.push({code,message:this._message(key,args),record:record.id});
    for(const record of state.records) {
      const row=this._clone(record);result.records.push(row);
      if(record.type==="contact") {
        Object.assign(row,{weight,status:"invalid_geometry",local_endpoints:null,world_endpoints:null});
        const geometry=record.geometry,low=geometry.low.map((end)=>vector(end,4)),high=geometry.high.map((end)=>vector(end,4));
        if(low.concat(high).some((end)=>!end||end[3]<0)){warning("invalid_contact","physicsw.invalidContact",record);continue;}
        const ends = low.map((end, index) => end.map((lo, axis) =>
          cbpcContactComponent(lo, high[index][axis], contactWeight, contactMix, axis === 3)));
        if(ends.flat().some((value)=>!Number.isFinite(value))){warning("invalid_contact","physicsw.invalidContact",record);continue;}
        row.local_endpoints=ends;
        const name=record.node;
        let context=record.contact_context;
        if(!CONTACT_CONTEXT_HOLDS.includes(context)&&contactContexts.get(name)==="nondefault_scale_weight")context="nondefault_scale_weight";
        if(CONTACT_CONTEXT_HOLDS.includes(context)){Object.assign(row,{status:"withheld_configured_context",contact_context:context});warning("contact_context_withheld","physicsw.contactContextWithheld",record);continue;}
        const node=this._matrix(frames&&frames[name]);
        if(!node){row.status=frames&&Object.prototype.hasOwnProperty.call(frames,name)?"unsupported_frame":"unresolved_node";warning("missing_frame","physicsw.unresolvedContact",record,{name});continue;}
        const scale=Math.sqrt([0,1,2].reduce((total,index)=>total+node[index][0]*node[index][0],0));
        const world=physicsProjection(node);
        const worldEnds=ends.map((end)=>world(end).concat(end[3]*scale));
        const worldLines=this._contactWire(ends,contactSegments,world,record);
        if(!worldLines||!worldEnds.every((end)=>end.every(Number.isFinite))||
           worldLines.some(({a,b})=>!a.every(Number.isFinite)||!b.every(Number.isFinite))) {
          warning("invalid_contact","physicsw.invalidContact",record);continue;
        }
        Object.assign(row,{status:"resolved",world_endpoints:worldEnds});result.lines.push(...worldLines);continue;
      }
      row.linear=null;row.angular=null;
      if(record.type!=="limits")continue;
      for(const [name] of FSMP_SPRING_VECTORS) {
        const binding=name+"_fields";
        if(!Object.prototype.hasOwnProperty.call(row,binding))continue;
        row["declared_"+name]=vector(row[binding],3);
        delete row[binding];
      }
      if(!record.range_supported)continue;
      for(const kind of ["linear","angular"]) {
        const bounds=record[kind]||{},lower=vector(bounds.lower,3)?.map(Math.fround),upper=vector(bounds.upper,3)?.map(Math.fround);
        if(!lower||!upper){warning("missing_limits","physicsw.missingLimits",record,{kind});continue;}
        row[kind]=["x","y","z"].map((axis,index)=>({axis,lower:lower[index],upper:upper[index],status:lower[index]>upper[index]?"unconstrained":lower[index]===upper[index]?"locked":"limited"}));
      }
      if(Object.hasOwn(record,"anchor_com")) {
        const com=vector(record.anchor_com,7);
        if(!com||com.slice(0,6).some(value=>value!==0)||!com[6]){warning("body_offset","physicsw.bodyOffset",record);continue;}
      }
      const frame=record.frame||{};
      const driver=typeof meshBinding==="string" && !Object.hasOwn(frames,frame.body) && Object.hasOwn(mesh.frames,frame.body)
        ? mesh.frames[frame.body] : null;
      const node=this._matrix(driver||frames[frame.body]),origin=vector(frame.origin,3)?.map(Math.fround),basis=vector(frame.basis,4)?.map(Math.fround),rotation=basis?this._rotate(basis):null;
      if(!record.frame_supported||!node||!origin||!rotation){warning("missing_frame","physicsw.missingFrame",record,{name:frame.body||""});continue;}
      const {axes,centre}=this._jointFrame(node,origin,rotation);
      if(axes.flat().concat(centre).some((value)=>!Number.isFinite(value))){warning("missing_frame","physicsw.missingFrame",record,{name:frame.body||""});continue;}
      const world=physicsProjection(axes,centre);
      const axisVectors=[0,1,2].map((col)=>[0,1,2].map((rowno)=>axes[rowno][col]));
      let lines=result.lines;
      if(driver) {
        row.mesh_guide={block:driver.block,nifSha256:mesh.sha256,binding:meshBinding,origin:centre,axes:axisVectors};
        warning("missing_frame","physicsw.meshGuide",record,{name:frame.body});
        result.mesh_lines??=[];
        lines=result.mesh_lines;
      } else {
        row.world_origin=centre;
        row.world_axes=axisVectors;
        row.rest_node_joint_frames=this._localFrames(record,frames,{axes,centre});
        this._setup(row,frames,reference,origin,rotation);
      }
      this._attachment(row,frames,reference,mesh,meshBinding,origin,rotation);
      const emit=(kind,axis,a,b)=>{
        if(a.every(Number.isFinite)&&b.every(Number.isFinite))lines.push({kind,record:record.id,axis,a,b});
      };
      const line=(kind,axis,a,b)=>emit(kind,axis,world(a),world(b));
      if(row.linear) {
        row.linear.forEach((limit,index)=>{if(limit.status==="unconstrained")return;const a=[0,0,0],b=[0,0,0];a[index]=limit.lower;b[index]=limit.upper;line("linear_axis",["x","y","z"][index],a,b);});
        if(row.linear.every((limit)=>limit.status!=="unconstrained")) {
          const corners=[];for(const x of [row.linear[0].lower,row.linear[0].upper])for(const y of [row.linear[1].lower,row.linear[1].upper])for(const z of [row.linear[2].lower,row.linear[2].upper])corners.push([x,y,z]);
          corners.forEach((a,index)=>{for(let axis=0;axis<3;axis++){const other=index^(1<<(2-axis));if(index<other)line("linear_box",["x","y","z"][axis],a,corners[other]);}});
        }
      }
      if(row.angular) {
        row.angular_glyph_radius=radius;
        row.angular.forEach((limit,index)=>{
          if(limit.status==="unconstrained")return;
          if(limit.upper-limit.lower>2*Math.PI){warning("angular_revolution","physicsw.angularRevolution",record);return;}
          const points=[];
          for(let step=0;step<=segments;step++){const angle=limit.lower+(limit.upper-limit.lower)*step/segments,point=[0,0,0];point[(index+1)%3]=radius*Math.cos(angle);point[(index+2)%3]=radius*Math.sin(angle);points.push(point);}
          projectedCurve(points,world,(a,b)=>emit("angular_glyph",["x","y","z"][index],a,b));
        });
      }
    }
    return result;
  }
}
