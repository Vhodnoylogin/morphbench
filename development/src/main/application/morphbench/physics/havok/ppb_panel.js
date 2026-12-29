"use strict";
// Numeric edits still belong to EditorPanel. This adapter asks the Python
// parser to resolve the exact workspace recipe, never a path from a browser.
class PpbPanel {
  constructor(editor, parent) {
    this.editor=editor;
    this.bench=editor.bench;
    this.changed={};
    this.inputs={};
    this.revision=0;
    this.reading=0;
    const field=(text,control)=>el("label",{class:"editor-field"},[text,control]);
    const button=(name,text,act)=>{
      const b=editor.button(text,act);
      b.dataset.ppb=name;
      return b;
    };
    const more=(title,items)=>el("details",null,[el("summary",{text:title}),...items]);
    const line=(text)=>el("p",{class:"muted",text});
    const row=items=>el("div",{class:"row editor-actions"},items);
    const reload=()=>this.refresh();
    const entry=(key,placeholder)=>el("input",{type:"text",maxlength:256,placeholder,
      "data-ppb":key,on:{input:reload}});
    this.npc=entry("npc","000807:Example.esp");
    this.npc.addEventListener("input",()=>{this.actor=null;});
    this.race=entry("race","EditorID");
    this.model=entry("model","actors/…/skeleton_female.nif");
    this.sex=el("select",{"data-ppb":"sex",on:{change:reload}},
      [["",T.ppbAuto],["F",T.ppbFemale],["M",T.ppbMale]].map(([value,text])=>el("option",{value,text})));
    this.discover=el("input",{type:"checkbox",checked:true,on:{change:reload}});
    const upload=el("input",{"data-ppb":"files",type:"file",multiple:true,accept:".txt,.ini,.json",
      on:{change:()=>this.read(upload)}});
    this.files=el("p",{class:"ppb-files"});
    this.detach=button("detach",T.ppbDetach,()=>{
      this.actor=null;
      this.observations=null;
      this.flashFiles();
      this.refresh();
    });
    this.detach.hidden=true;
    this.source=more(T.ppbInputs,[
      el("label",null,[this.discover," "+T.ppbDiscover]),
      field(T.ppbUpload,upload),this.files,this.detach,line(T.ppbFilesHint),
      field(T.ppbSex,this.sex),field(T.ppbRace,this.race),field(T.ppbModel,this.model),
      button("clear",T.ppbClear,()=>this.clear())
    ]);
    this.status=el("p",{role:"status","aria-live":"polite",class:"ppb-status"});
    this.summary=el("div",{class:"ppb-summary"});
    this.layers={};
    const legend=[];
    for(const [name,label] of [["file",T.ppbOriginal],["plan",T.ppbPredicted],["game",T.ppbGame]]) {
      const box=el("input",{type:"checkbox",checked:true,on:{change:()=>{
        this.motion?.render(this.sample);
        editor.app.draw();
      }}});
      this.layers[name]=box;
      legend.push(el("label",{"data-ppb-layer":name},[box," "+label]));
    }
    this.focus=el("input",{type:"checkbox",checked:true,"data-ppb":"focus",on:{change:()=>editor.app.draw()}});
    legend.push(el("label",null,[this.focus," "+T.ppbFocus]));
    this.tilt=el("input",{type:"range",min:-90,max:90,step:1,value:0,
      "aria-label":T.ppbTilt,on:{input:()=>{this.degrees.textContent=this.tilt.value+"°";reload();}}});
    this.degrees=el("output",{text:"0°"});
    this.tiltRow=row([el("span",{text:T.ppbTilt}),this.tilt,this.degrees]);
    this.samples=el("div",{class:"ppb-samples"});
    this.allow=el("input",{type:"checkbox","data-ppb":"activate",on:{change:()=>this.buttons()}});
    this.activate=el("label",{class:"ppb-activate"},[this.allow," "+T.ppbActivate]);
    this.fromProfile=button("apply",T.ppbUse,()=>this.use());
    this.nif=button("nif",T.ppbNif,()=>this.saveNif());
    this.global=button("global",T.ppbGlobal,()=>this.query("globalTuning"));
    this.personal=button("personal",T.ppbPersonal,()=>this.query("npc"));
    this.exports=el("div",{class:"ppb-downloads"});
    this.scope=line(T.ppbScope);
    this.body=el("div",null,[this.summary,row(legend),this.tiltRow,this.samples,this.activate,
      row([this.fromProfile,this.nif,this.global,this.personal])]);
    this.root=el("details",{class:"collider-source-settings ppb-workbench"},[
      el("summary",{text:T.ppbHeading}),this.scope,this.source,field(T.ppbBase,this.npc),
      row([button("preview",T.ppbCheck,()=>this.query())]),this.status,this.body,this.exports
    ]);
    parent.appendChild(this.root);
    this.root.addEventListener("toggle",()=>{this.refresh();editor.app.draw();});
    for(const fields of Object.values(editor.capsuleFields))
      for(const input of fields)input.addEventListener("input",()=>this.invalidate(T.ppbDraft));
    editor.ppbSource.addEventListener("input",()=>this.invalidate(T.edApplyBeforeExport));
  }
  clear() {
    ++this.reading;
    this.inputs={};
    this.changed={};
    this.actor=null;
    this.observations=null;
    this.npc.value=this.race.value=this.model.value=this.sex.value="";
    this.exports.replaceChildren();
    this.flashFiles();
    this.refresh();
  }
  flashFiles() {
    const list=Object.keys(this.inputs);
    if(this.observations)list.push(this.observations.run);
    this.detach.hidden=!this.observations;
    this.files.textContent=list.join(" · ");
  }
  async read(upload) {
    const files=[...upload.files],ticket=++this.reading;
    upload.value="";
    this.invalidate(T.ppbReading);
    try {
      if(files.reduce((n,f)=>n+f.size,0)>this.bench.settings.workspaceRequestLimit)throw Error(T.edInvalid);
      const batch={},seen=new Set();
      let trace;
      for(const f of files) {
        const key=f.name.toLowerCase();
        if(seen.has(key)||(!key.endsWith(".json")&&!/\.(ini|txt)$/.test(key)))throw Error(T.edInvalid);
        seen.add(key);
        const json=key.endsWith(".json");
        const value=new TextDecoder("utf-8",{fatal:true,ignoreBOM:!json}).decode(await f.arrayBuffer());
        if(json) {
          if(trace)throw Error(T.edInvalid);
          trace=JSON.parse(value);
          if(trace?.schema!==1||!Array.isArray(trace.observations))throw Error(T.edInvalid);
        } else batch[f.name]=value;
      }
      if(ticket!==this.reading)return;
      if(Object.keys(batch).length) {
        for(const name of Object.keys(this.inputs))if(seen.has(name.toLowerCase()))delete this.inputs[name];
        Object.assign(this.inputs,batch);
        // Reopening one file must leave other pending downloads available.
        for(const name of Object.keys(this.changed))if(seen.has(name.toLowerCase()))delete this.changed[name];
        this.showDownloads();
      }
      if(trace){this.actor=null;this.observations=trace;}
      this.flashFiles();
      this.refresh();
    } catch(error) { if(ticket===this.reading)this.issue(error); }
  }
  invalidate(message="") {
    clearTimeout(this.timer);
    this.abort?.abort();
    ++this.revision;
    const redraw=!!this.plan;
    this.plan=null;
    this.sample=null;
    this.motion=null;
    if(redraw)this.editor.app.draw();
    this.body.hidden=true;
    this.status.textContent=message;
    this.status.classList.remove("ppb-error");
  }
  issue(error) {
    this.invalidate(error.message);
    this.status.classList.add("ppb-error");
    this.editor.app.draw();
  }
  refresh() {
    this.invalidate();
    if(!this.root.open)return;
    const cap=this.editor.selected();
    if(!cap){this.status.textContent=T.ppbChoose;return;}
    const key=cap.bone+"|"+cap.index;
    if(this.selection!==key) {
      this.selection=key;
      this.tilt.value="0";
      this.degrees.textContent="0°";
      this.allow.checked=false;
    }
    this.timer=setTimeout(()=>this.query(null,false),180);
  }
  async query(scope=null,commit=true) {
    if(!this.bench.server){this.issue(Error(T.edServer));return;}
    if(this.editor.ppbRawDirty){this.issue(Error(T.edApplyBeforeExport));return;}
    if(commit&&!this.editor.commitCapsule())return;
    const cap=this.editor.selected();
    if(!cap){this.invalidate(T.ppbChoose);return;}
    this.invalidate(T.ppbReading);
    const current=this.revision;
    this.abort=new AbortController();
    try {
      const context={npc:this.npc.value.trim(),race:this.race.value.trim(),
        model:this.model.value.trim(),sex:this.sex.value};
      const options={bone:cap.bone,index:cap.index,context,scope,files:this.inputs,
        discover:this.discover.checked,activate:scope==="globalTuning"&&this.allow.checked,
        tilt:Number(this.tilt.value),observations:this.observations,actor:this.actor};
      const recipe=this.bench.workspace_recipe();
      const request=JSON.stringify({recipe,options});
      if(new Blob([request]).size>this.bench.settings.workspaceRequestLimit)throw Error(T.edInvalid);
      const response=await fetch("/api/workspace/ppb",{method:"POST",headers:{"Content-Type":"application/json"},
        body:request,signal:this.abort.signal});
      const result=await response.json();
      if(current!==this.revision)return;
      if(!response.ok)throw Error(ppbReason(result.code)||result.error);
      const selected=this.editor.selected();
      if(selected?.bone!==result.target.bone||selected.index!==result.target.index)return;
      this.plan=result;
      if(scope) {
        for(const [name,text] of Object.entries(result.files)) {
          for(const key of Object.keys(this.inputs))if(key.toLowerCase()===name.toLowerCase())delete this.inputs[key];
          this.inputs[name]=this.changed[name]=text;
        }
        this.allow.checked=false;
        this.flashFiles();
        this.showDownloads();
      }
      this.show();
      this.editor.app.draw();
    } catch(error) { if(current===this.revision&&error.name!=="AbortError")this.issue(error); }
  }
  showDownloads() {
    const downloads=Object.entries(this.changed).map(([name,text])=>{
      const button=this.editor.button(name,()=>this.editor.download(name,text,"text/plain;charset=utf-8"));
      button.dataset.ppbFile=name;
      return button;
    });
    if(!downloads.length){this.exports.replaceChildren();return;}
    this.exports.replaceChildren(el("strong",{text:T.ppbStaged}),
      el("p",{text:T.ppbDownloadHint}),...downloads);
  }
  use() {
    const t=this.plan?.target;
    if(t?.configured&&!this.editor.ppbRawDirty)
      this.editor.app.invoke("collider_set",t.bone,t.index,t.configured);
  }
  saveNif() {
    const t=this.plan?.target;
    if(t&&/^[^<>:"/\\|?*]+\.nif$/i.test(t.filename))this.editor.exportSkeleton(t.filename);
  }
  buttons() {
    if(!this.plan)return;
    const {target:t,inputs}=this.plan;
    const errors=(key,required)=>{
      const absent=required.filter(name=>!inputs.includes(name));
      return [...t.errors[key].map(ppbReason),...absent];
    };
    const files=["PPB_skeletons.txt"];
    for(const [key,button,required] of [
      ["npc",this.personal,files],["globalTuning",this.global,[...files,"PPB_tuning.txt"]]
    ]) {
      const reasons=errors(key,required);
      if(key==="globalTuning"&&t.activationRequired&&!this.allow.checked)reasons.push(T.ppbActivate);
      button.disabled=!!reasons.length;
      button.title=reasons.join(" · ");
    }
    this.fromProfile.disabled=!t.configured||!this.editor.selected()?.editable;
    this.activate.hidden=!t.activationRequired||!!t.errors.globalTuning.length;
    this.nif.disabled=!this.editor.selected()?.editable;
  }
  show() {
    const {target:t,mirror,inputs,rule}=this.plan;
    this.status.textContent=[t.family||T.ppbUnknown,t.role||t.bone+" ["+t.index+"]",t.key||"—"].join(" · ");
    this.summary.replaceChildren();
    const note=(text,warning=false)=>this.summary.appendChild(el("p",{text,class:warning?"ppb-warning":"muted"}));
    const source=({npc:"npcCap",global:"sculpt",nif:"NIF"})[t.source];
    note((source||T.ppbUnknown)+" · "+(inputs.join(", ")||T.ppbNoFiles),!source);
    if(!inputs.includes("PPB_tuning.txt")||!inputs.includes("PPB_skeletons.txt"))note(T.ppbMissingFiles,true);
    if(t.assigned?.sex&&!this.sex.value)note(T.ppbSex+" · "+(t.assigned.sex==="F"?T.ppbFemale:T.ppbMale));
    if(t.assigned?.model)note(t.assigned.model);
    if(t.gateMatch||t.activationRequired&&!t.errors.globalTuning.length)note(T.ppbSameName);
    if(t.gate)note("sculpt "+t.gate.file+" "+(t.gate.slot||"*")+" · "+(t.gateMatch?T.ppbYes:T.ppbNo),!t.gateMatch);
    else if(t.key)note(T.ppbInactive);
    const warnings=new Set([...t.errors.npc,...t.errors.globalTuning,t.unresolved,
      ...t.notes.map(n=>n.code)].filter(k=>k&&k!=="npc_base_required"));
    for(const key of warnings)note(ppbReason(key),true);
    if(mirror) {
      const mode=mirror.mode==="hkx"?"HKX":mirror.mode==="x"?"X":T.ppbUnknown;
      note([mirror.bone,mirror.source==="mirror"?T.ppbMirrored+" "+mode:T.ppbLeftFile].filter(Boolean).join(" · "));
      if(!mirror.verified)note(T.ppbRefNeeded,true);
    }
    if(rule.driver) {
      note(rule.driver+" · "+(rule.enabled?T.ppbYes:T.ppbNo));
      for(const [i,weights] of rule.weights.entries()) {
        const terms=Object.entries(weights).map(([name,w])=>name+" × "+Number(w.toFixed(4)));
        if(terms.length)note((i?"B":"A")+" · "+terms.join(" + "));
      }
      if(rule.enabled&&rule.group!=="Pelvis")note(T.ppbTrack);
    }
    const details=el("details",null,[el("summary",{text:T.ppbDetails}),
      el("p",{text:[t.filename,t.slotName+" ["+t.index+"]",t.kind,"#"+t.block].join(" · ")}),
      el("p",{text:t.path}),
      ...[["NIF",t.nifSha256],["HKX",t.hkxSha256],...Object.entries(this.plan.hashes)]
        .filter(([,hash])=>hash).map(([file,hash])=>el("p",{text:file+" · "+hash.slice(0,12),title:hash}))]);
    this.summary.appendChild(details);
    for(const rule of t.assigned?.trace||[])
      details.appendChild(el("p",{text:rule.source+" · "+rule.line+" · "+rule.key+" → "+rule.path}));
    if(t.privateWorlds) {
      const world=t.privateWorlds;
      const values=Object.entries(world.channels).map(([k,v])=>k+" "+v);
      details.appendChild(el("p",{text:[T.ppbWorld,world.disabled||!world.requested?T.ppbNo:T.ppbYes,...values].join(" · ")}));
    }
    this.tiltRow.hidden=t.slot!=="Com"||!t.hkxSha256||!t.configured||!rule.enabled||!!this.plan.samples;
    this.body.hidden=false;
    this.buttons();
    this.showSamples();
  }
  showSamples() {
    const samples=this.plan.samples;
    this.samples.replaceChildren();
    this.sample=null;
    this.motion=null;
    if(!samples)return;
    const select=el("select",{"aria-label":T.ppbActors,"data-ppb":"actors"});
    select.appendChild(el("option",{value:"",text:T.ppbActors}));
    for(const actor of samples.actors)
      select.appendChild(el("option",{value:actor.form,text:"0x"+actor.form.toString(16).toUpperCase()+" · "+actor.npc}));
    select.value=samples.actor?.form??"";
    select.addEventListener("change",()=>{
      const actor=samples.actors.find(x=>x.form===Number(select.value));
      this.actor=actor?.form??null;
      this.npc.value=actor?.npc||"";
      this.refresh();
    });
    this.samples.appendChild(select);
    if(samples.skipped?.length) {
      const omitted=new Map();
      for(const {reason} of samples.skipped) {
        const label=reason==="unattached"?T.ppbDetached:reason==="transition"?T.ppbTransient:
          reason==="missing_read"?T.ppbNoReading:T.ppbInputGap;
        omitted.set(label,(omitted.get(label)||0)+1);
      }
      this.samples.appendChild(el("p",{class:"muted",text:T.ppbSkipped+" · "+
        [...omitted].map(([label,n])=>n+" "+label).join(" · ")}));
    }
    if(!samples.frames?.length) {
      this.samples.appendChild(el("p",{text:samples.frames?T.ppbNoSamples:T.ppbActors}));
      return;
    }
    const pass=samples.status==="within_tolerance";
    this.samples.appendChild(el("strong",{text:(pass?T.ppbMatch:T.ppbDifference)+" · "+samples.frames.length+
      " / "+(samples.frames.length+samples.skipped.length),class:pass?"":"ppb-warning"}));
    const labels={world:T.ppbWorldError,local:T.ppbLocalError,radius:T.edRadius,reprojection:T.ppbReproject};
    if(samples.maxima.bounds!=null)labels.bounds=T.ppbWorldBounds;
    if(samples.frames.some(f=>f.sides.some(s=>s.worldSource==="Havok")))
      this.samples.appendChild(el("p",{class:"ppb-warning",text:T.ppbPpbtGap}));
    const metrics=el("dl",{class:"ppb-errors"});
    for(const [key,label] of Object.entries(labels))metrics.append(el("dt",{text:label}),
      el("dd",{text:samples.maxima[key].toFixed(7)+" / "+samples.limits[key]}));
    const slider=el("input",{type:"range",min:0,max:samples.frames.length-1,step:1,value:0,"aria-label":T.ppbFrame});
    const summary=el("output");
    this.motion=new PpbMotionView(samples,this.layers,this.editor.svgNamespace);
    const selectFrame=()=>{
      this.sample=samples.frames[Number(slider.value)];
      const f=this.sample;
      this.motion.render(f);
      summary.textContent=T.ppbFrame+" "+(f.driveFrame?f.driveFrame+" → ":"")+f.frame+
        " · UID "+f.series.join(" / ")+" · "+T.ppbState+" "+f.knockState+
        " · "+f.sides.map(s=>s.worldSource).join(" / ");
      this.editor.app.draw();
    };
    slider.addEventListener("input",selectFrame);
    this.samples.append(el("p",{text:T.ppbMeasured}),metrics,slider,summary,this.motion.root);
    selectFrame();
  }
  draw(state,visible,project,projection,add) {
    if(!this.root.open||!this.plan)return;
    const {target,mirror,tilted}=this.plan;
    if(target.bone!==state.selected?.bone||target.index!==state.selected.index)return;
    for(const part of [target,mirror]) {
      if(!part?.bone||!visible.has(part.bone))continue;
      const matrix=state.bodyMatrices[part.bone];
      if(!matrix)continue;
      const live=this.sample?.sides.find(item=>item.bone===part.bone);
      const map=v=>project(editorPoint(matrix,v));
      const size=Math.hypot(...matrix.slice(0,3).map(row=>row[0]));
      const contour=(key,cap)=>{
        if(!this.layers[key].checked||!cap)return;
        const attrs=ppbOutline(map(cap.p1),map(cap.p2),cap.radius*size,projection);
        if(attrs)add("path",{"data-ppb-layer":key,"data-ppb-node":part.bone,
          fill:"none","vector-effect":"non-scaling-stroke",...attrs});
      };
      contour("file",part.original);
      contour("plan",live?.predicted||(part===target&&tilted)||part.configured);
      contour("game",live?.measured);
    }
  }
}

// Build in the orthographic camera plane, then account for independent
// rounding of the two WebGL buffer dimensions. A projected point is a circle.
function ppbOutline(a,b,r,{scale:sx,scaleY:sy=sx}) {
  if(![...a,...b,r,sx,sy].every(Number.isFinite)||r<=0||sx<=0||sy<=0)return null;
  const x=a[0]/sx,y=a[1]/sy,dx=b[0]/sx-x,dy=b[1]/sy-y,length=Math.hypot(dx,dy);
  const u=length>1e-9?-r*dy/length:0,v=length>1e-9?r*dx/length:r;
  return {transform:"scale("+sx+" "+sy+")",
    d:["M",x+u,y+v,"l",dx,dy,"a",r,r,0,0,0,-2*u,-2*v,
      "l",-dx,-dy,"a",r,r,0,0,0,2*u,2*v,"Z"].join(" ")};
}

function ppbReason(key) {
  if(!key)return "";
  const errors={
    sex_required:T.ppbChooseSex,ambiguous_node:T.ppbAmbiguous,ambiguous_layout:T.ppbBadSlot,
    unknown_layout:T.ppbBadSlot,unsupported_shape:T.ppbShape,female_only:T.ppbFemaleOnly,
    disabled_group:T.ppbDisabled,invalid_choice:T.ppbChoice,setting_default:T.ppbDefault,
    invalid_text:T.ppbBadFile,invalid_filename:T.ppbBadFile,invalid_sculpt:T.ppbBadRules,
    invalid_target:T.edInvalid,invalid_sex:T.edInvalid,invalid_scope:T.edInvalid,
    invalid_geometry:T.edInvalid,invalid_angle:T.edInvalid,invalid_index:T.edInvalid,
    invalid_npc_role:T.ppbBadRules,invalid_npc_slot:T.ppbBadRules,
    round_trip_failed:T.ppbRoundTrip,sculpt_required:T.ppbActivate,
    wrong_ppb_build:T.ppbWrongProfile,wrong_nif:T.ppbWrongProfile,wrong_hkx:T.ppbWrongProfile,
    different_profile:T.ppbWrongProfile,missing_settings:T.ppbWrongProfile,missing_choices:T.ppbWrongProfile,
    wrong_actor:T.ppbWrongBody,actor_changed:T.ppbWrongBody,wrong_child:T.ppbWrongBody,wrong_family:T.ppbWrongBody,
    missing_role:T.ppbWrongBody,base_mismatch:T.ppbWrongBody,invalid_sample:T.ppbInvalidSample,
    invalid_track:T.ppbInvalidSample,duplicate_drive:T.ppbInvalidSample,sample_order:T.ppbInvalidSample,
    invalid_pose:T.ppbInvalidSample,reference_mismatch:T.ppbWrongProfile,
    no_global_key:T.ppbNoKey,no_npc_address:T.ppbNoAddress,edit_right:T.ppbUseRight,
    npc_priority:T.ppbPriority,sculpt_conflict:T.ppbConflict,unknown_slot:T.ppbBadSlot,
    npc_base_required:T.ppbBadBase,auto_fit:T.ppbAutoFit,missing_pose:T.ppbPoseNeeded,
    missing_pair:T.ppbRefNeeded,invalid_file:T.ppbBadFile,unsafe_path:T.ppbBadFile,
    missing_tuning:T.ppbMissingFiles,missing_skeletons:T.ppbMissingFiles,invalid_settings:T.ppbBadFile,
    changed_layout:T.ppbChangedLayout,partial_group:T.ppbIncomplete,missing_group:T.ppbIncomplete,
    ambiguous_sculpt:T.ppbBadRules,invalid_control:T.ppbBadRules,duplicate_npc:T.ppbBadRules,
    invalid_npc_line:T.ppbBadRules,invalid_group:T.ppbBadRules,duplicate_key:T.ppbBadRules,
    different_skeleton:T.ppbUnmatched,layout_only:T.ppbBadSlot,child_family:T.ppbBadSlot,padding:T.ppbBadSlot
  };
  return Object.hasOwn(errors,key)?errors[key]:String(key);
}
