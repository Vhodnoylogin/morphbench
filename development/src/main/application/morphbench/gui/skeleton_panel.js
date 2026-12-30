"use strict";

// The NIF tree and the HKX body frames have separate coordinate systems.
// Keep the preview detached until the user opens the exported skeleton.
class SkeletonPanel {
  constructor(panel, parent) {
    this.panel=panel;
    this.edits=new Map();
    this.box=el("details",{id:"node-copy",on:{toggle:()=>{
      if(this.box.open&&!this.nodes&&!this.busy)this.update(new Map());
      panel.app.draw();
    }}},[el("summary",{text:T.nodeTitle}),el("p",{class:"muted",text:T.nodeScope})]);
    this.menu=el("select",{"aria-label":T.nodeChoose,on:{change:()=>this.select()}});
    this.search=el("input",{type:"search",placeholder:T.nodeChoose,"aria-label":T.nodeChoose,on:{input:()=>this.filter()}});
    this.info=el("p",{class:"muted"});
    this.message=el("p",{role:"status"});
    this.form=el("fieldset",{hidden:""},[this.search,this.menu,this.info]);
    this.inputs={};
    for(const [key,label] of [["translation",T.nodeShift],["turn",T.nodeTurn],["scale",T.nodeScale]]) {
      const fields=this.inputs[key]=(key==="scale"?[""]:[" X"," Y"," Z"]).map(suffix=>
        el("input",{type:"number",class:"short",step:"any","aria-label":label+suffix,
          on:{input:()=>this.draft(true)}}));
      this.form.append(el("div",{class:"row"},[el("label",{class:"editor-field-label",text:label}),...fields]));
    }
    this.apply=panel.button(T.edApply,()=>this.commit());
    this.reset=panel.button(T.nodeReset,()=>{
      const next=new Map(this.edits);next.delete(this.block);this.update(next);
    });
    this.save=panel.button(T.nodeCopy,()=>this.update(this.edits,true));
    this.recipe=panel.button(T.nodeRecipe,()=>{
      panel.download("node-edits.json",JSON.stringify(this.payload(this.edits),null,2));
    });
    this.form.append(el("div",{class:"row editor-actions"},[this.apply,this.reset,
      panel.button(T.edReset,()=>this.update(new Map()))]),el("div",{class:"row editor-actions"},[this.save,this.recipe]));
    this.box.append(this.form,this.message);parent.append(this.box);
  }
  payload(edits) {
    return {sourceSha256:this.panel.bench._payload.source.sha256,edits:[...edits.values()]};
  }
  async update(edits,download=false) {
    if(this.busy)return;
    this.busy=this.form.disabled=true;
    try {
      if(this.panel.bench.collider_edit_state().changed.length)throw Error(T.nodeCapsules);
      const response=await fetch("/api/workspace/nodes"+(download?"/nif":""),{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(this.payload(edits))});
      if(!response.ok)throw Error((await response.json()).error);
      if(download) {
        this.panel.download("skeleton-pose.nif",await response.arrayBuffer(),"application/octet-stream");
        return;
      }
      const report=await response.json();
      this.nodes=new Map(report.nodes.map(row=>[row.block,row]));
      this.edits=edits;
      this.changed=report.resultSha256!==report.sourceSha256;
      this.form.hidden=false;
      this.message.textContent=say(T.nodeCounts,{edited:report.nodes.filter(row=>row.changed).length,
        moved:report.nodes.filter(row=>row.position.some((x,i)=>x!==row.original[i])).length});
      this.filter();
    } catch(e){this.message.textContent=e.message;}
    finally{this.busy=this.form.disabled=false;}
  }
  filter() {
    const term=this.search.value.trim().toLowerCase();
    const rows=[...this.nodes.values()].filter(row=>row.name.toLowerCase().includes(term)||String(row.block)===term);
    const bone=this.panel.selected()?.bone;
    const selected=rows.find(row=>row.block===this.block)||rows.find(row=>row.name===bone)||rows[0];
    this.menu.replaceChildren(...rows.map(row=>el("option",{value:row.block,
      text:(row.changed?"• ":"")+row.block+" · "+row.name})));
    if(selected)this.menu.value=String(selected.block);
    this.select();
  }
  select() {
    this.block=this.menu.value===""?null:Number(this.menu.value);
    const row=this.nodes.get(this.block);
    this.draft(false);
    const xyz=point=>point.map(x=>rnd(x,4)).join("  ");
    this.info.textContent=row?xyz(row.original)+" → "+xyz(row.position)+(row.canTurn?"":" · "+T.nodeMirror):T.nodeEmpty;
    for(const [key,fields] of Object.entries(this.inputs)) {
      const values=key==="scale"?[row?.scale]:key==="turn"?this.edits.get(this.block)?.turn:row?.translation;
      fields.forEach((input,i)=>{
        input.disabled=!row||key==="turn"&&!row.canTurn;
        input.exact=values?.[i]??0;
        input.value=input.initial=input.disabled?"":String(+input.exact.toPrecision(7));
        input.title=String(input.exact);
      });
    }
    this.panel.app.draw();
  }
  draft(dirty) {
    this.search.disabled=this.menu.disabled=dirty;
    this.save.disabled=this.recipe.disabled=dirty||!this.changed;
    this.apply.disabled=!dirty;
    this.reset.disabled=!dirty&&!this.edits.has(this.block);
  }
  commit() {
    const change={block:this.block,...this.edits.get(this.block)};
    for(const [key,fields] of Object.entries(this.inputs)) {
      if(fields[0].disabled||fields.every(input=>input.value===input.initial))continue;
      const values=fields.map(input=>input.value===input.initial?input.exact:input.valueAsNumber);
      if(!values.every(Number.isFinite)){this.message.textContent=T.edInvalid;return;}
      change[key]=key==="scale"?values[0]:values;
    }
    if(Object.keys(change).length===1)this.select();
    else this.update(new Map(this.edits).set(this.block,change));
  }
  draw(project,add) {
    if(!this.box.open||!this.nodes)return;
    const selected=this.nodes.get(this.block);
    for(const [key,stroke] of [["original","#ffc168"],["position","#5ce5f0"]]){
      if(key==="original"&&!this.changed)continue;
      const points=new Map([...this.nodes].map(([id,row])=>[id,project(row[key])]));
      let d="";
      for(const row of this.nodes.values())if(points.has(row.parent))
        d+="M"+points.get(row.parent)+"L"+points.get(row.block);
      add("path",{d,stroke,fill:"none","stroke-width":1.3,opacity:.75});
      if(selected){
        const [cx,cy]=points.get(this.block);
        add("circle",{cx,cy,r:key==="original"?7:4,stroke,fill:key==="original"?"none":stroke});
      }
    }
  }
}
