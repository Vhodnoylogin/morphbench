"use strict";

// Most TRIP streams already have ascending indices. Keep the original arrays private.
function sparseField(field) {
  const indices=[],deltas=[];
  if(field){
    const {count,indices:ids,offsets:v}=field;
    let order;
    for(let i=1;i<count;i++){
      if(ids[i]<ids[i-1]){
        order=Array.from(ids.keys()).sort((a,b)=>ids[a]-ids[b]);
        break;
      }
    }
    for(let row=0;row<count;row++){
      const i=order?order[row]:row,j=3*i;
      if(v[j]===0&&v[j+1]===0&&v[j+2]===0)continue;
      indices.push(ids[i]);
      deltas.push(v[j],v[j+1],v[j+2]);
    }
  }
  return {indices,deltas};
}

// A preview owns its overlays. Source arrays are shared read-only, and never
// leave the host. Recipes contain the final replacement per field, not meshes.
class PreviewFields {
  constructor(manager,item) {
    this.manager=manager;
    this.host=manager.host;
    this.item=item;
    this.bench=item.surface.bench;
    this.base=this.bench.deltas;
    this.names=this.bench.morphList;
    this.source=this.bench._payload.fieldSource;
    this.edits=new Map();
  }
  fail(code="invalidParams") { throw this.host.failure(code,T.addonParams); }
  key(shape,morph) {
    if(typeof shape!=="string"||!Object.hasOwn(this.source.fields,shape))this.fail("unknownShape");
    if(typeof morph!=="string"||!morph||morph.trim()!==morph||/[\u0000-\u001f]/u.test(morph)||
       new TextEncoder().encode(morph).length>255||/[\ud800-\udfff]/u.test(morph))this.fail();
    return JSON.stringify([shape,morph]);
  }
  hasBase(shape,morph) {return this.source.fields[shape].includes(morph);}
  batch(rows,keys,visit) {
    if(!Array.isArray(rows)||!rows.length)this.fail();
    if(rows.length>ADDON_FIELD_LIMITS.maxFields)this.fail("limitExceeded");
    const seen=new Set();
    let remaining=ADDON_FIELD_LIMITS.maxVertices;
    for(const row of rows){
      if(keys)this.host.params(row,keys.allowed,keys.required);
      const key=this.key(row.shape,row.morph);
      if(seen.has(key))this.fail();
      seen.add(key);
      remaining-=visit(row,key,remaining);
    }
  }
  read(params,many) {
    const source=Object.hasOwn(params,"source")?params.source:"effective";
    if(!["effective","base"].includes(source))this.fail();
    const pair=["shape","morph"],fields=[];
    this.batch(many?params.fields:[params],many?{allowed:pair,required:pair}:null,({shape,morph},key,remaining)=>{
      const edit=source==="effective"&&this.edits.get(key);
      if(!edit&&!this.hasBase(shape,morph))this.fail("unknownField");
      const field=edit?edit.field:this.base[morph]?.[shape];
      const count=field?.count??0,meta=this.source.identity.shapes[shape];
      if(count>remaining)this.fail("limitExceeded");
      fields.push({shape,morph,source,vertexCount:meta.vertices,shapeBlock:meta.block,
        topology:meta.topology,...this.source.identity.sources,basis:"built",space:"shape",
        precision:"float32",...sparseField(field)});
      return count;
    });
    return many?{fields}:fields[0];
  }
  replacement(update,staged,key,remaining) {
    const {shape,morph,indices,deltas,create=false}=update;
    if(typeof create!=="boolean"||!Array.isArray(indices)||!Array.isArray(deltas)||
       deltas.length!==3*indices.length)this.fail();
    if(indices.length>remaining)this.fail("limitExceeded");
    const original=this.hasBase(shape,morph);
    const exists=original||staged.has(key);
    if(exists===create)this.fail(create?"fieldExists":"unknownField");
    if(create && [...this.source.fields[shape], ...Array.from(staged.values(),row=>row.shape===shape?row.morph:"")]
        .some(name=>name.toLowerCase()===morph.toLowerCase()))this.fail("fieldExists");
    const count=indices.length,vertices=this.bench.shape(shape).count;
    if(count>vertices)this.fail();
    const field=Object.create(Deltas.prototype);
    field.indices=new Uint32Array(count);
    field.offsets=new Float32Array(3*count);
    field.count=count;field.temporary=true;
    for(let i=0;i<count;i++){
      const index=indices[i];
      if(!Object.hasOwn(indices,i)||!Number.isSafeInteger(index)||index<0||index>=vertices||
         (i&&index<=indices[i-1]))this.fail();
      field.indices[i]=index;
      for(let j=i*3;j<i*3+3;j++){
        if(!Object.hasOwn(deltas,j)||!Number.isFinite(deltas[j])||!Number.isFinite(Math.fround(deltas[j])))this.fail();
        field.offsets[j]=deltas[j];
      }
    }
    return {shape,morph,create:!original,field};
  }
  commit(method,staged) {
    const {bench,item,manager}=this;
    const deltas=Object.assign(Object.create(null),this.base);
    const names=new Set(this.names),changed=new Set();
    let count=0;
    if(staged.size>ADDON_FIELD_LIMITS.maxFields)this.fail("limitExceeded");
    for(const {shape,morph,field} of staged.values()){
      count+=field.count;
      if(count>ADDON_FIELD_LIMITS.maxVertices)this.fail("limitExceeded");
      if(!changed.has(morph)){
        deltas[morph]=Object.assign(Object.create(null),deltas[morph]);
        changed.add(morph);names.add(morph);
      }
      deltas[morph][shape]=field;
    }
    const prev={deltas:bench.deltas,morphList:bench.morphList,_morphNames:bench._morphNames};
    const values=new Map([...bench._sliders].filter(([name])=>names.has(name)));
    try {
      Object.assign(bench,{deltas,morphList:Object.freeze([...names]),_morphNames:names});
      const next=bench._stageSliderEntries([],values);
      manager.commitMorphs([item],[next],true);
    } catch(error) {
      Object.assign(bench,prev);
      throw error;
    }
    this.edits=staged;
    // Keep morphRevision monotone. A previously committed pair is no longer valid.
    item.batch=null;
    manager.changed(item,method);
    return {preview:item.id,revision:manager.revision,fields:staged.size};
  }
  request(method,params) {
    const {preview,shape,morph}=params;
    const base=["preview","revision"],pair=["shape","morph"],single=[...base,...pair];
    const fieldKeys=[...pair,"indices","deltas"];
    const result={preview,revision:this.manager.revision};
    if(method==="previews.fields.get"||method==="previews.fields.getMany"){
      const many=method==="previews.fields.getMany",required=many?[...base,"fields"]:single;
      this.host.params(params,[...required,"source"],required);
      return {...result,...this.read(params,many)};
    }
    if(method==="previews.fields.recipe"){
      this.host.params(params,base,base);
      const operations=Array.from(this.edits.values(),({shape,morph,create,field})=>({
        op:"replace",shape,morph,create,indices:Array.from(field.indices),deltas:Array.from(field.offsets)
      }));
      return {...result,recipe:{...cloneJSON(this.source.identity),operations}};
    }
    const staged=new Map(this.edits);
    if(method==="previews.fields.reset"){
      this.host.params(params,single,base);
      if(!Object.hasOwn(params,"shape")&&!Object.hasOwn(params,"morph"))staged.clear();
      else if(!staged.delete(this.key(shape,morph)))this.fail("unknownField");
    }else{
      const batch=Object.hasOwn(params,"updates");
      const required=batch?[...base,"updates"]:[...base,...fieldKeys];
      this.host.params(params,batch?required:[...required,"create"],required);
      const keys=batch?{allowed:[...fieldKeys,"create"],required:fieldKeys}:null;
      this.batch(batch?params.updates:[params],keys,(update,key,remaining)=>{
        const edit=this.replacement(update,staged,key,remaining);
        staged.set(key,edit);
        return edit.field.count;
      });
    }
    return this.commit(method,staged);
  }
}
