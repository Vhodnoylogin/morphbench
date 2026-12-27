"use strict";
// FSMP source bindings, NIF and HKX frames, nominal linear and angular limits.
const FSMP_SPRING_VECTORS=["linear","angular"].flatMap((kind)=>["Stiffness","Damping","Equilibrium"].map(
  (parameter)=>[`${kind}_${parameter.toLowerCase()}`,kind+parameter]));

function validateLimits(record, fieldsById, fail) {
  if(typeof record.range_supported!=="boolean"||typeof record.frame_supported!=="boolean"||
    !record.frame||Array.isArray(record.frame)||typeof record.frame!=="object"||
    (record.frame.body!==undefined&&typeof record.frame.body!=="string")||
    ["body_a","body_b"].some((key)=>record[key]!==undefined&&typeof record[key]!=="string")||
    ["linear","angular"].some((key)=>!record[key]||Array.isArray(record[key])||typeof record[key]!=="object"))fail("physicsw.document");
  const requested=record.requested_linear_reference===undefined?(record.linear_reference===undefined?null:record.linear_reference):record.requested_linear_reference;
  if(requested!==null&&!["A","B"].includes(requested))fail("physicsw.document");
  for(const [name,tag] of FSMP_SPRING_VECTORS) {
    const binding=record[name+"_fields"];
    if(binding===undefined||binding===null)continue;
    if(!Array.isArray(binding)||binding.length!==3)fail("physicsw.document");
    for(const [index,id] of binding.entries()) {
      if(id===null)continue;
      const field=fieldsById.get(id);
      if(!field||field.label!==`${tag}.${"xyz"[index]}`||field.group!==record.group)fail("physicsw.document");
    }
  }
  Object.assign(record,{linear_reference:requested,requested_linear_reference:requested,
    effective_linear_reference:null,linear_reference_scope:"source_request_only"});
}

