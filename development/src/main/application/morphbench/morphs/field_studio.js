"use strict";

// A preview is a pure request over a pinned source. Only an acknowledged edit
// enters local history. A late HTTP response cannot replace a newer comparison.
class FieldStudio {
  constructor(app) {
    this.app=app;
    this.panel=new FieldControls(this);
    this.u=this.panel.ui;
    this.history=[];this.cursor=0;
    this.files=new FieldProject(this);
    this.pending=false;this.busy=false;this.seq=0;
    this.bind();
    this.resetOperation();
    this.ready();
  }
  async show() {
    const p=this.panel;
    p.dialog.showModal();
    try {
      this.views??=new FieldViews(p.pair,this.app.data,(tool,point)=>this.pick(tool,point));
      if(this.ws) this.views.draw();
      else if(this.app.bench._payload.morphSource) await this.openBuilt();
      else p.sources.showModal();
    } catch(e) {this.status(e.message,true);}
  }
  status(text,problem=false) {
    this.panel.dialog.setAttribute("aria-busy",String(text===T.fsWorking));
    this.u.status.textContent=text;
    this.u.status.classList.toggle("fs-error",problem);
  }
  ready() {
    const u=this.u, available=!!this.ws;
    this.panel.work.inert=this.busy||!available;
    u.source.disabled=u.scan.disabled=u.build.disabled=u.check.disabled=u.download.disabled=this.busy;
    u.undo.disabled=this.busy||(!this.cursor&&!this.pending);
    u.redo.disabled=this.busy||this.pending||this.cursor===this.history.length;
    u.load.disabled=!available||this.busy;
    u.save.disabled=this.busy||this.pending||!this.cursor;
    u.verify.hidden=u.package.hidden=!this.project;
    u.verify.disabled=this.busy||this.pending;
    u.tri.hidden=!available||this.project;
    u.tri.disabled=u.package.disabled=u.save.disabled;
    u.vertex.disabled=u.pickVertex.disabled=this.pending||this.loadingPoint;
    u.discard.disabled=!this.pending;
    const patch=u.kind.value==="patch";
    u.apply.disabled=!available||!u.morph.value||(patch&&u.offset.disabled);
    for(const key of ["kind","morph","search","shape"])
      u[key].disabled=patch&&this.pending;
    u.combine.disabled=this.pending;
    u.changed.textContent=String(this.fieldCount||0);
  }
  request(body) {
    return postDocument("/api/fields",body,{limit:this.app.bench.settings.workspaceRequestLimit});
  }
  async exclusive(fn,msg) {
    if(this.busy)return;
    this.busy=true;
    this.seq++;
    clearTimeout(this.timer);
    this.ready();
    if(msg)msg.textContent=T.fsWorking;
    else this.status(T.fsWorking);
    try {await fn();}
    catch(e) {
      this.status(e.message,true);
      if(msg)msg.textContent=e.message;
    } finally {this.busy=false;this.ready();}
  }
  openBuilt() {return this.open({op:"built",source:this.app.bench._payload.morphSource});}
  open(body) {
    if((this.pending||this.unsaved())&&!window.confirm(T.fsDiscardAll))return;
    const p=this.panel,u=this.u;
    return this.exclusive(async()=>{
      const ws=await this.request(body);
      const order=ws.shapes.filter(s=>s.fields.length&&s.faces.some(f=>f.triangles))
        .sort((a,b)=>b.vertices.length-a.vertices.length);
      if(!order.length)throw Error(T.fsNoFaces);
      if(!order[0].faces[ws.weights.indexOf(ws.weight)].triangles)
        ws.weight=ws.weights[order[0].faces.findIndex(f=>f.triangles)];
      const shape=order[0].name, morph=order[0].fields[0];
      const start={shape,morph};
      const result=await this.request({op:"preview",id:ws.id,recipe:ws.recipe,...start,amount:1,
        weight:ws.weight,mask:{protect:"joins"}});
      if(this.ws)this.request({op:"close",id:this.ws.id}).catch(()=>{});
      this.ws=ws;
      this.project=ws.recipe.basis==="bodySlideSource";
      this.history=[];this.cursor=0;this.saved="[]";this.initial=start;
      this.pending=false;
      this.resetOperation();
      p.sources.close();
      u.sourceMsg.textContent="";
      u.exportMsg.textContent="";
      u.nif.value="";
      p.rail.scrollTop=0;
      u.name.textContent=ws.label;
      u.name.title=ws.label;
      u.projectName.value=ws.label+" · MorphBench";
      u.basis.textContent=this.project?T.fsSourceBasis+" · "+(ws.preset?.name||T.fsDefaults):T.fsBuiltBasis;
      p.labels.precision.hidden=!this.project;
      u.precision.value="source";
      u.pin.textContent=ws.recipe.sources.nifSha256;
      this.options(u.shape,order.map(s=>s.name),shape);
      u.weight.replaceChildren(...ws.weights.map((v,i)=>el("option",{value:i,text:v==null?"NIF":String(v)})));
      u.weight.value=String(ws.weights.indexOf(ws.weight));
      u.weight.disabled=ws.weights.length===1;
      u.weight.title=ws.warning||(!this.project&&u.weight.disabled?T.fsOneWeight:T.fsWeightHint);
      u.value.value=u.coeff.value="1";
      u.section.checked=false;
      u.measureGroup.open=false;
      this.views.setSource(ws);
      this.accept(result,start,true);
      this.status(this.project?T.fsSourceHint:T.fsTrial);
    },p.sources.open?u.sourceMsg:null);
  }
  options(node,names,wanted) {
    node.replaceChildren(...names.map(n=>el("option",{value:n,text:n})));
    if(names.includes(wanted))node.value=wanted;
  }
  fields() {return this.list.find(s=>s.name===this.u.shape.value).fields;}
  populate(key) {
    const u=this.u, filter=u.search.value.toLowerCase().trim();
    this.options(u.morph,this.fields().filter(n=>n.toLowerCase().includes(filter)),key);
    this.selectMorph();
  }
  selectMorph() {
    const u=this.u, value=u.morph.value;
    const source=this.ws.shapes.find(s=>s.name===u.shape.value);
    for(const option of u.weight.options)option.disabled=!source.faces[+option.value].triangles;
    if(u.weight.selectedOptions[0]?.disabled)u.weight.value=String(source.faces.findIndex(f=>f.triangles));
    u.weight.disabled=source.faces.filter(f=>f.triangles).length<2;
    u.target.value=value+"_Taper";
    u.inside.value=value+"_In";u.outside.value=value+"_Out";
    const peers=this.list.filter(x=>x.fields.includes(value));
    u.links.textContent=peers.map(x=>x.name).join(" · ");
    u.linked.disabled=peers.length<2;
    u.vertex.max=this.ws.recipe.shapes[source.name].vertices-1;
    if(!u.vertex.validity.valid || !u.vertex.value)u.vertex.value=0;
    const split=this.splitFor(u.shape.value,value);
    this.panel.labels.combine.hidden=!split;
    u.combine.checked=false;
  }
  splitFor(shape,field) {
    return this.edits().find(e=>e.shape===shape&&e.op==="split"&&(field===e.inside||field===e.outside));
  }
  configure() {
    const u=this.u, labels=this.panel.labels, kind=u.kind.value;
    const split=kind==="split", radial=kind==="radial", patch=kind==="patch";
    labels.inside.hidden=labels.outside.hidden=!split;
    labels.amount.hidden=split||patch;
    labels.target.hidden=!radial||!this.project;
    labels.vertex.hidden=u.offset.hidden=u.pickVertex.hidden=!patch;
    labels.linked.hidden=u.links.hidden=u.region.hidden=u.axisGroup.hidden=patch;
    if(patch)u.combine.checked=false;
    u.amount.value=radial?-.035:-.25;
    u.amount.step=radial?".005":".01";
    if(radial)u.axis.checked=u.axisGroup.open=true;
    u.hint.textContent=({gain:T.fsGainHint,patch:T.fsPatchHint,radial:T.fsRadialHint,split:T.fsSplitHint})[kind];
  }
  tool(key) {
    this.mode=key;
    for(const id of ["orbit","pickVertex","pickA","pickB"])this.u[id].setAttribute("aria-pressed",String(id===key));
    if(this.views)this.style();
  }
  read(id) {
    const node=this.u[id];
    if(!node.value.trim()||!Number.isFinite(node.valueAsNumber)||node.validity.rangeUnderflow||node.validity.rangeOverflow)
      throw Error(T.fsNumber);
    return node.valueAsNumber;
  }
  xyz(id) {
    const v=this.u[id].value.trim().split(/[,\s]+/);
    if(v.length!==3||v.some(x=>x===""||!Number.isFinite(+x)))throw Error(T.fsXYZ);
    return v.map(Number);
  }
  drawOptions() {
    const u=this.u;
    return {tool:this.mode,display:u.display.value,alerts:u.alerts.checked,
            point:u.kind.value==="patch"&&!u.offset.disabled?u.vertex.valueAsNumber:null,
            vectors:u.vectors.checked,vectorScale:this.read("vectorScale"),
            axis:u.axis.checked?{start:this.xyz("start"),end:this.xyz("end")}:null};
  }
  style() {
    try {
      const peak=this.views.update(this.drawOptions());
      this.u.legend.hidden=this.u.display.value==="plain";
      this.u.legend.textContent="0   —   "+Number(peak||0).toPrecision(3);
    } catch(e) {this.status(e.message,true);}
  }
  mask() {
    const u=this.u;
    const m={protect:u.protect.value,fade:this.read("fade"),mirror:u.mirror.checked,invert:u.invert.checked};
    if(u.axis.checked)m.axis={start:this.xyz("start"),end:this.xyz("end"),radius:this.read("width"),
                             feather:this.read("falloff"),ramp:this.read("ramp")};
    return m;
  }
  pick(tool,point) {
    if(this.busy)return;
    const u=this.u;
    this.tool("orbit");
    if(tool==="pickVertex") {
      if(!u.pickVertex.disabled) {
        u.vertex.value=point;
        this.readPoint();
      }
    } else {
      u[tool==="pickA"?"start":"end"].value=point.map(v=>rnd(v,4)).join(", ");
      u.axis.checked=true;
      this.schedule(true);
    }
  }
  readPoint() {
    const u=this.u, data=this.views.panes[1].selected.field;
    const i=u.vertex.valueAsNumber;
    const ok=Number.isInteger(i)&&i>=0&&3*i<data.length;
    this.loadingPoint=false;
    [u.dX,u.dY,u.dZ].forEach((input,k)=>input.value=ok?Number(data[3*i+k].toPrecision(9)):"");
    u.offset.disabled=!ok;
    this.ready();
    this.style();
  }
  resetMask() {
    const u=this.u;
    u.invert.checked=u.axis.checked=false;
    u.fade.value="0";u.protect.value="joins";u.mirror.checked=true;
    this.tool("orbit");
  }
  resetOperation() {
    // Assigning select.value fires no change event. Reset the visible controls
    // and constraints together, even if the old tool had no amount input.
    const u=this.u;
    const modes=this.project?{split:T.fsSplit}:{patch:T.fsPatch};
    u.kind.replaceChildren(...Object.entries({gain:T.fsGain,radial:T.fsRadial,...modes})
      .map(([value,text])=>el("option",{text,value})));
    u.vertex.value=0;
    this.loadingPoint=false;
    u.linked.checked=false;
    u.axisGroup.open=false;
    u.display.value="length";
    this.resetMask();
    this.configure();
  }
  clearMask() {this.resetMask();this.schedule(false);}
  crossSection() {
    try {
      const a=this.xyz("start"),b=this.xyz("end");
      this.u.origin.value=a.map((x,i)=>rnd((x+b[i])*.5,6)).join(", ");
      this.u.normal.value=b.map((x,i)=>rnd(x-a[i],6)).join(", ");
      this.u.limit.value=this.u.width.value;
      this.u.section.checked=true;
      this.schedule(false);
    } catch(e){this.status(e.message,true);}
  }
  edits(cursor=this.cursor) {return this.history.slice(0,cursor).flatMap(h=>h.ops);}
  recipe(ops=this.edits()) {return {...this.ws.recipe,operations:ops};}
  unsaved() {return !!this.ws && JSON.stringify(this.edits())!==this.saved;}
  plan() {
    const u=this.u, morph=u.morph.value, shape=u.shape.value, op=u.kind.value;
    if(!morph)throw Error(T.fsChoose);
    if(op==="patch") {
      const index=this.read("vertex");
      if(u.offset.disabled||!Number.isInteger(index))throw Error(T.fsNumber);
      return {ops:[{op,morph,shape,indices:[index],deltas:["dX","dY","dZ"].map(k=>this.read(k))}],selection:{shape,morph}};
    }
    const edit={op,morph,mask:this.mask()};
    let next=morph;
    if(op==="split") {
      edit.inside=next=u.inside.value.trim();
      edit.outside=u.outside.value.trim();
    } else {
      edit.amount=this.read("amount");
      if(op==="radial") {
        if(this.project)edit.target=next=u.target.value.trim();
        else edit.add=true;
      }
    }
    const peers=u.linked.checked&&!u.linked.disabled?this.list.filter(p=>p.fields.includes(morph)).map(p=>p.name):[shape];
    const ops=peers.map(part=>({...edit,shape:part}));
    const selection={shape,morph:next};
    if(next!==morph && this.ws.shapes.find(s=>s.name===shape).fields.includes(morph))selection.reference=morph;
    return {ops,selection};
  }
  choose() {
    const u=this.u, shape=u.shape.value, morph=u.morph.value, field={shape,morph};
    const split=this.splitFor(shape,morph);
    if(split&&u.combine.checked) {
      field.combine=split.inside===morph?split.outside:split.inside;
      if(this.ws.shapes.find(s=>s.name===shape).fields.includes(split.morph))field.reference=split.morph;
    } else if(this.active?.shape===shape&&this.active.morph===morph&&this.active.reference) {
      field.reference=this.active.reference;
    }
    return field;
  }
  compare(recipe,selection,mask=this.mask()) {
    const u=this.u;
    if(!selection.morph)throw Error(T.fsChoose);
    const body={op:"preview",id:this.ws.id,recipe,...selection,
      amount:this.read("value"),weight:this.ws.weights[+u.weight.value],mask};
    if(this.project)body.precision=u.precision.value;
    if(u.section.checked)body.section={origin:this.xyz("origin"),normal:this.xyz("normal"),radius:this.read("limit")};
    return this.request(body);
  }
  accept(result,selection,update=false) {
    const u=this.u;
    this.views.load(result,+u.weight.value);
    const item=result.shapes.find(s=>s.name===selection.shape), metrics=item.metrics;
    if(update) {
      this.fieldCount=result.changed.length;
      this.active=selection;
      this.list=result.shapes.map(({name,fields})=>({name,fields}));
      u.shape.value=selection.shape;
      u.search.value="";
      this.populate(selection.morph);
    }
    const part=this.ws.shapes.find(s=>s.name===selection.shape);
    const count=this.ws.recipe.shapes[selection.shape].vertices;
    u.rows.textContent=say(T.fsRows,{n:count,k:part.visibleCounts[+u.weight.value]});
    const distance=v=>v===0?"0":Number(v.toPrecision(5)).toString();
    u.peak.textContent=distance(metrics.maxShift);
    u.flips.textContent=metrics.inverted.length+" / "+metrics.collapsed.length;
    u.seams.textContent=metrics.joinCount?distance(metrics.joinShift):"—";
    u.flips.classList.toggle("fs-error",!!(metrics.inverted.length+metrics.collapsed.length));
    u.seams.classList.toggle("fs-error",metrics.joinShift>1e-6);
    u.cut.textContent=metrics.section?.map(c=>distance(c.length)+(c.closed?"":"*")).join(" → ")||"—";
    u.cut.title=T.fsCutHint;
    const [before,after]=this.views.panes;
    before.title.textContent=T.fsBefore+" · "+(selection.reference||(
      part.fields.includes(selection.morph)?selection.morph:T.fsBase));
    after.title.textContent=T.fsAfter+" · "+selection.morph+(selection.combine?" + "+selection.combine:"");
    if(u.kind.value==="patch"&&(update||!this.pending))this.readPoint();
    else this.style();
  }
  schedule(draft,delay=70) {
    if(!this.ws||this.busy)return;
    const seq=++this.seq;
    this.pending||=draft;
    if(this.u.kind.value==="patch"&&!this.pending) {
      this.u.offset.value="";
      this.u.offset.disabled=true;
    }
    this.ready();
    clearTimeout(this.timer);
    this.status(T.fsWorking);
    this.timer=setTimeout(async()=>{
      try {
        const plan=this.pending?this.plan():{selection:this.choose(),ops:[]};
        const data=await this.compare(this.recipe(this.edits().concat(plan.ops)),plan.selection);
        if(seq!==this.seq)return;
        this.accept(data,plan.selection);
        this.status(this.pending?T.fsPending:(this.project?T.fsSourceHint:T.fsTrial));
      } catch(e) {if(seq===this.seq)this.status(e.message,true);}
    },delay);
  }
  apply() {
    return this.exclusive(async()=>{
      const step=this.plan();
      const result=await this.compare(this.recipe(this.edits().concat(step.ops)),step.selection);
      this.accept(result,step.selection,true);
      this.history.splice(this.cursor,this.history.length,step);
      this.cursor++;this.pending=false;
      this.selectMorph();
      this.configure();
      this.tool("orbit");
      this.u.display.value="change";
      this.style();
      this.status(say(T.fsApplied,{n:this.fieldCount}));
    });
  }
  discard() {
    this.pending=false;
    this.resetMask();
    this.configure();
    this.schedule(false,0);
  }
  navigate(step) {
    if(this.busy||!this.ws)return;
    if(this.pending)return this.discard();
    const next=this.cursor+step;
    if(next<0||next>this.history.length)return;
    return this.exclusive(async()=>{
      const selection=this.history[next-1]?.selection||this.initial;
      this.resetMask();
      const result=await this.compare(this.recipe(this.edits(next)),selection);
      this.cursor=next;
      this.accept(result,selection,true);
      this.status(T.fsReady);
    });
  }
  save() {
    if(!this.ws||this.pending||!this.cursor)return;
    downloadDocument("morphbench-fields.json",JSON.stringify(this.recipe()));
    this.saved=JSON.stringify(this.edits());
  }
  importFile(input) {
    const file=input.files[0];
    input.value="";
    if(!file)return;
    return this.exclusive(async()=>{
      const recipe=await readDocument(file,this.app.bench.settings.workspaceRequestLimit);
      const ops=recipe.operations, last=ops?.at(-1);
      const selection=last?{shape:last.shape,morph:last.target||last.inside||last.morph}:this.initial;
      const result=await this.compare(recipe,selection,{protect:"joins"});
      if((this.unsaved()||this.pending)&&!window.confirm(T.fsDiscardAll)){this.status(T.fsReady);return;}
      this.history=ops.length?[{ops,selection}]:[];
      this.cursor=this.history.length;
      this.pending=false;this.resetOperation();
      this.accept(result,selection,true);
      this.saved=JSON.stringify(ops);
      this.status(T.fsReady);
    });
  }
  saveTri() {
    if(this.pending||this.project||!this.cursor)return;
    return this.exclusive(async()=>{
      const {file,report}=await this.request({op:"tri",id:this.ws.id,recipe:this.recipe()});
      downloadDocument("morphbench-edited.tri",Codec.bytes(file),"application/octet-stream");
      this.status(say(T.fsTriReady,{fields:report.fields,error:report.maxEncodingError.toPrecision(3)}));
    });
  }
  coefficient(value) {
    this.u.value.value=this.u.coeff.value=String(value);
    this.schedule(false);
  }
  bind() {
    const u=this.u;
    u.coeff.oninput=()=>this.coefficient(u.coeff.value);
    u.value.oninput=()=>{u.coeff.value=u.value.value;this.schedule(false);};
    u.weight.onchange=u.precision.onchange=()=>this.schedule(false,0);
    for(const key of ["display","vectors","alerts","vectorScale"])u[key].oninput=()=>this.style();
    u.shape.onchange=()=>{u.search.value="";this.populate(u.morph.value);this.schedule(false);};
    u.search.oninput=()=>{this.populate(u.morph.value);this.schedule(false);};
    u.morph.onchange=()=>{this.selectMorph();this.schedule(false);};
    u.combine.onchange=()=>this.schedule(false);
    u.kind.onchange=()=>{
      const patch=u.kind.value==="patch";
      if(patch){this.pending=false;this.resetMask();}
      else this.tool("orbit");
      this.configure();this.schedule(!patch,0);
    };
    u.vertex.oninput=()=>this.readPoint();
    for(const k of ["target","inside","outside","amount","dX","dY","dZ","protect","fade","mirror","invert",
                    "axis","start","end","width","falloff","ramp","linked"])u[k].oninput=()=>this.schedule(true);
    for(const k of ["section","limit","normal","origin"])u[k].oninput=()=>this.schedule(false);
  }
}
