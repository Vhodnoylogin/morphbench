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
  hit(shapes, x, y) {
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
        result=[0,1,2].map(i=>basis[a+i]*w + basis[b+i]*u + basis[c+i]*v);
      }
    }
    return result;
  }
}

// Neutral grey, teal, yellow, coral. Both views always use the same full-scale value.
function fieldColours(shape, display, peak) {
  const colours = new Float32Array(shape.pos.length);
  const muted = [.41,.52,.62], normal = [.78,.84,.88], ramp = [normal,[.12,.78,.78],[1,.81,.32],[1,.33,.22]];
  for(let i=0; i<shape.count; i++) {
    const k=i*3;
    if(!shape.field) { colours.set(muted,k); continue; }
    const v=shape.field;
    let t=0;
    if(display === "length") t=Math.hypot(v[k],v[k+1],v[k+2])/peak;
    if(display === "mask") t=shape.mask[i];
    if(display === "change") t=shape.change[i]/peak;
    const p=clamp(t,0,1)*3, lo=Math.min(2,Math.floor(p)), f=p-lo;
    for(let axis=0;axis<3;axis++) colours[k+axis]=ramp[lo][axis]*(1-f)+ramp[lo+1][axis]*f;
  }
  return colours;
}

class FieldPane {
  constructor(pair, side, label) {
    this.pair=pair;
    this.side=side;
    this.canvas=el("canvas",{"aria-label":label});
    this.overlay=el("canvas",{"aria-hidden":"true"});
    this.title=el("strong",{text:label});
    this.box=el("div",{class:"fs-pane","data-side":side},[this.canvas,this.overlay,this.title]);
    this.renderer=new Renderer(this.canvas,pair.settings);
    this.renderer.bg=[.074,.103,.125];
    this.parts=new Map();
    this.placements={mode:"fields"};
    this.view=pair.view;
    this.bind();
  }
  visible_shapes() { return Array.from(this.parts.keys()); }
  shape(key) { return this.parts.get(key); }
  light_vector() { return this.view.light_vector(); }
  framing() { return this.view.framing(this.pair.centre,this.pair.half); }
  has_skeleton() { return false; }
  clear() {
    for(const key of this.parts.keys()) this.renderer.removeMesh(key);
    this.parts.clear();
    this.selected=null;
  }
  load(rows, weightIndex) {
    const right=this.side==="after";
    for(const raw of rows) {
      const key=raw.name, item=this.pair.data.get(key), {tris,drawn}=item.faces[weightIndex];
      if(!tris.length) {
        this.renderer.removeMesh(key);
        this.parts.delete(key);
        continue;
      }
      const pos=Codec.f32(raw[this.side]), count=pos.length/3;
      const part={name:key, base:item.base, count, tris, drawn, triCount:tris.length/3, pos,
                  nrm:vertexNormals(pos,tris,new Float32Array(pos.length))};
      if(raw.metrics) {
        this.selected=part;
        part.field=Codec.f32(right?raw.vectors:raw.original);
        part.change=Codec.f32(raw.difference);
        part.mask=Codec.f32(raw.mask);
        part.joins=Codec.f32(raw.joins);
        part.metrics=raw.metrics;
        if(raw.contours.length) part.cut=Codec.f32(raw.contours[right?1:0]);
      }
      if(this.parts.get(key)?.tris !== tris) this.renderer.upload(part);
      else { this.renderer.setPositions(part); this.renderer.setNormals(part); }
      this.parts.set(key,part);
    }
  }
  draw() {
    if(!this.parts.size || !this.canvas.clientWidth) return;
    const result=this.renderer.draw(this);
    if(!result) return;
    const w=this.canvas.clientWidth, h=this.canvas.clientHeight, dpr=this.canvas.width/w;
    this.proj=new FieldProjection(this.view,this.framing()[0],w,h,result.scale/dpr);
    for(const part of this.parts.values()) part.screen=null;
    this.overlay.width=this.canvas.width;
    this.overlay.height=this.canvas.height;
    this.overlay.getContext("2d").setTransform(dpr,0,0,dpr,0,0);
    this.annotate();
  }
  annotate() {
    if(!this.proj) return;
    const ctx=this.overlay.getContext("2d"), p=this.proj, opts=this.pair.opts, shape=this.selected;
    ctx.clearRect(0,0,p.width,p.height);
    if(!shape) return;
    if(shape.cut) {
      ctx.strokeStyle="#fff28e"; ctx.lineWidth=2; ctx.beginPath();
      for(let i=0;i<shape.cut.length;i+=6) {
        const a=p.point(shape.cut,i),b=p.point(shape.cut,i+3);
        ctx.moveTo(a[0],a[1]);ctx.lineTo(b[0],b[1]);
      }
      ctx.stroke();
    }
    if(opts.vectors) {
      const cells=new Map(), v=shape.field;
      // Thin by screen cell, keeping the nearest endpoint of coincident front/back samples.
      for(let i=0;i<v.length;i+=3) {
        if(!shape.drawn[i/3] || Math.hypot(v[i],v[i+1],v[i+2])<1e-8) continue;
        const a=p.point(shape.pos,i);
        if(a[0]<0 || a[1]<0 || a[0]>p.width || a[1]>p.height) continue;
        const cell=(Math.floor(a[1]/15)<<16)+Math.floor(a[0]/15);
        if(!cells.has(cell) || cells.get(cell).a[2]>a[2]) cells.set(cell,{a,i});
      }
      ctx.strokeStyle="#fff4aa";ctx.lineWidth=1.25;ctx.beginPath();
      for(const {a,i} of cells.values()) {
        const d=v.subarray(i,i+3), x=dot(d,p.right)*p.scale*opts.vectorScale, y=-dot(d,p.up)*p.scale*opts.vectorScale;
        const n=Math.hypot(x,y);
        if(n<.8) continue;
        const ex=a[0]+x,ey=a[1]+y,k=Math.min(.4,4/n);
        ctx.moveTo(a[0],a[1]);ctx.lineTo(ex,ey);
        ctx.lineTo(ex-k*(x-y*.6),ey-k*(y+x*.6));
        ctx.moveTo(ex,ey);ctx.lineTo(ex-k*(x+y*.6),ey-k*(y-x*.6));
      }
      ctx.stroke();
    }
    if(opts.alerts) {
      const {inverted,collapsed}=shape.metrics;
      ctx.fillStyle="#ff406c";ctx.strokeStyle="#ff406c"; ctx.lineWidth=1.5;
      for(const tri of inverted.concat(collapsed)) {
        ctx.beginPath();
        for(let k=0;k<3;k++) {
          const a=p.point(shape.pos,shape.tris[tri*3+k]*3);
          if(!k)ctx.moveTo(a[0],a[1]);else ctx.lineTo(a[0],a[1]);
        }
        ctx.closePath();ctx.fill();ctx.stroke();
      }
      for(let i=0;i<shape.count;i++) if(shape.drawn[i] && shape.joins[i] && shape.change[i]>1e-6) {
        const a=p.point(shape.pos,i);ctx.fillRect(a[0]-2,a[1]-2,4,4);
      }
    }
    if(opts.axis) {
      const a=p.point(opts.axis.start),b=p.point(opts.axis.end);
      ctx.strokeStyle=ctx.fillStyle="#8ff9df";ctx.lineWidth=2;
      ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.lineTo(b[0],b[1]);ctx.stroke();
      for(const c of [a,b]) {ctx.beginPath();ctx.arc(c[0],c[1],4,0,Math.PI*2);ctx.fill();}
    }
    if(this.hover && ["paint","erase"].includes(opts.tool)) {
      ctx.strokeStyle=opts.tool==="paint"?"#72f6da":"#ff8994";
      ctx.lineWidth=1.5;ctx.beginPath();ctx.arc(...this.hover,p.scale*opts.radius,0,2*Math.PI);ctx.stroke();
      for(const pt of this.drag?.points||[]) {
        const a=p.point(pt);ctx.fillStyle=ctx.strokeStyle;ctx.fillRect(a[0]-1,a[1]-1,3,3);
      }
    }
  }
  bind() {
    const overlay=this.overlay, pair=this.pair;
    const coords=e=>{const r=overlay.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top];};
    const dab=(x,y)=>{
      const q=this.proj.hit(this.parts.values(),x,y), tail=this.drag.points.at(-1);
      if(q && (!tail||norm(q.map((v,i)=>v-tail[i]))>Math.max(.05,pair.opts.radius*.12))) this.drag.points.push(q);
    };
    overlay.addEventListener("contextmenu",e=>e.preventDefault());
    overlay.addEventListener("wheel",e=>{
      e.preventDefault();
      if(!this.proj) return;
      const [x,y]=coords(e), w=this.proj.width, h=this.proj.height, unit=Math.min(w,h)/2;
      this.view.zoom_at(clamp(this.view.zoom*Math.exp(-e.deltaY*.0015),.25,100),(x-w/2)/unit,(h/2-y)/unit);
      pair.draw();
    },{passive:false});
    overlay.addEventListener("pointerdown",e=>{
      if(!this.proj || this.drag) return;
      e.preventDefault();
      const [x,y]=coords(e), tool=e.button!==0||e.shiftKey?"pan":e.altKey?"orbit":pair.opts.tool;
      this.drag={id:e.pointerId,tool,x,y,points:[]};
      overlay.setPointerCapture(e.pointerId);
      if(!["pan","orbit"].includes(tool)) dab(x,y);
      this.annotate();
    });
    overlay.addEventListener("pointermove",e=>{
      const [x,y]=coords(e), d=this.drag;
      this.hover=[x,y];
      if(!d) {if(["paint","erase"].includes(pair.opts.tool)) this.annotate();return;}
      if(d.id!==e.pointerId) return;
      if(d.tool==="pan") this.view.pan_by((x-d.x)/this.proj.scale,(d.y-y)/this.proj.scale);
      else if(d.tool==="orbit") this.view.orbit((x-d.x)*.5,(y-d.y)*.5);
      else {dab(x,y);this.annotate();return;}
      d.x=x;d.y=y;pair.draw();
    });
    overlay.addEventListener("pointerleave",()=>{this.hover=null;this.annotate();});
    overlay.addEventListener("lostpointercapture",()=>{this.drag=null;this.annotate();});
    overlay.addEventListener("pointerup",e=>{
      if(this.drag?.id!==e.pointerId)return;
      const {tool,points}=this.drag;
      this.drag=null;
      if(points.length) pair.onStroke(tool,points);
    });
  }
}

