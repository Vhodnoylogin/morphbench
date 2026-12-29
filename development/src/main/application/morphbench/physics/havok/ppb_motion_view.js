"use strict";
// The main viewport shows local edits on the bind pose. This plot keeps
// measured bodies in game coordinates, without moving the reference mesh.
class PpbMotionView {
  constructor(samples,layers,svgNamespace) {
    this.svgNamespace=svgNamespace;
    this.frames=samples.frames;
    this.layers=layers;
    this.axes=el("select",{"aria-label":T.ppbProjection},["XZ","YZ","XY"].map(
      value=>el("option",{value,text:value})));
    this.plot=this.svg("svg",{viewBox:"0 0 300 174",class:"ppb-world-plot",role:"img",
      "aria-label":T.ppbWorldMotion});
    this.readout=el("output",{class:"ppb-frame-values"});
    this.coordinates=el("div",{class:"ppb-frame-values"});
    const details=el("details",null,[el("summary",{text:T.ppbCoordinates}),this.coordinates]);
    this.root=el("details",{class:"ppb-motion",open:true},[
      el("summary",{text:T.ppbWorldMotion}),this.axes,this.plot,this.readout,details
    ]);
    this.axes.addEventListener("change",()=>this.render(this.frame));
  }
  svg(tag,attrs) {
    const node=document.createElementNS(this.svgNamespace,tag);
    for(const [name,value] of Object.entries(attrs))node.setAttribute(name,String(value));
    return node;
  }
  scaleBar(scale) {
    // Reserve a strip below the data. One scale and fixed extents for every frame.
    const unit=10**Math.floor(Math.log10(70/scale));
    const step=[5,2,1].map(x=>x*unit).find(x=>x*scale<=70);
    if(!Number.isFinite(step)||step<=0)return;
    const end=10+step*scale;
    const bar=this.svg("polyline",{points:"10,159 10,164 "+end+",164 "+end+",159",
      fill:"none",stroke:"currentColor"});
    const label=this.svg("text",{x:end+6,y:166});
    label.textContent=Number(step.toPrecision(3))+" "+T.ppbUnits;
    const axes=this.svg("text",{x:288,y:166,"text-anchor":"end"});
    axes.textContent=this.axes.value[0]+" →   "+this.axes.value[1]+" ↑";
    this.plot.append(bar,label,axes);
  }
  render(frame) {
    if(!frame)return;
    this.frame=frame;
    const [i,j]=Array.from(this.axes.value,key=>"XYZ".indexOf(key));
    let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
    for(const f of this.frames)for(const side of f.sides) {
      for(const shape of [side.predictedWorld,side.measuredWorld])for(const p of [shape.p1,shape.p2]) {
        xmin=Math.min(xmin,p[i]-shape.radius);xmax=Math.max(xmax,p[i]+shape.radius);
        ymin=Math.min(ymin,p[j]-shape.radius);ymax=Math.max(ymax,p[j]+shape.radius);
      }
    }
    const scale=Math.min(278/(xmax-xmin),134/(ymax-ymin));
    const project=p=>[150+(p[i]-(xmin+xmax)/2)*scale,77-(p[j]-(ymin+ymax)/2)*scale];
    this.plot.replaceChildren();
    this.scaleBar(scale);
    // A dot is one observation. No line across missed samples or new UIDs.
    for(const [key,field] of [["plan","predictedWorld"],["game","measuredWorld"]]) {
      if(!this.layers[key].checked)continue;
      const points=[];
      for(const f of this.frames)for(const side of f.sides) {
        const shape=side[field],a=project(shape.p1),b=project(shape.p2);
        points.push("M",(a[0]+b[0])/2,(a[1]+b[1])/2,"h.1");
      }
      this.plot.appendChild(this.svg("path",{"data-ppb-layer":key,d:points.join(" "),class:"ppb-trace"}));
      for(const side of frame.sides) {
        const shape=side[field];
        const attrs=ppbOutline(project(shape.p1),project(shape.p2),shape.radius,{scale});
        if(attrs)this.plot.appendChild(this.svg("path",{"data-ppb-layer":key,...attrs}));
      }
    }
    this.readout.textContent=frame.sides.map(s=>s.bone+" · Δ "+s.errors.world.toFixed(6)+
      " · R "+s.measuredWorld.radius.toFixed(4)).join("\n");
    this.coordinates.replaceChildren();
    for(const side of frame.sides) {
      this.coordinates.appendChild(el("p",{text:side.bone+" · "+side.worldSource}));
      for(const [key,label,shape] of [["plan",T.ppbPredicted,side.predictedWorld],
                                     ["game",T.ppbGame,side.measuredWorld]]) {
        const xyz=v=>v.map(x=>x.toFixed(4)).join("  ");
        const text=[label+" · R "+shape.radius.toFixed(6),"A  "+xyz(shape.p1),"B  "+xyz(shape.p2)].join("\n");
        this.coordinates.appendChild(el("p",{"data-ppb-layer":key,text}));
      }
    }
  }
}
