"use strict";
const PHYSICS_PROVIDER_FLOAT_MAX=3.4028234663852886e38;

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

function physicsNodeMatrix(frame) {
  if(frame&&!Array.isArray(frame)){if(["ragdoll","havok","body"].includes(frame.source))return null;frame=frame.matrix;}
  if(!Array.isArray(frame)||frame.length!==4||frame.some((row)=>!Array.isArray(row)||row.length!==4||row.some((value)=>typeof value!=="number"||!Number.isFinite(value))))return null;
  if(frame[3].some((value,index)=>value!==[0,0,0,1][index]))return null;
  const columns=[0,1,2].map((col)=>[0,1,2].map((row)=>frame[row][col]));
  const lengths=columns.map(norm),epsilon=1e-6;
  if(lengths.some((size)=>!Number.isFinite(size)||size<=0)||Math.max(...lengths)-Math.min(...lengths)>epsilon*Math.max(...lengths))return null;
  for(let a=0;a<3;a++)for(let b=a+1;b<3;b++)if(Math.abs(dot(columns[a],columns[b]))>epsilon*lengths[a]*lengths[b])return null;
  const m=frame,det=m[0][0]*(m[1][1]*m[2][2]-m[1][2]*m[2][1])-m[0][1]*(m[1][0]*m[2][2]-m[1][2]*m[2][0])+m[0][2]*(m[1][0]*m[2][1]-m[1][1]*m[2][0]);
  return det>0?frame:null;
}