function fsmpRotation(quaternion) {
  const size=Math.sqrt(quaternion.reduce((total,value)=>total+value*value,0));
  if(!Number.isFinite(size)||size===0)return null;
  const [x,y,z,w]=quaternion.map((value)=>value/size);
  return [[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
    [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
    [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]];
}
function fsmpJointFrame(node,origin,rotation) {
  const axes=[0,1,2].map((row)=>[0,1,2].map((col)=>[0,1,2].reduce((sum,k)=>sum+node[row][k]*rotation[k][col],0)));
  return {axes,centre:physicsProjection(node)(origin)};
}
function fsmpLocalFrames(record,frames,{axes,centre}) {
  const localJoint=(frame)=>{
    const node=physicsNodeMatrix(frame);if(!node)return null;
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
function fsmpSetup(row,frames,reference,origin,rotation,out=row) {
  if(reference?.info.state!=="ready")return;
  const rest=out.rest_node_joint_frames,{a,b}=rest,source=row.frame.source,setup=reference.frames;
  if(a.body===b.body||!["frameInA","frameInB"].includes(source)||!a.matrix||!b.matrix||
     !Object.hasOwn(setup,a.body)||!Object.hasOwn(setup,b.body)||setup[a.body].root!==setup[b.body].root||
     !(setup[a.body].affected||setup[b.body].affected))return;
  const side=source==="frameInA"?"b":"a",anchor=side==="b"?a.body:b.body;
  const node=physicsNodeMatrix(setup[anchor]);
  if(!node||row.frame.body!==anchor)return;
  const joint=fsmpLocalFrames(row,setup,fsmpJointFrame(node,origin,rotation));
  const xyz=[0,1,2];
  const unit=(matrix)=>xyz.map((col)=>{
    const size=Math.hypot(...xyz.map((r)=>matrix[r][col]));
    return xyz.map((r)=>matrix[r][col]/size);
  });
  for(const item of Object.values(joint)) {
    if(!physicsNodeMatrix(item.matrix))return;
    const axes=unit(item.matrix);
    for(const col of xyz)for(const r of xyz)item.matrix[r][col]=axes[col][r];
    item.local_source=setup[item.body].local;
  }
  const before=rest[side].matrix,after=joint[side].matrix,L=unit(before);
  const d=L.map((axis)=>xyz.map((col)=>xyz.reduce((sum,k)=>sum+axis[k]*after[k][col],0)));
  const sine=Math.hypot(d[0][1]-d[1][0],d[0][2]-d[2][0],d[1][2]-d[2][1])/2;
  const turn_deg=Math.atan2(sine,(d[0][0]+d[1][1]+d[2][2]-1)/2)*180/Math.PI;
  const shift_gu=Math.hypot(...xyz.map((r)=>after[r][3]-before[r][3]));
  const display=physicsProjection(physicsNodeMatrix(frames[joint[side].body]))(xyz.map((r)=>after[r][3]));
  if(![turn_deg,shift_gu,...display].every(Number.isFinite))return;
  out.setup_node_joint_frames=joint;
  out.setup_on_nif={side,origin:display,shift_gu,turn_deg};
}
function fsmpAttachment(row,frames,reference,mesh,binding,origin,rotation) {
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
  const anchor=physicsNodeMatrix(rest[row.frame.body]);
  if(!anchor||!Object.keys(parents).length)return;
  const joint=fsmpJointFrame(anchor,origin,rotation);
  const trial={rest_node_joint_frames:fsmpLocalFrames(row,rest,joint)};
  fsmpSetup(row,rest,{info:reference.info,frames:setup},origin,rotation,trial);
  if(trial.setup_on_nif) {
    row.attachment_setup={...trial,parents,nif_origin:joint.centre,nifSha256:mesh.sha256,binding};
  }
}

function projectLimits({frames,mesh,meshBinding,reference,radius,segments,vector,warning,result},record,row) {
  for(const [name] of FSMP_SPRING_VECTORS) {
    const binding=name+"_fields";
    if(!Object.prototype.hasOwnProperty.call(row,binding))continue;
    row["declared_"+name]=vector(row[binding],3);
    delete row[binding];
  }
  if(!record.range_supported)return;
  for(const kind of ["linear","angular"]) {
    const bounds=record[kind]||{},lower=vector(bounds.lower,3)?.map(Math.fround),upper=vector(bounds.upper,3)?.map(Math.fround);
    if(!lower||!upper){warning("missing_limits","physicsw.missingLimits",record,{kind});continue;}
    row[kind]=["x","y","z"].map((axis,index)=>({axis,lower:lower[index],upper:upper[index],status:lower[index]>upper[index]?"unconstrained":lower[index]===upper[index]?"locked":"limited"}));
  }
  if(Object.hasOwn(record,"anchor_com")) {
    const com=vector(record.anchor_com,7);
    if(!com||com.slice(0,6).some(value=>value!==0)||!com[6]){warning("body_offset","physicsw.bodyOffset",record);return;}
  }
  const frame=record.frame||{};
  const driver=typeof meshBinding==="string" && !Object.hasOwn(frames,frame.body) && Object.hasOwn(mesh.frames,frame.body)
    ? mesh.frames[frame.body] : null;
  const node=physicsNodeMatrix(driver||frames[frame.body]),origin=vector(frame.origin,3)?.map(Math.fround),basis=vector(frame.basis,4)?.map(Math.fround),rotation=basis?fsmpRotation(basis):null;
  if(!record.frame_supported||!node||!origin||!rotation){warning("missing_frame","physicsw.missingFrame",record,{name:frame.body||""});return;}
  const {axes,centre}=fsmpJointFrame(node,origin,rotation);
  if(axes.flat().concat(centre).some((value)=>!Number.isFinite(value))){warning("missing_frame","physicsw.missingFrame",record,{name:frame.body||""});return;}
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
    row.rest_node_joint_frames=fsmpLocalFrames(record,frames,{axes,centre});
    fsmpSetup(row,frames,reference,origin,rotation);
  }
  fsmpAttachment(row,frames,reference,mesh,meshBinding,origin,rotation);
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
