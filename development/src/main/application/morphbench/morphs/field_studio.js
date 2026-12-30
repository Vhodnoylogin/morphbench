"use strict";

// A preview is a pure request over a pinned source. Only an acknowledged edit
// enters local history. A late HTTP response cannot replace a newer comparison.
class FieldStudio {
  constructor(app) {
    this.app=app;
    this.panel=new FieldControls(this);
    this.u=this.panel.ui;
    this.history=[];this.cursor=0;this.strokes=[];this.projects=[];
    this.pending=false;this.busy=false;this.seq=0;
    this.bind();
    this.tool("orbit");
    this.configure(true);
    this.ready();
  }
  async show() {
    const p=this.panel;
    p.dialog.showModal();
    try {
      this.views??=new FieldViews(p.pair,this.app.data,(tool,points)=>this.stroke(tool,points));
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
    u.source.disabled=this.busy;
    u.undo.disabled=this.busy||(!this.cursor&&!this.pending);
    u.redo.disabled=this.busy||this.pending||this.cursor===this.history.length;
    u.load.disabled=!available||this.busy;
    u.save.disabled=this.busy||this.pending||!this.cursor;
    u.verify.hidden=u.package.hidden=!this.project;
    u.verify.disabled=this.busy||this.pending;
    u.tri.hidden=!available||this.project;
    u.tri.disabled=u.package.disabled=u.save.disabled;
    u.discard.disabled=!this.pending;
    u.apply.disabled=!available||!u.morph.value;
    u.combine.disabled=this.pending;
    u.changed.textContent=String(this.fieldCount||0);
    u.last.disabled=!this.strokes.length;
    u.count.textContent=this.strokes.length?say(T.fsDabs,{count:this.strokes.length}):T.fsWhole;
  }
  async request(body) {
    const text=JSON.stringify(body);
    if(new Blob([text]).size>this.app.bench.settings.workspaceRequestLimit)throw Error(T.edTooLarge);
    const res=await fetch("/api/fields",{method:"POST",headers:{"Content-Type":"application/json"},body:text});
    const json=await res.json();
    if(!res.ok) throw Error(json.error||res.statusText);
    return json;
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
  roots() {return this.u.roots.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);}
  async scan() {
    const u=this.u;
    await this.exclusive(async()=>{
      const roots=this.roots();
      if(!roots.length)throw Error(T.fsFolders);
      const {projects}=await this.request({op:"catalog",roots});
      if(this.roots().join("\n")!==roots.join("\n"))throw Error(T.fsRescan);
      this.projects=projects;
      u.filter.value="";
      this.filterProjects();
      u.sourceMsg.textContent=say(T.fsFound,{n:this.projects.length});
    },u.sourceMsg);
  }
  filterProjects() {
    const u=this.u;
    u.project.replaceChildren();
    const query=u.filter.value.toLowerCase().trim();
    this.projects.forEach(({project,osp},i)=>{
      const text=project+"  ·  "+osp;
      if(!query || text.toLowerCase().includes(query))u.project.append(el("option",{text,value:i}));
    });
    u.project.selectedIndex=u.project.options.length?0:-1;
    u.open.disabled=!u.project.value;
  }
  openProject() {
    const entry=this.projects[Number(this.u.project.value)];
    if(entry)return this.open({op:"project",...entry,roots:this.roots()});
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
      u.basis.textContent=this.project?T.fsSourceBasis:T.fsBuiltBasis;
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
    this.options(u.other,this.fields().filter(x=>x!==value),u.other.value);
    u.target.value=value+"_Edit";
    u.inside.value=value+"_In";u.outside.value=value+"_Out";
    const peers=this.list.filter(x=>x.fields.includes(value));
    u.links.textContent=peers.map(x=>x.name).join(" · ");
    u.linked.disabled=peers.length<2;
    const split=this.splitFor(u.shape.value,value);
    this.panel.labels.combine.hidden=!split;
    u.combine.checked=false;
    u.apply.disabled=!value;
  }
  splitFor(shape,field) {
    return this.edits().find(e=>e.shape===shape&&e.op==="split"&&(field===e.inside||field===e.outside));
  }
  configure(defaults=false) {
    const u=this.u, labels=this.panel.labels, kind=u.kind.value;
    const split=kind==="split", radial=kind==="radial", smooth=kind==="smooth";
    for(const id of ["inside","outside"])labels[id].hidden=!split;
    labels.amount.hidden=split;
    labels.steps.hidden=!smooth;
    labels.other.hidden=kind!=="mix";
    labels.new.hidden=split;
    if(defaults) {
      u.amount.value=({gain:-.25,smooth:.4,radial:-.035,mix:.5,split:0})[kind];
      u.amount.min=smooth?"0":"-10000";
      u.amount.max=smooth?"1":"10000";
      u.amount.step=radial?".005":".01";
      u.new.checked=radial;
      if(radial)u.axis.checked=u.axisGroup.open=true;
    }
    labels.target.hidden=!u.new.checked||split;
    u.hint.textContent=({gain:T.fsGainHint,smooth:T.fsSmoothHint,radial:T.fsRadialHint,
                         mix:T.fsMixHint,split:T.fsSplitHint})[kind];
  }
  tool(key) {
    this.mode=key;
    for(const id of ["orbit","paint","erase","pickA","pickB"])this.u[id].setAttribute("aria-pressed",String(id===key));
    if(["paint","erase"].includes(key))this.u.display.value="mask";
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
    return {tool:this.mode,radius:this.read("radius"),display:u.display.value,alerts:u.alerts.checked,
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
    if(this.strokes.length)m.strokes=this.strokes;
    return m;
  }
  stroke(tool,points) {
    if(this.busy)return;
    const u=this.u;
    try {
      if(tool==="pickA"||tool==="pickB") {
        u[tool==="pickA"?"start":"end"].value=points[0].map(v=>rnd(v,4)).join(", ");
        u.axis.checked=true;
        this.tool("orbit");
      } else {
        this.strokes.push({points,radius:this.read("radius"),feather:this.read("feather"),
                           opacity:this.read("opacity"),erase:tool==="erase"});
      }
      this.schedule(true);
    } catch(e){this.status(e.message,true);}
  }
  removeStroke() {this.strokes.pop();this.schedule(true);}
  resetMask() {
    const u=this.u;
    this.strokes=[];
    u.invert.checked=u.axis.checked=false;
    u.fade.value="0";u.protect.value="joins";u.mirror.checked=true;
    this.tool("orbit");
  }
  resetOperation() {
    // Assigning select.value fires no change event. Reset the visible controls
    // and constraints together, even if the old tool had no amount input.
    const u=this.u;
    u.kind.value="gain";
    u.linked.checked=false;
    u.axisGroup.open=false;
    u.display.value="length";
    this.resetMask();
    this.configure(true);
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
    const edit={op,morph,mask:cloneJSON(this.mask())};
    let next=morph;
    if(op==="split") {
      edit.inside=next=u.inside.value.trim();
      edit.outside=u.outside.value.trim();
    } else {
      edit.amount=this.read("amount");
      if(u.new.checked)edit.target=next=u.target.value.trim();
      if(op==="smooth")edit.steps=this.read("steps");
      if(op==="radial")edit.add=!u.new.checked;
      if(op==="mix")edit.other=u.other.value;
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
    this.style();
  }
  schedule(draft,delay=70) {
    if(!this.ws||this.busy)return;
    const seq=++this.seq;
    this.pending||=draft;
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
      this.configure(true);
      this.tool("orbit");
      this.u.display.value="change";
      this.style();
      this.status(say(T.fsApplied,{n:this.fieldCount}));
    });
  }
  discard() {
    this.pending=false;
    this.resetMask();
    this.configure(true);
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
    this.app.editorPanel.download("morphbench-fields.json",JSON.stringify(this.recipe()));
    this.saved=JSON.stringify(this.edits());
  }
  importFile(input) {
    const file=input.files[0];
    input.value="";
    if(!file)return;
    return this.exclusive(async()=>{
      if(file.size>this.app.bench.settings.workspaceRequestLimit)throw Error(T.edTooLarge);
      const recipe=JSON.parse(await file.text());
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
      this.app.editorPanel.download("morphbench-edited.tri",Codec.bytes(file),"application/octet-stream");
      this.status(say(T.fsTriReady,{fields:report.fields,error:report.maxEncodingError.toPrecision(3)}));
    });
  }
  exportProject() {
    if(this.pending||!this.project||!this.cursor)return;
    return this.exclusive(async()=>{
      const title=this.u.projectName.value.trim();
      const result=await this.request({op:"package",id:this.ws.id,recipe:this.recipe(),title});
      this.app.editorPanel.download("BodySlide-"+title.replace(/[^a-z0-9 _.-]/gi,"_")+".zip",
                                    Codec.bytes(result.zip),"application/zip");
      this.panel.exporter.close();
      this.u.exportMsg.textContent="";
      this.status(T.fsOverlay);
    },this.u.exportMsg);
  }
  verifyProject() {
    const u=this.u;
    return this.exclusive(async()=>{
      const nif=u.nif.value.trim(), weight=+u.endpoint.value;
      const report=await this.request({op:"verify",id:this.ws.id,recipe:this.recipe(),nif,weight});
      if(nif!==u.nif.value.trim()||weight!==+u.endpoint.value)return;
      const values=Object.entries(report.shapes).map(([shape,x])=>el("p",{text:say(T.fsVerified,{
        shape,n:x.source,k:x.built,base:fmtFieldError(x.maxError),
        count:Object.keys(x.fields||{}).length,error:fmtFieldError(Math.max(0,...Object.values(x.fields||{})))
      })}));
      function fmtFieldError(n){return n?Number(n.toPrecision(5)):0;}
      u.verifyMsg.replaceChildren(el("b",{text:T.fsMatch}),...values,
        el("small",{text:"TRI · "+report.source.triSha256}));
    },u.verifyMsg);
  }
  coefficient(value) {
    this.u.value.value=this.u.coeff.value=String(value);
    this.schedule(false);
  }
  bind() {
    const u=this.u;
    u.coeff.oninput=()=>this.coefficient(u.coeff.value);
    u.value.oninput=()=>{u.coeff.value=u.value.value;this.schedule(false);};
    u.weight.onchange=()=>this.schedule(false,0);
    for(const key of ["display","vectors","alerts","radius","vectorScale"])u[key].oninput=()=>this.style();
    u.shape.onchange=()=>{u.search.value="";this.populate(u.morph.value);this.schedule(false);};
    u.search.oninput=()=>{this.populate(u.morph.value);this.schedule(false);};
    u.morph.onchange=()=>{this.selectMorph();this.schedule(false);};
    u.combine.onchange=()=>this.schedule(false);
    u.kind.onchange=()=>{this.configure(true);this.schedule(true);};
    u.new.onchange=()=>{this.configure(false);this.schedule(true);};
    for(const k of ["target","inside","outside","amount","steps","other","protect","fade","mirror","invert",
                    "axis","start","end","width","falloff","ramp","linked"])u[k].oninput=()=>this.schedule(true);
    for(const k of ["section","limit","normal","origin"])u[k].oninput=()=>this.schedule(false);
  }
}
