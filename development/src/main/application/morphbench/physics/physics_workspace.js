"use strict";
// Numeric owner for normalized source spans; raw provider formats are parsed by the server.
// Static configured geometry only. Keep the generic math in sync with PhysicsWorkspace.
function validPhysicsSourceName(name) {
  return typeof name === "string" && !!name.trim() && name !== "." && name !== ".." &&
    Array.from(name).length <= 255 && !/[<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]/u.test(name);
}

class PhysicsWorkspaceMirror {
  constructor(document=null,texts={},limits={}) {
    this._document=null;this._edits=Object.create(null);this._source=[];this._texts=texts;this._contactRadii=new Set();
    this._maxChars=limits.max_chars===undefined?2000000:limits.max_chars;this._maxFields=limits.max_fields===undefined?20000:limits.max_fields;
    if(!Number.isInteger(this._maxChars)||!Number.isInteger(this._maxFields)||this._maxChars<=0||this._maxFields<=0)this._fail("physicsw.size");
    if(document!==null)Object.assign(this,this._validate(document));
  }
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
    const candidate=cloneJSON(document),source=Array.from(candidate.text),fieldsById=new Map(),spans=[];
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
      if(!field||typeof field!=="object"||typeof field.id!=="string"||!field.id||fieldsById.has(field.id)||
        !Number.isInteger(field.start)||!Number.isInteger(field.end)||field.start<0||field.start>=field.end||field.end>source.length)this._fail("physicsw.document");
      const token=source.slice(field.start,field.end).join("");
      if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(token))this._fail("physicsw.document");
      this._finite(field.value);
      if(field.minimum!==undefined)this._finite(field.minimum);
      if(field.value!==Number(token))this._fail("physicsw.document");
      fieldsById.set(field.id,field);spans.push([field.start,field.end]);
    }
    spans.sort((a,b)=>a[0]-b[0]);
    if(spans.some((span,index)=>index>0&&spans[index-1][1]>span[0]))this._fail("physicsw.document");
    const groupIds=new Set(),recordIds=new Set(),contactRadii=new Set(),contactCoordinates=new Set();
    for(const group of candidate.groups||[]) {
      if(!group||typeof group!=="object"||typeof group.id!=="string"||groupIds.has(group.id))this._fail("physicsw.document");
      groupIds.add(group.id);
    }
    const fail=(key)=>this._fail(key);
    for(const record of candidate.records||[]) {
      if(!record||typeof record!=="object"||!["raw","limits","contact"].includes(record.type)||typeof record.id!=="string"||recordIds.has(record.id))this._fail("physicsw.document");
      recordIds.add(record.id);
      for(const key of ["setup_node_joint_frames","setup_on_nif","rest_node_joint_frames","world_origin","world_axes","mesh_guide","attachment_setup"])delete record[key];
      if(record.type==="limits")validateLimits(record,fieldsById,fail);
      if(record.type==="contact")validateContact(record,fieldsById,contactCoordinates,contactRadii,fail);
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
    actions.push({method:prefix+"_replace", args:[cloneJSON(this._document)]});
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
    const result=cloneJSON(this._document);
    for(const field of result.fields) {
      field.changed=Object.prototype.hasOwnProperty.call(this._edits,field.id);
      if(field.changed)field.value=this._edits[field.id];
    }
    result.dirty=Object.keys(this._edits).length>0;result.document=cloneJSON(this._document);result.edits=this.edits();return result;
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
  envelopes(frames={},options={}) {
    frames=frames||{};
    const radius=this._finite(options.angular_radius===undefined?1:options.angular_radius),segments=options.angular_segments===undefined?24:options.angular_segments;
    const weight=this._finite(options.weight===undefined?0:options.weight),contactSegments=options.contact_segments===undefined?24:options.contact_segments;
    if(weight<0||weight>100)this._fail("physicsw.contactWeight");
    if(radius<=0||!Number.isInteger(segments)||segments<1||segments>256||!Number.isInteger(contactSegments)||contactSegments<3||contactSegments>256)this._fail("physicsw.geometry");
    const state=this._document||{fields:[],records:[],warnings:[]};
    const source=state.sourceMesh,mesh=options.meshSource;
    let meshBinding;
    if(mesh && state.kind==="fsmp" && source?.id===mesh.identity.id && source.name===mesh.identity.name &&
       state.sourceMeshSha256===mesh.sha256 && state.sourceName)meshBinding=mesh.bindings[state.sourceName.toLowerCase()];
    const contactWeight = Math.fround(weight), contactMix = Math.fround(contactWeight * Math.fround(0.01));
    const contactContexts=new Map();
    for(const row of state.records)if(row.type==="contact")contactContexts.set(row.node,row.contact_context);
    const result={mode:"configured_limits",weight,records:[],lines:[],warnings:cloneJSON(state.warnings)};
    const reference=state.kind==="fsmp"?options.reference:null;
    if(reference)result.fsmp_reference={...reference.info};
    const vector=(items,size)=>{
      if(!Array.isArray(items)||items.length!==size)return null;
      const out=[];
      for(const item of items) {
        const value=typeof item==="string"&&this._fields.has(item)?this._value(item):item;
        if(!Number.isFinite(value)||Math.abs(value)>PHYSICS_PROVIDER_FLOAT_MAX)return null;
        out.push(value);
      }
      return out;
    };
    const warning=(code,key,record,args={})=>result.warnings.push({code,message:this._message(key,args),record:record.id});
    const preview={frames,weight,contactWeight,contactMix,contactContexts,contactSegments,
      mesh,meshBinding,reference,radius,segments,vector,warning,result};
    for(const record of state.records) {
      const row=cloneJSON(record);result.records.push(row);
      if(record.type==="contact")projectContact(preview,record,row);
      else {
        row.linear=null;row.angular=null;
        if(record.type==="limits")projectLimits(preview,record,row);
      }
    }
    return result;
  }
}
