"use strict";

// Select sources and deliver either an OSP overlay or a verified local build.
// Only the studio owns the recipe and the state of the comparison.
class FieldProject {
  constructor(studio) {
    this.studio=studio;
    const u=this.u=studio.u;
    this.clear();
    u.roots.oninput=()=>this.clear();
    u.filter.oninput=()=>this.filter();
    u.project.onchange=()=>{u.open.disabled=u.project.selectedIndex<0;};
    studio.panel.verifier.addEventListener("close",()=>{this.zip=null;});
  }
  roots() {return this.u.roots.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);}
  clear() {
    const u=this.u;
    this.entries=[];this.presets=[];
    u.project.replaceChildren();
    u.preset.replaceChildren(el("option",{text:T.fsDefaults,value:""}));
    u.preset.disabled=u.open.disabled=true;
    u.sourceMsg.textContent="";
  }
  scan() {
    const u=this.u;
    this.clear();
    return this.studio.exclusive(async()=>{
      const roots=this.roots();
      if(!roots.length)throw Error(T.fsFolders);
      const {projects,presets=[],presetWarning}=await this.studio.request({op:"catalog",roots,presets:true});
      if(this.roots().join("\n")!==roots.join("\n"))throw Error(T.fsRescan);
      this.entries=projects;
      this.presets=presets;
      u.filter.value="";
      this.filter();
      const options=presets.map(({file,name},i)=>el("option",{text:name+"  ·  "+file,value:i}));
      u.preset.append(...options);
      u.preset.disabled=!options.length;
      u.sourceMsg.textContent=presetWarning||say(T.fsFound,{n:projects.length});
    },u.sourceMsg);
  }
  filter() {
    const u=this.u, query=u.filter.value.toLowerCase().trim();
    const choices=[];let exact=-1;
    this.entries.forEach(({project,osp},i)=>{
      const text=project+"  ·  "+osp;
      if(!text.toLowerCase().includes(query))return;
      if(exact<0 && project.toLowerCase()===query)exact=choices.length;
      choices.push(el("option",{text,value:i}));
    });
    u.project.replaceChildren(...choices);
    u.project.selectedIndex=exact>=0?exact:choices.length?0:-1;
    u.open.disabled=!choices.length;
  }
  open() {
    const entry=this.entries[this.u.project.value];
    const preset=this.presets[this.u.preset.value];
    if(entry)return this.studio.open({op:"project",...entry,roots:this.roots(),preset});
  }
  show() {
    const {ws,panel}=this.studio,u=this.u;
    this.zip=null;
    u.buildMsg.replaceChildren();
    u.verifyMsg.replaceChildren();
    u.endpoint.value=String(ws.weights[+u.weight.value]);
    u.batchTitle.textContent=ws.label+" · "+(ws.preset?.name||T.fsDefaults);
    u.download.hidden=true;
    u.manual.open=false;
    panel.verifier.showModal();
  }
  request(op,options) {
    const studio=this.studio;
    return studio.request({op,id:studio.ws.id,recipe:studio.recipe(),...options});
  }
  saveZip(name,content) {
    this.studio.app.editorPanel.download(name.replace(/[^a-z0-9 _.-]/gi,"_")+".zip",
                                         Codec.bytes(content),"application/zip");
  }
  exportProject() {
    const s=this.studio,u=this.u;
    if(s.pending||!s.project||!s.cursor)return;
    return s.exclusive(async()=>{
      const title=u.projectName.value.trim();
      const result=await this.request("package",{title});
      this.saveZip("BodySlide-"+title,result.zip);
      s.panel.exporter.close();
      u.exportMsg.textContent="";
      s.status(T.fsOverlay);
    },u.exportMsg);
  }
  build() {
    const s=this.studio,u=this.u;
    if(s.busy||s.pending||!s.project)return;
    this.zip=null;
    u.download.hidden=true;
    return s.exclusive(async()=>{
      u.buildMsg.textContent=T.fsBuilding;
      const {report,zip}=await this.request("build");
      if(!s.panel.verifier.open)return;
      const rows=Object.values(report.weights).flatMap(items=>Object.values(items));
      const error=Math.max(0,...rows.map(item=>item.maxError));
      const count=Object.values(report.fields).reduce((sum,fields)=>sum+Object.keys(fields).length,0);
      const files=Object.keys(report.files).map(path=>el("small",{text:path}));
      u.buildMsg.replaceChildren(el("b",{text:say(T.fsBuildMatch,{count,error:this.format(error)})}),...files);
      this.zip=zip;
      u.download.hidden=false;
      u.download.focus();
      s.status(T.fsReady);
    },u.buildMsg);
  }
  download() {
    if(this.zip)this.saveZip("Meshes-"+this.studio.ws.label,this.zip);
  }
  format(n) {return n?Number(n.toPrecision(5)):0;}
  verify() {
    const u=this.u;
    return this.studio.exclusive(async()=>{
      const nif=u.nif.value.trim(), weight=+u.endpoint.value;
      const report=await this.request("verify",{nif,weight});
      if(nif!==u.nif.value.trim()||weight!==+u.endpoint.value)return;
      const values=Object.entries(report.shapes).map(([shape,x])=>el("p",{text:say(T.fsVerified,{
        shape,n:x.source,k:x.built,base:this.format(x.maxError),
        count:Object.keys(x.fields||{}).length,error:this.format(Math.max(0,...Object.values(x.fields||{})))
      })}));
      u.verifyMsg.replaceChildren(el("b",{text:T.fsMatch}),...values,
        el("small",{text:"TRI · "+report.source.triSha256}));
      this.studio.status(T.fsReady);
    },u.verifyMsg);
  }
}
