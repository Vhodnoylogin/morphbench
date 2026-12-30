"use strict";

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
