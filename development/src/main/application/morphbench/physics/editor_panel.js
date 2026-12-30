"use strict";
// Controls only: all edits enter App.invoke and the numeric facade.
function fsmpBindingNote(bindings, preview, currentMesh) {
  const lines=[];
  if (bindings === null) lines.push(T.edFsmpUnknown);
  else if (!bindings.length) lines.push(T.edFsmpAbsent);
  else lines.push(T.edFsmpDeclared, ...bindings.map(path=>path.trim() ? path : T.edFsmpEmptyLink));
  if (preview?.kind === "fsmp") {
    const name = preview.sourceName;
    if (!name) lines.push(T.edFsmpPreviewUnnamed);
    else if (bindings?.length) {
      const match = bindings.some(path => path.split(/[\\/]/).pop().toLowerCase() === name.toLowerCase());
      lines.push(say(match ? T.edFsmpPreviewSameName : T.edFsmpPreviewOtherName, {name}));
    } else lines.push(say(T.edFsmpPreviewOpened, {name}));
    if (currentMesh && preview.sourceMesh && currentMesh.id !== preview.sourceMesh.id)
      lines.push(say(T.edFsmpPreviousModel, {model:preview.sourceMesh.name}));
  } else if (bindings?.length) {
    lines.push(T.edFsmpPreviewMissing);
  }
  return lines.join("\n");
}

const layerNames={havok:"Havok",cbpc:"CBPC",fsmp:"FSMP"};
const layerColours={cbpc:"#ff92cc",fsmp:"#6ee4b1"};
const setupColour="#ffbf62";

function fsmpSetupNote(result,group) {
  const info=result?.fsmp_reference;
  if(!info||info.state==="absent")return T.edHkxAbsent;
  if(info.state!=="ready")return T.edHkxInvalid;
  const lines=[say(T.edHkxSource,{file:info.file,matched:info.matched,bones:info.bones})];
  const joints=result.records.filter(row=>row.type==="limits"&&(!group||row.group===group));
  const resolved=joints.filter(row=>row.setup_on_nif);
  if(joints.length)lines.push(say(T.edHkxCount,{ready:resolved.length,total:joints.length}));
  const mounted=joints.filter(row=>row.attachment_setup);
  if(mounted.length) {
    const max=Math.max(...mounted.map(row=>row.attachment_setup.setup_on_nif.shift_gu));
    lines.push(say(T.edHkxAttached,{count:mounted.length,shift:max.toFixed(5)}));
  }
  if(resolved.length) {
    const largest=resolved.reduce((a,b)=>a.setup_on_nif.shift_gu>=b.setup_on_nif.shift_gu?a:b);
    const {side,shift_gu,turn_deg}=largest.setup_on_nif;
    lines.push(say(T.edHkxDelta,{body:largest["body_"+side],side:side.toUpperCase(),
      shift:shift_gu.toFixed(5),turn:turn_deg.toFixed(4)}));
  }
  if(resolved.length||mounted.length)lines.push(T.edHkxScope);
  return lines.join("\n");
}

