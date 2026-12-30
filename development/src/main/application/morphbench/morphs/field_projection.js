"use strict";

// Orthographic projection in CSS pixels. Use the renderer's actual centre and scale.
// Barycentric picking maps a point on a deformed triangle back to the recipe basis.
class FieldProjection {
  constructor(view, centre, width, height, scale) {
    Object.assign(this, view.basis(), {centre, width, height, scale});
  }
  point(p, i=0) {
    const d = [p[i]-this.centre[0], p[i+1]-this.centre[1], p[i+2]-this.centre[2]];
    return [this.width/2 + dot(d,this.right)*this.scale,
            this.height/2 - dot(d,this.up)*this.scale, dot(d,this.forward)];
  }
  project(vertices) {
    const out = new Float32Array(vertices.length);
    for(let i=0; i<out.length; i+=3) out.set(this.point(vertices,i), i);
    return out;
  }
  hit(shapes, x, y, vertex=false) {
    let best = Infinity, result = null;
    for(const part of shapes) {
      const p = part.screen ??= this.project(part.pos);
      const t = part.tris, basis = part.base;
      for(let j=0; j<t.length; j+=3) {
        const a=t[j]*3, b=t[j+1]*3, c=t[j+2]*3;
        if(x < Math.min(p[a],p[b],p[c]) || x > Math.max(p[a],p[b],p[c]) ||
           y < Math.min(p[a+1],p[b+1],p[c+1]) || y > Math.max(p[a+1],p[b+1],p[c+1])) continue;
        const dx=x-p[a], dy=y-p[a+1], ux=p[b]-p[a], uy=p[b+1]-p[a+1], vx=p[c]-p[a], vy=p[c+1]-p[a+1];
        const det=ux*vy-uy*vx;
        if(Math.abs(det)<1e-9) continue;
        const u=(dx*vy-dy*vx)/det, v=(dy*ux-dx*uy)/det, w=1-u-v;
        if(Math.min(u,v,w)<-1e-6) continue;
        const z=p[a+2]*w+p[b+2]*u+p[c+2]*v;
        if(z >= best) continue;
        best=z;
        if(vertex) {
          const d=i=>(p[i]-x)**2+(p[i+1]-y)**2;
          result=[a,b,c].reduce((i,j)=>d(j)<d(i)?j:i)/3;
        } else result=[0,1,2].map(i=>basis[a+i]*w + basis[b+i]*u + basis[c+i]*v);
      }
    }
    return result;
  }
}
