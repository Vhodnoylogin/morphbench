"use strict";

// Build labelled native controls. The studio controller owns the edit state.
class FieldControls {
  constructor(studio) {
    this.studio=studio;
    this.ui=Object.create(null);
    this.labels=Object.create(null);
    const u=this.ui, cmd=(id,label,fn,cls)=>this.button(id,label,fn,cls);
    const source=cmd("source",T.fsSwitch,()=>this.sources.showModal());
    const left=el("div",{class:"fs-identity"},[
      el("b",{text:T.fsTitle}),this.ref("name",el("span")),this.ref("basis",el("small"))]);
    this.header=el("div",{class:"fs-top"},[left,source,
      this.group(cmd("undo",T.fsUndo,()=>studio.navigate(-1)),cmd("redo",T.fsRedo,()=>studio.navigate(1))),
      cmd("load",T.fsLoad,()=>u.file.click()),cmd("save",T.fsSave,()=>studio.save()),
      cmd("verify",T.fsVerify,()=>studio.files.show()),
      cmd("tri",T.fsTriCopy,()=>studio.saveTri(),"primary"),
      cmd("package",T.fsExport,()=>this.exporter.showModal(),"primary"),
      cmd("close","×",()=>this.dialog.close(),"fs-close")]);
    u.close.title=T.fsClose;
    u.close.setAttribute("aria-label",T.fsClose);
    this.ref("file",el("input",{type:"file",accept:".json,application/json",hidden:"",
      on:{change:()=>studio.importFile(u.file)}}));
    this.pair=el("div",{class:"fs-pair"});
    this.rail=this.makeRail();
    const tool=(id,label)=>cmd(id,label,()=>studio.tool(id));
    const bar=el("div",{class:"fs-bar"},[
      this.group(tool("orbit",T.fsOrbit),tool("paint",T.fsPaint),tool("erase",T.fsErase)),
      this.select("display",T.fsDisplay,{length:T.fsLength,change:T.fsChange,mask:T.fsMask,plain:T.fsPlain}),
      this.check("vectors",T.fsVectors,false),this.check("alerts",T.fsAlerts,true),
      this.group(cmd("focus",T.fsFocus,()=>studio.views.fit(true)),cmd("fit",T.fsFit,()=>studio.views.reset()))]);
    const info=el("div",{class:"fs-legend"},[
      this.ref("legend",el("span")),this.ref("gestures",el("span",{text:T.fsGestures}))]);
    const amount=el("div",{class:"fs-amount"},[
      this.select("weight",T.fsWeight,{}),el("label",{for:"fs-coeff",text:T.fsCoefficient}),
      ...[-1,0,1].map(x=>cmd("to"+x,x>0?"+1":String(x),()=>studio.coefficient(x))),
      this.input("coeff","range",{min:"-2",max:"2",step:".01",value:"1","aria-label":T.fsCoefficient}),
      this.input("value","number",{min:"-2",max:"2",step:".01",value:"1","aria-label":T.fsCoefficient})]);
    const metrics=el("div",{class:"fs-stats"},[
      ...[["changed",T.fsEdited],["peak",T.fsMax],["flips",T.fsFlips],["seams",T.fsJoinShift],
          ["cut",T.fsCut]].map(([k,label])=>el("div",{},[el("span",{text:label}),this.ref(k,el("b",{text:"—"}))]))]);
    this.stage=el("div",{class:"fs-stage"},[bar,this.pair,info,amount,metrics]);
    this.work=el("div",{class:"fs-work"},[this.rail,this.stage]);
    this.status=this.ref("status",el("div",{class:"fs-status",role:"status","aria-live":"polite"}));
    this.dialog=el("dialog",{class:"field-studio","aria-label":T.fsTitle},[
      this.header,this.work,this.status,u.file]);
    this.sources=this.makeSources();
    this.exporter=this.makeExport();
    this.verifier=this.makeVerifier();
    this.dialog.append(this.sources,this.exporter,this.verifier);
    document.body.append(this.dialog);
    this.dialog.addEventListener("keydown",e=>{
      e.stopPropagation();
      if(e.target.matches("input,textarea") || this.sources.open || this.exporter.open || this.verifier.open) return;
      if(e.ctrlKey||e.metaKey) {
        const key=e.key.toLowerCase();
        if(key==="z"||key==="y") {
          e.preventDefault();studio.navigate(key==="z"&&!e.shiftKey?-1:1);
        }
      }
    });
  }
  ref(id,node) {
    this.ui[id]=node;
    node.id="fs-"+id;
    return node;
  }
  button(id,text,fn,cls="") {
    return this.ref(id,el("button",{type:"button",text,class:cls,on:{click:fn}}));
  }
  input(id,type,attrs) { return this.ref(id,el("input",{type,...attrs})); }
  group(...contents) { return el("div",{class:"fs-group"},contents); }
  label(id,text,child,cls="") {
    const label=el("label",{class:"fs-control "+cls},[el("span",{text}),child]);
    this.labels[id]=label;
    return label;
  }
  select(id,text,entries) {
    const node=this.ref(id,el("select",{"aria-label":text}));
    node.append(...Object.entries(entries).map(([value,label])=>el("option",{text:label,value})));
    return this.label(id,text,node);
  }
  check(id,text,checked) {
    const input=this.input(id,"checkbox");
    input.checked=checked;
    return this.labels[id]=el("label",{class:"fs-check"},[input,text]);
  }
  number(id,text,value,step=.01,min=-1e4,max=1e4) {
    return this.label(id,text,this.input(id,"number",{step,min,max,value}),"fs-line");
  }
  xyz(id,text,value) {
    return this.label(id,text,this.input(id,"text",{value,spellcheck:"false"}));
  }
  makeRail() {
    const s=this.studio, u=this.ui;
    const section=(text,...body)=>el("div",{class:"fs-block"},[el("h3",{text}), ...body]);
    const fold=(text,...body)=>el("details",{class:"fs-block"},[el("summary",{text}),...body]);
    const fields=section(T.fsField,
      this.select("shape",T.fsShape,{}),this.ref("rows",el("small")),
      this.input("search","search",{placeholder:T.fsFind,"aria-label":T.fsFind}),
      this.select("morph",T.fsMorph,{}),
      this.select("precision",T.fsPrecision,{source:T.fsRaw,bodyslide:T.fsOSD,trip:T.fsTrip}),
      this.check("linked",T.fsLinked,false),
      this.ref("links",el("small")),this.check("combine",T.fsCombine,false));
    const operation=section(T.fsOperation,
      this.select("kind",T.fsTool,{gain:T.fsGain,smooth:T.fsSmooth,radial:T.fsRadial,mix:T.fsMix,split:T.fsSplit}),
      this.ref("hint",el("small")),this.number("amount",T.fsStrength,-.25),
      this.number("steps",T.fsSteps,2,1,1,64),this.select("other",T.fsOther,{}),
      this.check("new",T.fsNew,false),this.xyz("target",T.fsName,""),
      this.xyz("inside",T.fsInside,""),this.xyz("outside",T.fsOutside,""),
      this.group(this.button("apply",T.fsApply,()=>s.apply(),"primary"),
                 this.button("discard",T.fsDiscard,()=>s.discard())));
    const brush=section(T.fsMask,
      this.check("mirror",T.fsMirror,true),this.check("invert",T.fsInvert,false),
      this.select("protect",T.fsProtect,{joins:T.fsJoins,boundary:T.fsBoundary,none:T.fsNone}),
      this.number("fade",T.fsFade,0,.25,0,500),
      this.number("radius",T.fsRadius,6,.25,.01,500),this.number("feather",T.fsFeather,.7,.05,0,1),
      this.number("opacity",T.fsOpacity,1,.05,0,1),
      this.group(this.button("last",T.fsLast,()=>s.removeStroke()),this.button("clear",T.fsClear,()=>s.clearMask())),
      this.ref("count",el("small")));
    const axis=fold(T.fsAxis,this.check("axis",T.fsUseAxis,false),
      this.xyz("start",T.fsStart,"26.9, 0.2, 77"),this.xyz("end",T.fsEnd,"20.24, -4.77, 89.97"),
      this.group(this.button("pickA",T.fsPickA,()=>s.tool("pickA")),this.button("pickB",T.fsPickB,()=>s.tool("pickB"))),
      this.number("width",T.fsWidth,7.5,.25,.01,500),this.number("falloff",T.fsFeather,.36,.05,0,1),
      this.number("ramp",T.fsRamp,.22,.01,0,.5));
    this.ref("axisGroup",axis);
    const measure=fold(T.fsSection,this.check("section",T.fsMeasure,false),
      this.xyz("origin",T.fsOrigin,"0, 0, 84"),this.xyz("normal",T.fsNormal,"0, 0, 1"),
      this.number("limit",T.fsLimit,15,.5,.01,500),
      this.button("cross",T.fsAcross,()=>s.crossSection()),el("small",{text:T.fsCutHint}));
    this.ref("measureGroup",measure);
    const overlay=fold(T.fsDisplay,this.number("vectorScale",T.fsScale,4,.5,.1,100),
      el("small",{text:T.fsVectorHint}),this.ref("pin",el("small",{class:"fs-pin"})));
    return el("div",{class:"fs-rail"},[fields,operation,brush,axis,measure,overlay]);
  }
  makeSources() {
    const s=this.studio,u=this.ui;
    const root=s.app.bench.server.environment?.dataRoot;
    const paths=this.ref("roots",el("textarea",{rows:"4",spellcheck:"false",placeholder:T.fsFolderExample}));
    if(root)paths.value=root+"\\CalienteTools\\BodySlide";
    const built=this.button("built",T.fsActive,()=>s.openBuilt());
    built.disabled=!s.app.bench._payload.morphSource;
    const dlg=el("dialog",{class:"fs-pop","aria-label":T.fsSources},[
      el("h2",{text:T.fsSources}),built,el("p",{text:T.fsTrial}),
      this.label("roots",T.fsFolders,paths),el("small",{text:T.fsPriority}),
      this.button("scan",T.fsScan,()=>s.files.scan()),
      this.input("filter","search",{placeholder:T.fsFilter,"aria-label":T.fsFilter}),
      this.select("project",T.fsProject,{}),this.select("preset",T.fsPreset,{}),
      this.ref("sourceMsg",el("div",{role:"status"})),
      this.group(this.button("open",T.fsOpen,()=>s.files.open(),"primary"),
                 this.button("cancel",T.fsBack,()=>dlg.close()))]);
    u.project.size=6;
    u.open.disabled=true;
    return dlg;
  }
  makeExport() {
    const s=this.studio;
    const dlg=el("dialog",{class:"fs-pop","aria-label":T.fsExport},[
      el("h2",{text:T.fsExport}),el("p",{text:T.fsOverlay}),this.xyz("projectName",T.fsProject,""),
      this.ref("exportMsg",el("div",{role:"status"})),
      this.group(this.button("zip",T.fsZip,()=>s.files.exportProject(),"primary"),
                 this.button("back",T.fsBack,()=>dlg.close()))]);
    return dlg;
  }
  makeVerifier() {
    const s=this.studio,u=this.ui;
    const manual=this.ref("manual",el("details",{},[
      el("summary",{text:T.fsManual}),el("p",{text:T.fsVerifyHint}),
      this.xyz("nif",T.fsBuiltPath,""),this.select("endpoint",T.fsWeight,{0:"0",100:"100"}),
      this.group(this.button("check",T.fsCompare,()=>s.files.verify())),
      this.ref("verifyMsg",el("div",{role:"status"}))]));
    u.nif.oninput=u.endpoint.onchange=()=>u.verifyMsg.replaceChildren();
    return el("dialog",{class:"fs-pop","aria-label":T.fsVerify},[
      el("h2",{text:T.fsVerify}),this.ref("batchTitle",el("b")),el("p",{text:T.fsBatchNote}),
      this.group(this.button("build",T.fsBatch,()=>s.files.build(),"primary")),
      this.ref("buildMsg",el("div",{role:"status"})),
      this.button("download",T.fsDownload,()=>s.files.download(),"primary"),
      manual,this.group(this.button("done",T.fsBack,()=>this.verifier.close()))]);
  }
}