class EditorPanel {
  constructor(app,root) {
    this.app=app;this.bench=app.bench;this.root=root;this.fieldSignature="";
    this.makeLayers();this.makeMorphs();this.makeColliders();this.makePPB();this.makePhysics();
    const svgTemplate=document.createElement("template");svgTemplate.innerHTML="<svg></svg>";
    this.overlay=svgTemplate.content.firstElementChild;
    this.svgNamespace=this.overlay.namespaceURI;
    this.overlay.id="editor-overlay";this.overlay.setAttribute("aria-hidden","true");
    Object.assign(this.overlay.style,{position:"absolute",inset:"0",width:"100%",height:"100%",pointerEvents:"none",overflow:"hidden"});
    app.canvas.parentElement.appendChild(this.overlay);
  }
  section(mode,tab,title) {
    const section=el("section",{"data-mode":mode,"data-tab":tab,class:"editor-section"},[el("h2",{text:title})]);
    this.root.insertBefore(section,this.root.querySelector(".session-section"));return section;
  }
  button(text,callback) {return el("button",{type:"button",text,on:{click:callback}});}
  fail(error) {this.app.panel.error.textContent=String(error.message||error);}
  download(name,text,type="application/json") {
    const url=URL.createObjectURL(new Blob([text],{type})),link=el("a",{href:url,download:name});
    document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  makeMorphs() {
    if(!this.bench._payload.morphSource)return;
    const section=this.section("morphs","sliders",T.edMorphPreset);
    const upload=el("input",{type:"file",accept:".json","aria-label":T.edMorphOpen,on:{change:async()=>{
      try {
        const file=upload.files[0];if(!file)return;
        if(file.size>this.bench.settings.workspaceRequestLimit)throw Error(T.edInvalid);
        const recipe=placementParseJSON(await file.text());
        if(recipe?.format!=="morphbench-workspace"||recipe.version!==1||!Array.isArray(recipe.actions)||
          recipe.actions.length!==1||recipe.actions[0]?.method!=="morph_restore")throw Error(T.edInvalid);
        this.app.invoke("workspace_replay",recipe.actions);
      }catch(error){this.fail(error);}
      finally {upload.value="";}
    }}});
    section.appendChild(el("div",{class:"row editor-actions"},[
      this.button(T.edMorphSave,()=>this.download("morphbench-morphs.json",JSON.stringify(this.bench.morph_recipe(),null,2))),
      el("label",{class:"slot-field"},[T.edMorphOpen,upload])
    ]));
  }
  selected(state=this.bench.collider_edit_state()) {const sel=state.selected;return sel?state.capsules.find((c)=>c.bone===sel.bone&&c.index===sel.index):null;}
  makeColliders() {
    const section=this.section("colliders","edit",T.edCollider);
    this.capsuleSelect=el("select",{"aria-label":T.edChoose,on:{change:()=>{
      const cap=this.bench.collider_edit_state().capsules[Number(this.capsuleSelect.value)];if(this.capsuleSelect.value!==""&&cap)this.app.invoke("collider_select",cap.bone,cap.index);
    }}});section.appendChild(this.capsuleSelect);
    section.appendChild(el("p",{class:"muted",text:T.edFrame}));
    this.ppbEditStatus=el("p",{class:"ppb-binding",hidden:true});section.appendChild(this.ppbEditStatus);
    this.capsuleFields={};
    for(const [key,label] of [["p1",T.edP1],["p2",T.edP2],["radius",T.edRadius]]) {
      const count=key==="radius"?1:3,fields=[];
      const row=el("div",{class:"row"},[el("span",{text:label,class:"editor-field-label"})]);
      for(let i=0;i<count;i++) {const input=el("input",{type:"number",step:String(this.bench.settings.editorStep),class:"short","aria-label":label+(count>1?" XYZ"[i+1]:"")});if(key==="radius") input.min="0";fields.push(input);row.appendChild(input);}
      this.capsuleFields[key]=fields;section.appendChild(row);
    }
    this.commitCapsule=()=>{
      const cap=this.selected();if(!cap?.editable)return true;
      const changes={};for(const key of ["p1","p2","radius"]) {
        const values=this.capsuleFields[key].map((field)=>field.value.trim()===""?NaN:Number(field.value));
        if(key==="radius") {if(values[0]!==cap.radius)changes.radius=values[0];}
        else if(values.some((value,index)=>value!==cap[key][index]))changes[key]=values;
      }
      return !Object.keys(changes).length||!!this.app.invoke("collider_set",cap.bone,cap.index,changes);
    };
    this.apply=this.button(T.edApply,this.commitCapsule);
    this.duplicate=this.button(T.edAdd,()=>{const cap=this.selected();if(cap)this.app.invoke("collider_add",cap.bone,cap.p1,cap.p2,cap.radius);});
    this.remove=this.button(T.edRemove,()=>{const cap=this.selected();if(cap)this.app.invoke("collider_remove",cap.bone,cap.index);});
    section.appendChild(el("div",{class:"row editor-actions"},[this.apply,this.duplicate,this.remove]));
    section.appendChild(this.button(T.edReset,()=>this.app.invoke("collider_reset")));
    section.appendChild(el("p",{class:"muted",text:T.edDrag}));
    this.colliderNote=el("p",{class:"muted"});section.appendChild(this.colliderNote);
  }
  makeLayers() {
    const strip=el("div",{class:"physics-strip","data-mode":"colliders physics"});
    const row=el("div",{class:"layer-row",role:"group","aria-label":T.edLayers});
    this.layerBoxes={};
    for(const kind of PHYSICS_TABS) {
      const box=el("input",{type:"checkbox","data-layer":kind,on:{change:()=>this.app.invoke("physics_visible",kind,box.checked)}});
      const colour=kind==="havok"?"rgb("+this.bench.settings.colliderColour.join(",")+")":layerColours[kind];
      this.layerBoxes[kind]=box;
      row.appendChild(el("label",{style:"--layer:"+colour},[box,layerNames[kind]]));
    }
    strip.appendChild(row);
    this.recipeUpload=el("input",{type:"file",hidden:"",accept:".json","aria-label":T.edImportRecipe,on:{change:()=>this.importRecipe()}});
    strip.appendChild(el("div",{class:"session-buttons"},[
      this.button(T.edOpenSet,()=>this.recipeUpload.click()),this.recipeUpload,
      this.button(T.edSaveSet,()=>this.exportPhysics(true))]));
    this.pages=el("div",{class:"physics-pages"});
    strip.appendChild(this.pages);
    this.root.insertBefore(strip,this.root.querySelector(".inspector-heading").nextSibling);
  }
  refreshLayers() {
    const state=this.bench.workspace_state(),layers=this.bench.physics_layers();
    for(const [kind,box] of Object.entries(this.layerBoxes)) {
      box.checked=layers[kind];
      box.disabled=kind==="havok"&&!this.bench.has_skeleton();
      if(box.disabled)box.checked=false;
      box.parentElement.title=box.disabled?T.edNoCapsules:T.edLayers;
    }
    if(!["physics","colliders"].includes(state.mode))return;
    const page=state.mode==="colliders"?"havok":this.bench.physics_kind();
    if(this.page!==page) {
      this.root.scrollTop=0;this.page=page;this.pages.textContent="";
      const labels={edit:T.wsEdit,display:T.wsDisplay,configuration:T.wsConfiguration,ranges:T.wsRanges};
      for(const tab of state.tabs) {
        const button=this.button(labels[tab],()=>this.app.invoke("workspace_tab",tab));
        button.dataset.page=tab;this.pages.appendChild(button);
      }
    }
    for(const b of this.pages.children)b.setAttribute("aria-pressed",String(b.dataset.page===state.tab));
  }
  hasDraft() {
    return this.rawDirty||this.ppbRawDirty||this.drafts.size>0;
  }
  async importRecipe() {
    try {
      const file=this.recipeUpload.files[0];if(!file)return;
      if(file.size>this.bench.settings.workspaceRequestLimit)throw Error(T.edInvalid);
      const recipe=placementParseJSON(await file.text());
      if(recipe?.format!=="morphbench-workspace"||recipe.version!==1||!Array.isArray(recipe.actions))throw Error(T.edInvalid);
      const geometry=recipe.actions.some(({method})=>String(method).startsWith("collider_")||
        ["ppb_to_collider","ppb_from_collider","ppb_link"].includes(method));
      const source=this.bench._payload.source;
      if(geometry&&recipe.source!==source&&(!source||!recipe.source||
          Object.keys(recipe.source).length!==Object.keys(source).length||
          Object.keys(source).some(key=>source[key]!==recipe.source[key])))throw Error(T.edStale);
      if(this.hasDraft())throw Error(T.edApplyBeforeExport);
      this.app.invoke("workspace_replay",recipe.actions,recipe.physicsView);
    }catch(error){this.fail(error);}
    finally{this.recipeUpload.value="";}
  }
  async exportSkeleton(filename="morphbench-skeleton.nif") {
    try {
      if(!this.bench.server)throw Error(T.edNoServerExport);
      if(this.bench.workspace_state().mode==="colliders"&&!this.commitCapsule())return;
      const response=await fetch("/api/workspace/skeleton",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(this.bench.workspace_recipe())});
      if(!response.ok){const problem=await response.json();throw Error(problem.error);}
      this.download(filename,await response.arrayBuffer(),"application/octet-stream");
    }catch(error){this.fail(error);}
  }
  makePPB() {
    // One geometry editor; format-specific controls are source/save adapters.
    const section=this.section("colliders","edit",T.edSourceSave);
    this.sourceStatus=el("p",{class:"editor-source-status"});section.appendChild(this.sourceStatus);
    this.ppbExport=this.button(T.edPpbExport,()=>{
      if(this.ppbRawDirty){this.fail(Error(T.edApplyBeforeExport));return;}
      if(this.commitCapsule()&&this.bench.ppb_state().document)this.download("PPB_tuning.morphbench.txt",this.bench.ppb_export(),"text/plain;charset=utf-8");
    });
    section.appendChild(el("div",{class:"row editor-actions"},[
      this.button(T.edSkeleton,()=>this.exportSkeleton()),this.ppbExport]));
    if(this.bench.server&&this.bench._payload.source?.sha256)this.nodes=new SkeletonPanel(this,section);
    this.ppbSettings=el("details",{class:"collider-source-settings"},[el("summary",{text:T.edPpbLoad})]);
    section.appendChild(this.ppbSettings);
    const source=this.ppbSettings;
    this.ppbUpload=el("input",{type:"file",accept:".txt","aria-label":T.edPpbLoad,on:{change:()=>this.importPPB()}});
    source.appendChild(el("label",{class:"slot-field"},[T.edPpbLoad,this.ppbUpload]));
    source.appendChild(el("p",{class:"muted",text:T.edPpbEmpty}));
    this.ppbControls=el("div");source.appendChild(this.ppbControls);
    this.ppbGroup=el("select",{"aria-label":T.edPpbGroup,on:{change:()=>this.refreshPPB()}});
    this.ppbControls.appendChild(el("label",{class:"slot-field"},[T.edPpbGroup,this.ppbGroup]));
    this.ppbTarget=el("p",{class:"muted"});this.ppbControls.appendChild(this.ppbTarget);
    this.ppbLink=this.button(T.edPpbLink,()=>{const cap=this.selected();if(cap)this.app.invoke("ppb_link",this.ppbGroup.value,cap.bone,cap.index);});
    this.ppbUnlink=this.button(T.edPpbUnlink,()=>this.app.invoke("ppb_unlink"));
    this.ppbControls.appendChild(el("div",{class:"row editor-actions"},[this.ppbLink,this.ppbUnlink]));
    this.ppbLinkStatus=el("p",{class:"ppb-binding",hidden:true});this.ppbControls.appendChild(this.ppbLinkStatus);
    this.ppbControls.appendChild(el("p",{class:"muted",text:T.edPpbScope}));
    const advanced=el("details",{class:"collider-source-advanced"},[el("summary",{text:T.edPpbAdvanced}),
      el("p",{class:"muted",text:T.edPpbLinkHelp})]);this.ppbControls.appendChild(advanced);
    this.ppbFields=el("div",{class:"physics-fields"});advanced.appendChild(this.ppbFields);
    const transfer=(method)=>{const cap=this.selected();if(cap)this.app.invoke(method,this.ppbGroup.value,cap.bone,cap.index);};
    this.ppbTo=this.button(T.edPpbTo,()=>transfer("ppb_to_collider"));
    this.ppbFrom=this.button(T.edPpbFrom,()=>transfer("ppb_from_collider"));
    advanced.appendChild(el("div",{class:"row editor-actions"},[this.ppbTo,this.ppbFrom]));
    this.ppbNote=el("p",{class:"muted",style:"white-space:pre-line"});this.ppbControls.appendChild(this.ppbNote);
    this.ppbSource=el("textarea",{rows:"8","aria-label":T.edPpbSource,spellcheck:"false",style:"width:100%",on:{input:()=>{this.ppbRawDirty=true;}}});
    advanced.appendChild(el("details",null,[el("summary",{text:T.edPpbSource}),this.ppbSource,this.button(T.edApplySource,()=>this.parsePPB(this.ppbSource.value)),
      this.button(T.edRevertText,()=>{this.ppbRawDirty=false;this.refreshPPB();})]));
    if(this.bench.server)this.ppb3=new PpbPanel(this,section);
  }
  async importPPB() {
    try {
      const file=this.ppbUpload.files[0];if(!file)return;
      if(file.size>this.bench.settings.physicsMaxChars*4)throw Error(T.edInvalid);
      const text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
      await this.parsePPB(text);
    }catch(error){this.fail(error);}
  }
  async parsePPB(text) {
    try {
      const document=await this._importDocument("ppb",text);
      this.ppbRawDirty=false;this.ppbFieldSignature="";this.app.invoke("ppb_replace",document);
      this.ppbSettings.open=true;
    }catch(error){this.fail(error);}
  }
  async _importDocument(kind,text,sourceName) {
    if(!this.bench.server)throw Error(T.edServer);
    const response=await fetch("/api/physics/import",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({kind,text,sourceName})});
    const parsed=await response.json();if(!response.ok)throw Error(parsed.error);
    return parsed.document;
  }
  refreshPPB() {
    const state=this.bench.ppb_state(),capsules=state.capsules||[],signature=JSON.stringify(capsules.map((cap)=>[cap.id,cap.slot,cap.index]));
    if(this.ppbGroup.dataset.signature!==signature) {
      this.ppbGroup.textContent="";this.ppbGroup.appendChild(el("option",{value:"",text:T.edPpbGroup}));
      for(const cap of capsules)this.ppbGroup.appendChild(el("option",{value:cap.id,text:cap.slot+(cap.index?" · C"+cap.index:" · 0")}));
      this.ppbGroup.dataset.signature=signature;
    }
    const binding=state.binding,selected=this.selected(),target=binding||selected;
    if(binding)this.ppbGroup.value=binding.capsule;
    this.ppbGroup.disabled=!!binding;
    this.ppbTarget.textContent=target?say(T.edPpbTarget,{bone:target.bone,index:target.index}):T.edPpbChooseTarget;
    this.ppbControls.hidden=!state.document;this.ppbExport.hidden=!state.document;
    this.sourceStatus.textContent=state.document?(binding?T.edSourceLinked:T.edSourceLoaded):T.edSourceNif;
    const cap=capsules.find((item)=>item.id===this.ppbGroup.value),fields=(state.fields||[]).filter((field)=>cap&&field.group===cap.id),fieldSignature=JSON.stringify(fields.map((field)=>[field.id,field.label]));
    if(this.ppbFieldSignature!==fieldSignature) {
      this.ppbFieldSignature=fieldSignature;this.ppbFields.textContent="";this.ppbInputs=new Map();
      for(const field of fields) {
        const input=el("input",{type:"number",step:"any","aria-label":field.label+" · PPB · "+field.id,on:{change:()=>this.app.invoke("ppb_set",field.id,input.value.trim()===""?NaN:Number(input.value))}});
        input.disabled=field.editable===false;this.ppbInputs.set(field.id,input);
        this.ppbFields.appendChild(el("label",{class:"physics-field"},[el("span",{text:field.label,title:field.id}),input]));
      }
    }
    for(const field of fields){const input=this.ppbInputs.get(field.id);if(input!==document.activeElement)input.value=String(field.value);}
    this.ppbTo.disabled=!cap||!cap.transfer_supported||!selected||!selected.editable;
    this.ppbFrom.disabled=!cap||!cap.transfer_supported||!selected;
    this.ppbLink.disabled=!!binding||!cap||!cap.transfer_supported||!selected||!selected.editable;
    this.ppbUnlink.disabled=!binding;
    this.ppbLink.hidden=!!binding;this.ppbUnlink.hidden=!binding;
    if(binding) {
      const record=capsules.find((item)=>item.id===binding.capsule);
      const text=say(T.edPpbLinked,{record:record?record.slot+(record.index?" · C"+record.index:" · 0"):binding.capsule,bone:binding.bone,index:binding.index});
      this.ppbLinkStatus.textContent=this.ppbEditStatus.textContent=text;
    }
    this.ppbLinkStatus.hidden=!binding;
    this.ppbEditStatus.hidden=!binding||!selected||selected.bone!==binding.bone||selected.index!==binding.index;
    if(binding){this.ppbTo.disabled=true;this.ppbFrom.disabled=true;}
    this.ppbNote.textContent=state.document?Array.from(new Set((state.warnings||[]).filter((warning)=>!warning.group||(cap&&warning.group===cap.id)).map((warning)=>warning.message||warning.code))).join("\n"):T.edPpbEmpty;
    if(!this.ppbRawDirty)this.ppbSource.value=state.document?this.bench.ppb_export():"";
  }
  makePhysics() {
    this.root.insertBefore(el("p",{"data-mode":"physics",class:"warn",text:T.edNominal}),
      this.root.querySelector(".session-section"));
    this.fsmpBindingNote=el("p",{"data-mode":"physics",class:"muted fsmp-binding-note","aria-live":"polite"});
    this.root.insertBefore(this.fsmpBindingNote,this.root.querySelector(".session-section"));
    this.showSetup=el("input",{type:"checkbox",on:{change:()=>this.app.draw()}});
    this.showSetup.checked=true;
    this.setupNote=el("div",{class:"muted fsmp-binding-note","aria-live":"polite"});
    this.setupLabel=el("label",{style:"color:"+setupColour},[this.showSetup,el("span",{text:T.edHkxKey})]);
    this.setupBox=el("div",{class:"fsmp-reference"},[this.setupLabel,this.setupNote]);
    this.root.insertBefore(el("div",{"data-mode":"physics"},[this.setupBox]),this.root.querySelector(".session-section"));
    const section=this.section("physics","configuration",T.edPhysics);
    this.drafts=new Map();
    this.configUpload=el("input",{type:"file",accept:".xml,.txt","aria-label":T.edImport,on:{change:()=>this.importPhysics()}});
    this.openConfig=this.button(T.edImport,()=>this.configUpload.click());
    this.saveConfig=this.button(T.edExport,()=>this.exportPhysics());
    this.configUpload.hidden=true;
    section.appendChild(el("div",{class:"session-buttons"},[this.configUpload,this.openConfig,this.saveConfig]));
    this.physicsNote=el("p",{class:"muted",text:T.edNoConfig});section.appendChild(this.physicsNote);
    this.groups=el("select",{"aria-label":T.edGroup,on:{change:()=>{this.fieldSignature="";this.refreshPhysics();this.app.draw();}}});
    this.filter=el("input",{type:"text",placeholder:T.edFilter,on:{input:()=>{this.fieldSignature="";this.refreshPhysics();}}});
    section.appendChild(el("div",{class:"row editor-actions"},[this.groups,this.filter]));
    this.fields=el("div",{class:"physics-fields"});section.appendChild(this.fields);
    this.rawDirty=false;
    this.source=el("textarea",{rows:"8","aria-label":T.edSource,spellcheck:"false",style:"width:100%",on:{input:()=>{this.rawDirty=true;}}});
    section.appendChild(el("details",null,[el("summary",{text:T.edSource}),this.source,
      this.button(T.edApplySource,()=>this.applySource()),
      this.button(T.edRevertText,()=>{this.rawDirty=false;this.refreshPhysics();})]));
    const ranges=this.section("physics","ranges",T.edRanges);
    const applyWeight=()=>{
      const value=this.contactWeight.value.trim();
      this.app.invoke("physics_weight",value===""?NaN:Number(value));
      this.contactWeight.value=String(this.bench.physics_state().previewWeight);
    };
    this.contactWeight=el("input",{type:"number",min:"0",max:"100",step:"any",value:"0","aria-label":T.edContactWeight,on:{change:applyWeight}});
    this.contactControls=el("div",{hidden:""},[
      el("label",{class:"physics-field"},[el("span",{text:T.edContactWeight}),this.contactWeight]),
      el("p",{class:"muted",text:T.edContactHelp})]);
    ranges.appendChild(this.contactControls);
    this.rangeNotes=el("div",{class:"muted"});ranges.appendChild(this.rangeNotes);
    this.rangeValues=el("pre");ranges.appendChild(this.rangeValues);
  }
  async importPhysics() {
    try {
      const file=this.configUpload.files[0];if(!file)return;
      if(file.size>this.bench.settings.physicsMaxChars*4)throw Error(T.edInvalid);
      let text;
      if(file.arrayBuffer)text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());else text=await file.text();
      const name=file.name.toLowerCase();
      const kind=name.endsWith(".xml")?"fsmp":name.endsWith(".txt")?"cbpc":this.bench.physics_kind();
      const document=await this._importDocument(kind,text,file.name);
      if(this.drafts?.has(kind)||this.rawDirty&&this.displayKind===kind)throw Error(T.edApplyBeforeExport);
      if(!this.app.invoke("physics_replace",document))return;
      this.app.invoke("workspace_mode","physics",kind);
      this.fieldSignature="";this.refresh();
    }catch(error){this.fail(error);}
    finally{this.configUpload.value="";}
  }
  exportPhysics(session=false) {
    if(this.rawDirty) {this.fail(Error(T.edApplyBeforeExport));return;}
    if(session) {
      if(this.hasDraft()){this.fail(Error(T.edApplyBeforeExport));return;}
      if(this.bench.workspace_state().mode==="colliders"&&!this.commitCapsule())return;
      const recipe=this.bench.workspace_recipe();
      const text=JSON.stringify(recipe);
      if(new TextEncoder().encode(text).length>this.bench.settings.workspaceRequestLimit){this.fail(Error(T.edTooLarge));return;}
      this.download("morphbench-workspace.json",text);return;
    }
    const config=this.bench.physics_state().document;
    if(!config)return;
    const extension=config.kind==="fsmp"?".xml":".txt";
    const name=config.sourceName?.toLowerCase().endsWith(extension)?config.sourceName:"morphbench-physics"+extension;
    this.download(name,this.bench.physics_export(),"text/plain;charset=utf-8");
  }
  async applySource() {
    try {
      // A textarea normalizes CRLF/CR to LF even before the user types. Retain the
      // authoritative export until an actual source edit establishes a new baseline.
      const text=this.rawDirty?this.source.value:this.bench.physics_export();
      const prior=this.bench.physics_state().document,kind=this.bench.physics_kind();
      const document=await this._importDocument(kind,text,prior?.kind===kind?prior.sourceName:undefined);
      if(kind==="fsmp"&&prior?.kind===kind) {
        document.sourceMesh=prior.sourceMesh??null;
        if(prior.sourceMeshSha256)document.sourceMeshSha256=prior.sourceMeshSha256;
      }
      if(kind!==this.bench.physics_kind()||this.rawDirty&&this.source.value!==text)throw Error(T.edInvalid);
      if(this.app.invoke("physics_replace",document)){this.rawDirty=false;this.refreshPhysics();}
    }catch(error){this.fail(error);}
  }
  refreshPhysics() {
    const state=this.bench.physics_state(),config=state.document,fields=state.fields||[];
    const kind=this.bench.physics_kind();
    if(this.displayKind!==kind) {
      if(this.rawDirty)this.drafts.set(this.displayKind,this.source.value);
      this.displayKind=kind;
      this.rawDirty=this.drafts.has(kind);this.source.value=this.drafts.get(kind)??"";this.drafts.delete(kind);
      this.filter.value="";this.groups.dataset.signature="";this.groups.textContent="";
      this.fieldSignature="";this.fields.textContent="";
    }
    const ext=kind==="cbpc"?".txt":".xml";
    this.configUpload.accept=ext;
    this.saveConfig.disabled=!config;
    const format=ext.slice(1).toUpperCase();
    this.openConfig.textContent=say(T.edOpenFormat,{format});
    this.saveConfig.textContent=say(T.edExport,{format});
    this.groups.disabled=this.filter.disabled=!config;
    const note=kind==="fsmp"&&this.bench.summary?.nif ? fsmpBindingNote(state.nifFsmpBindings,config,state.nifIdentity) : "";
    if(this.fsmpBindingNote.textContent!==note)this.fsmpBindingNote.textContent=note;
    if(this.setupBox)this.setupBox.hidden=kind!=="fsmp"||!config;
    this.contactControls.hidden=kind!=="cbpc";
    if(this.contactWeight!==document.activeElement)this.contactWeight.value=String(state.previewWeight);
    if(!config) {
      this.physicsNote.textContent=kind==="cbpc"?T.edOpenCbpc:T.edOpenFsmp;
      if(!this.rawDirty)this.source.value="";
      this.groups.textContent="";this.groups.dataset.signature="";this.fieldSignature="";
      this.fields.textContent=this.rangeValues.textContent=this.rangeNotes.textContent="";
      return;
    }
    this.physicsNote.textContent=(config.sourceName?config.sourceName+" · ":"")+say(T.edChanged,{count:fields.filter((field)=>field.changed).length});
    const groups=state.groups||config.groups||[],signature=JSON.stringify(groups.map((group)=>[group.id,group.label]));
    if(this.groups.dataset.signature!==signature) {
      this.groups.textContent="";this.groups.appendChild(el("option",{value:"",text:T.edFields}));
      for(const group of groups)this.groups.appendChild(el("option",{value:group.id,text:group.label}));
      this.groups.dataset.signature=signature;
    }
    const groupNames=new Map(groups.map((group)=>[group.id,group.label]));
    const filter=this.filter.value.toLowerCase(),wanted=fields.filter((field)=>(!this.groups.value||field.group===this.groups.value)&&(!filter||((field.label||"")+" "+(groupNames.get(field.group)||field.group||"")).toLowerCase().includes(filter)));
    const fieldSignature=JSON.stringify(wanted.map((field)=>[field.id,field.label,field.group,field.editable,field.minimum,groupNames.get(field.group)]));
    if(fieldSignature!==this.fieldSignature) {
      this.fieldSignature=fieldSignature;this.fields.textContent="";this.physicsInputs=new Map();
      let previous;
      for(const field of wanted) {
        if(previous!==field.group&&groupNames.has(field.group)) {
          previous=field.group;
          this.fields.appendChild(el("h3",{text:groupNames.get(field.group)}));
        }
        const apply=event=>{
          const value=input.value.trim()===""?NaN:Number(input.value);
          const applied=this.app.invoke("physics_set",field.id,value);
          // An invalid intermediate input can still become a number while typing.
          if(!applied&&event.type==="change"){
            const current=this.bench.physics_state().fields.find(f=>f.id===field.id);
            if(current)input.value=String(current.value);
          }
        };
        const input=el("input",{type:"number",step:"any",value:String(field.value),"aria-label":field.label+" · "+field.id,on:{input:apply,change:apply}});
        input.disabled=field.editable===false;
        if(field.minimum!==undefined)input.min=String(field.minimum);
        this.physicsInputs.set(field.id,input);
        this.fields.appendChild(el("label",{class:"physics-field"},[el("span",{text:field.label,title:field.id}),input]));
      }
    }
    for(const field of wanted) {const input=this.physicsInputs.get(field.id);if(input!==document.activeElement)input.value=String(field.value);}
    if(!this.rawDirty)this.source.value=this.bench.physics_export();
    const result=this.preview(kind);
    const records=result.records||[];
    if(this.setupBox&&kind==="fsmp") {
      const group=this.bench.workspace_state().tab==="configuration"?this.groups.value:"";
      this.setupLabel.hidden=!records.some(row=>row.setup_on_nif&&(!group||row.group===group));
      this.setupNote.textContent=fsmpSetupNote(result,group);
      this.setupNote.title=result.fsmp_reference?.sha256||"";
    }
    const warnings=[...(state.warnings||[]),...(result.warnings||[])];
    const notes=new Set(warnings.map((warning)=>warning.message||warning.code||String(warning)));
    if(records.some((record)=>record.declared_linear_equilibrium!==undefined))notes.add(T.edLinearEquilibrium);
    this.rangeNotes.textContent=[...notes].join("\n");
    if(notes.size)this.physicsNote.textContent+=" · "+say(T.edWarnings,{count:notes.size});
    // Configuration's group selector is hidden on Ranges; it must not hide that tab's data.
    this.rangeValues.textContent=JSON.stringify(records,null,2);
  }
  refresh(method) {
    this.refreshLayers();
    if(method==="physics_visible")return;
    const mode=this.bench.workspace_state().mode;
    if(mode==="physics")this.refreshPhysics();
    if(mode!=="colliders")return;
    const state=this.bench.collider_edit_state(),selected=state.selected;
    const signature=state.capsules.map((cap)=>cap.bone+":"+cap.index+":"+cap.editable).join("|");
    if(this.capsuleSelect.dataset.signature!==signature) {
      this.capsuleSelect.textContent="";this.capsuleSelect.appendChild(el("option",{value:"",text:T.edChoose}));
      state.capsules.forEach((cap,index)=>this.capsuleSelect.appendChild(el("option",{value:String(index),text:cap.bone+" · "+cap.index+(cap.editable?"":" · "+T.edReadonly)})));
      this.capsuleSelect.dataset.signature=signature;
    }
    const index=selected?state.capsules.findIndex((cap)=>cap.bone===selected.bone&&cap.index===selected.index):-1;
    this.capsuleSelect.value=index<0?"":String(index);
    const cap=index>=0?state.capsules[index]:null;
    for(const [key,fields] of Object.entries(this.capsuleFields))fields.forEach((field,i)=>{field.disabled=!cap||!cap.editable;if(field!==document.activeElement)field.value=cap?String(key==="radius"?cap.radius:cap[key][i]):"";});
    this.apply.disabled=!cap||!cap.editable;
    this.duplicate.disabled=this.remove.disabled=this.apply.disabled||cap.fixedTopology;
    const notes=[];
    if(!state.capsules.length)notes.push(T.edNoCapsules);
    if(cap?.sourceRadii) {
      const values=cap.sourceRadii.map(r=>r==null?"?":Number(r.toPrecision(7))).join(" / ");
      notes.push(T.edRadii+" "+values,cap.normalizesRadii?T.edRadiiChanged:T.edRadiiKeep);
    }
    if(cap?.editable && cap.fixedTopology)notes.push(T.edFixedTopology);
    if(cap && !Object.hasOwn(state.bodyMatrices,cap.bone))notes.push(T.edMissingFrame);
    this.colliderNote.textContent=notes.join("\n");
    this.refreshPPB();
    this.ppb3?.refresh();
  }
  projection() {
    const canvas=this.app.canvas,{width,height}=canvas.getBoundingClientRect();
    const scale=this.app.scale/(window.devicePixelRatio||1);
    // The WebGL buffer is rounded to whole pixels separately on each axis.
    return {centre:this.bench.framing()[0],basis:this.bench.view.basis(),width,height,
      scale:canvas.width?this.app.scale*width/canvas.width:scale,
      scaleY:canvas.height?this.app.scale*height/canvas.height:scale};
  }
  project(point,projection=this.projection()) {
    const {centre,basis,scale,scaleY=scale,width,height}=projection;
    const delta=point.map((x,i)=>x-centre[i]);return [width/2+dot(delta,basis.right)*scale,height/2-dot(delta,basis.up)*scaleY];
  }
  pick(event) {
    if(!this.bench.view.colliders)return null;
    const rect=this.app.canvas.getBoundingClientRect(),at=[event.clientX-rect.left,event.clientY-rect.top],state=this.bench.collider_edit_state();
    const basis=this.bench.view.basis(),scale=this.app.scale/(window.devicePixelRatio||1),tolerance=this.bench.settings.editorPickPixels;
    const visible=new Set(this.bench.collider_mesh().map((chunk)=>chunk.bone));let best=null,rank=null;
    if(!visible.size)return null;
    const projection=this.projection();
    for(const cap of state.capsules.filter((item)=>item.editable)) {
      if(!visible.has(cap.bone)||!Object.hasOwn(state.bodyMatrices,cap.bone))continue;
      const matrix=state.bodyMatrices[cap.bone],a=editorPoint(matrix,cap.p1),b=editorPoint(matrix,cap.p2),pa=this.project(a,projection),pb=this.project(b,projection);
      const axis=pb.map((x,i)=>x-pa[i]),length=axis[0]*axis[0]+axis[1]*axis[1];
      const along=length?clamp(((at[0]-pa[0])*axis[0]+(at[1]-pa[1])*axis[1])/length,0,1):0;
      const distance=Math.hypot(at[0]-pa[0]-along*axis[0],at[1]-pa[1]-along*axis[1]);
      const bodyScale=Math.max(...[0,1,2].map((i)=>Math.hypot(matrix[0][i],matrix[1][i],matrix[2][i]))),radius=cap.radius*bodyScale*scale;
      const outside=Math.max(0,distance-radius);if(outside>tolerance)continue;
      // Projection picking covers the whole capsule. Where silhouettes overlap, prefer
      // the foreground body; an actual silhouette hit wins over the outside tolerance.
      const point=a.map((x,i)=>x+along*(b[i]-x));
      const depth=dot(point,basis.forward)-Math.sqrt(Math.max(0,radius*radius-distance*distance))/scale;
      const candidate=[outside>0?1:0,outside>0?outside:depth,depth];
      if(!rank||candidate[0]<rank[0]||(candidate[0]===rank[0]&&(candidate[1]<rank[1]||(candidate[1]===rank[1]&&candidate[2]<rank[2])))) {best=cap;rank=candidate;}
    }
    if(best)this.app.invoke("collider_select",best.bone,best.index);
    return best;
  }
  // Documents are copy-on-write and the rest frames live for one model. Orbiting
  // or hiding a layer must not rebuild the wire geometry of thousands of contacts.
  preview(kind) {
    const owner=editorOwner(this.bench),doc=owner.document(kind);
    const weight=kind==="cbpc"?owner.physicsWeight:0;
    this.previews??={};
    const prior=this.previews[kind];
    if(prior?.doc===doc&&prior.weight===weight)return prior.result;
    const result=doc.recipeSize()?this.bench.physics_envelopes(kind):{records:[],lines:[]};
    this.previews[kind]={doc,weight,result};
    return result;
  }
  drawLayer(kind,project,add) {
    const result=this.preview(kind),state=this.bench.workspace_state();
    if(!result.records.length)return;
    const group=state.mode==="physics"&&state.tab==="configuration"&&kind===this.bench.physics_kind()?this.groups.value:"";
    const wanted=new Set(),points=[],setup=[];
    for(const record of result.records) {
      if(group&&record.group!==group)continue;
      wanted.add(record.id);
      if(record.world_endpoints)points.push(...record.world_endpoints);
      const origin=record.world_origin??record.mesh_guide?.origin;
      if(origin)points.push(origin);
      if(kind==="fsmp"&&this.showSetup?.checked&&record.setup_on_nif&&record.world_origin) {
        const [x,y]=project(record.setup_on_nif.origin),[u,v]=project(record.world_origin);
        setup.push("M"+u+" "+v+"L"+x+" "+y+"m-6 0a6 6 0 1 0 12 0a6 6 0 1 0 -12 0");
      }
    }
    const colour=layerColours[kind];
    for(const [lines,guide] of [[result.lines,false],[result.mesh_lines,true]]) {
      if(!lines?.length)continue;
      const path=[];
      for(const line of lines) {
        if(!wanted.has(line.record))continue;
        const a=project(line.a),b=project(line.b);
        path.push("M"+a[0]+" "+a[1]+"L"+b[0]+" "+b[1]);
      }
      if(path.length)add("path",{"data-physics":kind,d:path.join(""),fill:"none",stroke:colour,
        "stroke-width":1.5,opacity:0.85,...(guide?{"stroke-dasharray":"4 3"}:{})});
    }
    if(points.length) {
      const path=points.map(point=>{
        const [x,y]=project(point);
        return kind==="cbpc"?"M"+x+" "+y+"h0":"M"+x+" "+y+"m-4 0h8m-4 -4v8";
      });
      add("path",{"data-points":kind,d:path.join(""),stroke:colour,fill:"none",
        "stroke-linecap":"round","stroke-width":kind==="cbpc"?5:2});
    }
    if(setup.length)add("path",{"data-setup":"hkx",d:setup.join(""),fill:"none",stroke:setupColour,"stroke-width":1.6});
  }
  drawOverlay() {
    this.overlay.textContent="";
    const mode=this.bench.workspace_state().mode,physics=["colliders","physics"].includes(mode);
    const guides=this.app?.addons?.guides;
    if(!physics&&!guides?.length)return;
    // One frame/mesh-bounds query per redraw, not twice for every contact segment.
    const add=(tag,attrs)=>{const element=document.createElementNS(this.svgNamespace,tag);for(const [key,value] of Object.entries(attrs))element.setAttribute(key,String(value));this.overlay.appendChild(element);};
    let projection;
    try{projection=this.projection();}catch(_){return;} // No visible model or skeleton.
    const project=point=>this.project(point,projection);
    // Project plugin-owned scene spheres with the same orthographic camera as the mesh.
    if(guides)for(const {index,center,radius} of guides){
      const [cx,cy]=project(center),rx=radius*projection.scale,ry=radius*(projection.scaleY??projection.scale);
      if([cx,cy,rx,ry].every(Number.isFinite))
        add("ellipse",{"data-plugin-guide":index,cx,cy,rx,ry,stroke:"#40e2ce","stroke-width":2,fill:"none"});
    }
    if(!physics)return;
    if(mode==="colliders")this.nodes?.draw(project,add);
    const layers=this.bench.physics_layers();
    for(const kind of PHYSICS_KINDS)if(layers[kind])this.drawLayer(kind,project,add);
    if(this.bench.view.colliders&&this.bench.has_skeleton()) {
      const state=this.bench.collider_edit_state(),cap=mode==="colliders"?this.selected(state):null;
      const colour="rgb("+this.bench.settings.colliderColour.join(",")+")";
      const visible=new Set(this.bench.collider_mesh().map(chunk=>chunk.bone));
      const marks=[];
      let endpoints;
      for(const item of state.capsules) {
        if(!visible.has(item.bone)||!Object.hasOwn(state.bodyMatrices,item.bone))continue;
        const pair=[item.p1,item.p2].map(point=>project(editorPoint(state.bodyMatrices[item.bone],point)));
        if(item===cap)endpoints=pair;
        else for(const [x,y] of pair)marks.push("M"+x+" "+y+"m-3 -3h6v6h-6Z");
      }
      const focus=mode==="colliders"&&this.ppb3?.root.open&&this.ppb3.plan&&this.ppb3.focus.checked;
      if(marks.length&&!focus)add("path",{"data-physics":"havok",d:marks.join(""),stroke:colour,fill:"none","stroke-width":1.5});
      if(mode==="colliders")this.ppb3?.draw(state,visible,project,projection,add);
      if(!endpoints)return;
      add("line",{x1:endpoints[0][0],y1:endpoints[0][1],x2:endpoints[1][0],y2:endpoints[1][1],stroke:colour,"stroke-width":2});
      for(const screen of endpoints)add("circle",{"data-points":"havok",cx:screen[0],cy:screen[1],r:6,fill:"none",stroke:colour,"stroke-width":2});
      if(cap.editable) {
        const centre=endpoints[0].map((x,i)=>(x+endpoints[1][i])/2),handle=document.createElementNS(this.svgNamespace,"circle");
        for(const [key,value] of Object.entries({cx:centre[0],cy:centre[1],r:this.bench.settings.editorPickPixels/2,fill:"#122725",stroke:colour,"stroke-width":2}))handle.setAttribute(key,String(value));
        Object.assign(handle.style,{pointerEvents:"all",cursor:"grab"});
        const title=document.createElementNS(this.svgNamespace,"title");title.textContent=T.edMove;handle.appendChild(title);
        handle.addEventListener("pointerdown",(event)=>this.app.startColliderDrag(event,cap));this.overlay.appendChild(handle);
        const arm=this.bench.settings.editorPickPixels/4;
        add("path",{d:`M ${centre[0]-arm} ${centre[1]} h ${2*arm} M ${centre[0]} ${centre[1]-arm} v ${2*arm}`,stroke:colour,"stroke-width":1.5});
      }
    }
  }
}
