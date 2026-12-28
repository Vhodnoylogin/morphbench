"use strict";
// CBPC weight interpolation, contact bindings and configured wire surfaces.
const CONTACT_CONTEXT_HOLDS=["actor_specific_config","nondefault_scale_weight","ambiguous_role","undeclared_node","late_role_declaration","ground_reference"];

function cbpcContactComponent(low, high, weight, mix, radius) {
  const lo = Math.fround(low), hi = Math.fround(high);
  if (radius && (weight === 0 || weight === 100)) return weight === 0 ? lo : hi;
  return Math.fround(lo + Math.fround(Math.fround(hi - lo) * mix));
}

function validateContact(record, ids, contactCoordinates, contactRadii, fail) {
  if(record.contact_context!==undefined&&![null,"source_snippet","declared",...CONTACT_CONTEXT_HOLDS].includes(record.contact_context))fail("physicsw.document");
  const count=record.shape==="sphere"?1:record.shape==="capsule"?2:null,geometry=record.geometry;
  if(!count||typeof record.node!=="string"||!record.node||!geometry||typeof geometry!=="object"||Array.isArray(geometry)||typeof record.weighted!=="boolean")fail("physicsw.document");
  for(const side of ["low","high"]) {
    if(!Array.isArray(geometry[side])||geometry[side].length!==count||geometry[side].some((end)=>!Array.isArray(end)||end.length!==4||end.some((value)=>value!==null&&(typeof value!=="string"||!ids.has(value)))))fail("physicsw.document");
    const bound=geometry[side].flat().filter((id)=>id!==null);
    if(new Set(bound).size!==bound.length)fail("physicsw.document");
    for(const end of geometry[side]){end.slice(0,3).filter((id)=>id!==null).forEach((id)=>contactCoordinates.add(id));if(end[3]!==null)contactRadii.add(end[3]);}
  }
  if(!record.weighted&&JSON.stringify(geometry.low)!==JSON.stringify(geometry.high))fail("physicsw.document");
}

function cbpcWire(endpoints,segments,world,record) {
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
  let v=cross(u,reference);const vlength=norm(v);v=v.map((value)=>value/vlength);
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

function projectContact({frames,weight,contactWeight,contactMix,contactContexts,contactSegments,vector,warning,result},record,row) {
  Object.assign(row,{weight,status:"invalid_geometry",local_endpoints:null,world_endpoints:null});
  const geometry=record.geometry,low=geometry.low.map((end)=>vector(end,4)),high=geometry.high.map((end)=>vector(end,4));
  if(low.concat(high).some((end)=>!end||end[3]<0)){warning("invalid_contact","physicsw.invalidContact",record);return;}
  const ends = low.map((end, index) => end.map((lo, axis) =>
    cbpcContactComponent(lo, high[index][axis], contactWeight, contactMix, axis === 3)));
  if(ends.flat().some((value)=>!Number.isFinite(value))){warning("invalid_contact","physicsw.invalidContact",record);return;}
  row.local_endpoints=ends;
  const name=record.node;
  let context=record.contact_context;
  if(!CONTACT_CONTEXT_HOLDS.includes(context)&&contactContexts.get(name)==="nondefault_scale_weight")context="nondefault_scale_weight";
  if(CONTACT_CONTEXT_HOLDS.includes(context)){
    Object.assign(row,{status:"withheld_configured_context",contact_context:context});
    if(context==="ground_reference")warning(context,"physicsw.groundReference",record);
    else warning("contact_context_withheld","physicsw.contactContextWithheld",record);
    return;
  }
  const node=physicsNodeMatrix(frames&&frames[name]);
  if(!node){row.status=frames&&Object.prototype.hasOwnProperty.call(frames,name)?"unsupported_frame":"unresolved_node";warning("missing_frame","physicsw.unresolvedContact",record,{name});return;}
  const scale=Math.sqrt([0,1,2].reduce((total,index)=>total+node[index][0]*node[index][0],0));
  const world=physicsProjection(node);
  const worldEnds=ends.map((end)=>world(end).concat(end[3]*scale));
  const worldLines=cbpcWire(ends,contactSegments,world,record);
  if(!worldLines||!worldEnds.every((end)=>end.every(Number.isFinite))||
     worldLines.some(({a,b})=>!a.every(Number.isFinite)||!b.every(Number.isFinite))) {
    warning("invalid_contact","physicsw.invalidContact",record);return;
  }
  Object.assign(row,{status:"resolved",world_endpoints:worldEnds});result.lines.push(...worldLines);
}