class FieldViews {
  constructor(parent, data, listener) {
    this.onStroke=listener;
    this.settings=data.settings;
    this.view=new ViewMirror(data.settings,data.presets,data.view);
    this.view.colliders=false;
    this.view.focus=null;
    this.view.light_reset();
    this.opts={};
    this.panes=[];
    try {
      this.panes.push(new FieldPane(this,"before",T.fsBefore));
      this.panes.push(new FieldPane(this,"after",T.fsAfter));
    } catch(e) {this.dispose();throw e;}
    parent.replaceChildren(...this.panes.map(p=>p.box));
    this.observer=new ResizeObserver(()=>this.draw());
    this.observer.observe(parent);
  }
  dispose() {
    this.observer?.disconnect();
    this.panes.forEach(p=>p.renderer.dispose());
  }
  setSource(initial) {
    this.panes.forEach(p=>p.clear());
    this.data=new Map(initial.shapes.map(s=>{
      const base=Codec.f32(s.vertices);
      // Retain source indexing in both views, including vertices removed by
      // Zap. Only referenced vertices can set the colour range or draw arrows.
      const faces=s.faces.map(f=>{
        const tris=Codec.index(f.triangles,f.indexType),drawn=new Uint8Array(base.length/3);
        for(const id of tris)drawn[id]=1;
        return {tris,drawn};
      });
      return [s.name,{base,faces}];
    }));
    this.weightIndex=initial.weights.indexOf(initial.weight);
    this.reset();
  }
  reset() {
    this.view.look(...(this.view.presets.front||[0,0])).set_pan(0,0);
    this.fit(false);
  }
  fit(active) {
    let lo=[Infinity,Infinity,Infinity],hi=lo.map(v=>-v);
    const part=this.panes[1].selected, b=this.view.basis();
    const clouds=active&&part?[part]:Array.from(this.data.values(),
      r=>({pos:r.base,drawn:r.faces[this.weightIndex].drawn}));
    for(const {pos:points,drawn} of clouds) for(let k=0;k<points.length;k+=3) {
      if(!drawn[k/3]) continue;
      if(active && part && Math.hypot(...part.field.subarray(k,k+3))<1e-6) continue;
      for(let c=0;c<3;c++) {lo[c]=Math.min(lo[c],points[k+c]);hi[c]=Math.max(hi[c],points[k+c]);}
    }
    if(!Number.isFinite(lo[0]))return;
    this.centre=lo.map((x,i)=>(x+hi[i])/2);
    this.view.set_pan(0,0);
    const box=this.panes[0].box, w=Math.max(1,box.clientWidth), h=Math.max(1,box.clientHeight);
    const radius=axis=>axis.reduce((s,v,i)=>s+Math.abs(v)*(hi[i]-lo[i])*.5,0);
    this.half=Math.max(radius(b.right)/w,radius(b.up)/h,.01/Math.min(w,h))*Math.min(w,h);
    this.view.set_zoom(1);
    this.draw();
  }
  load(response,index) {
    const active=response.shapes.find(s=>s.metrics);
    if(!active||!this.data.get(active.name)?.faces[index]?.tris.length)throw Error(T.fsNoFaces);
    this.weightIndex=index;
    for(const pane of this.panes){pane.selected=null;pane.load(response.shapes,index);}
    const [l,r]=this.panes.map(p=>p.selected);
    this.peak=0;
    for(let i=0;i<l.pos.length;i+=3) {
      if(!l.drawn[i/3]) continue;
      this.peak=Math.max(this.peak,Math.hypot(l.field[i],l.field[i+1],l.field[i+2]),
                                  Math.hypot(r.field[i],r.field[i+1],r.field[i+2]));
    }
  }
  update(opts) {
    this.opts=opts;
    const selected=this.panes[1].selected;
    if(!selected) return;
    // Do not stretch sub-micro-unit rounding noise to a full-intensity red patch.
    const peak=opts.display==="mask"?1:opts.display==="change"?Math.max(1e-6,selected.metrics.maxShift):this.peak;
    for(const p of this.panes) {
      p.overlay.style.cursor=opts.tool==="orbit"?"grab":"crosshair";
      for(const part of p.parts.values()) p.renderer.setColours(part,fieldColours(part,opts.display,peak||1));
    }
    this.draw();
    return peak;
  }
  draw() { if(this.centre) for(const pane of this.panes) pane.draw(); }
}
