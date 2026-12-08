"use strict";

// Opaque frames prepare inert file snapshots without links or local destinations.
// The parent owns the only Download control. A real click authorizes the current
// package again; async completion cannot act for a replaced frame or snapshot.
const ADDON_EXPORT_METHODS=Object.freeze(["exports.prepare","exports.cancel","exports.prepareZip"]);
const ADDON_TEXT_EXPORT_FORMATS=Object.freeze(["json","xml"]);
// Format/resource ceilings, distinct from the user's deliberately smaller defaults.
const ADDON_EXPORT_CEILINGS=Object.freeze({maxBytes:33554432,maxTtlMs:3600000});
const ADDON_ZIP_LIMITS=Object.freeze({maxZipEntries:1024,maxZipPathBytes:1024});
const ZIP_LOCAL_HEADER=30,ZIP_CENTRAL_HEADER=46,ZIP_END_RECORD=22;
const ZIP_UTF8=0x0800,ZIP_DOS_DATE=0x0021; // 1980-01-01.
const BUFFER_SIZE=Object.getOwnPropertyDescriptor(ArrayBuffer.prototype,"byteLength").get;
const BUFFER_RESIZABLE=Object.getOwnPropertyDescriptor(ArrayBuffer.prototype,"resizable")?.get;
const ZIP_CRC_TABLE=Uint32Array.from({length:256},(_,value)=>{
  for(let bit=0;bit<8;bit++)value=(value>>>1)^((value&1)?0xedb88320:0);
  return value;
});

function portableExportName(name) {
  // The explicit end assertion also excludes a final line terminator.
  return /^[\p{L}\p{M}\p{N}_-](?:[\p{L}\p{M}\p{N} ._-]*[\p{L}\p{M}\p{N}_-])?(?![\s\S])/u.test(name)
    &&!name.includes("..")&&!/^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])$/i.test(name.split(".")[0].trimEnd());
}

function exportZipPath(path,limits,encoder) {
  if(typeof path!=="string"||path.length>limits.maxZipPathBytes)return null;
  const name=encoder.encode(path);
  if(name.length>limits.maxZipPathBytes)return null;
  const parts=path.split("/");
  if(parts.some(part=>!portableExportName(part)||encoder.encode(part).length>limits.maxFilenameBytes))return null;
  const keys=parts.map(part=>part.normalize("NFC").toLowerCase().toUpperCase().normalize("NFC"));
  return {name,parts,keys,sortKey:keys.join("/")+"/"};
}

function distinctZipPaths(paths) {
  // The trailing slash groups a file with potential descendants. Adjacent paths
  // suffice to catch collisions without storing every directory prefix.
  paths.sort((left,right)=>{
    if(left.sortKey===right.sortKey)return 0;
    return left.sortKey<right.sortKey?-1:1;
  });
  for(let index=1;index<paths.length;index++) {
    const left=paths[index-1],right=paths[index];
    const length=Math.min(left.parts.length,right.parts.length);
    let shared=0;
    while(shared<length&&left.keys[shared]===right.keys[shared]) {
      if(left.parts[shared]!==right.parts[shared])return false;
      shared++;
    }
    if(shared===length)return false;
  }
  return true;
}

function exportZipCrc(bytes) {
  let crc=0xffffffff;
  for(const byte of bytes)crc=ZIP_CRC_TABLE[(crc^byte)&255]^(crc>>>8);
  return crc^0xffffffff;
}

function storedAddonZip(entries,size) {
  // STORE snapshots the input with no compressor or variable output size.
  const archive=new Uint8Array(size),fields=new DataView(archive.buffer);
  const word=(offset,value)=>fields.setUint16(offset,value,true);
  const long=(offset,value)=>fields.setUint32(offset,value,true);
  const end=size-ZIP_END_RECORD;
  const centralSize=entries.reduce((bytes,entry)=>bytes+ZIP_CENTRAL_HEADER+entry.name.length,0);
  const centralStart=end-centralSize;
  let local=0,central=centralStart;
  for(const {name,data} of entries) {
    const payload=local+ZIP_LOCAL_HEADER+name.length;
    archive.set(name,local+ZIP_LOCAL_HEADER);
    archive.set(data,payload);
    const crc=exportZipCrc(archive.subarray(payload,payload+data.length));
    long(local,0x04034b50);
    word(local+4,20);
    word(local+6,ZIP_UTF8);
    word(local+12,ZIP_DOS_DATE);
    long(local+14,crc);
    long(local+18,data.length);
    long(local+22,data.length);
    word(local+26,name.length);

    long(central,0x02014b50);
    word(central+4,20);
    word(central+6,20);
    word(central+8,ZIP_UTF8);
    word(central+14,ZIP_DOS_DATE);
    long(central+16,crc);
    long(central+20,data.length);
    long(central+24,data.length);
    word(central+28,name.length);
    long(central+42,local);
    archive.set(name,central+ZIP_CENTRAL_HEADER);
    local=payload+data.length;
    central+=ZIP_CENTRAL_HEADER+name.length;
  }
  long(end,0x06054b50);
  word(end+8,entries.length);
  word(end+10,entries.length);
  long(end+12,centralSize);
  long(end+16,centralStart);
  return archive;
}

class AddonExportHost {
  constructor(host) {
    this.host=host;this.record=null;this.element=null;this.url=null;this.epoch=0;
    this.pendingTimer=null;this.urlTimer=null;this.urlExpiresAt=0;
  }
  limits() {
    const settings=this.host.app.bench.settings,maxBytes=settings.addonExportMaxBytes;
    const authorizeTimeoutMs=settings.addonExportAuthorizeTimeoutMs;
    const pendingTtlMs=settings.addonExportPendingTtlMs,urlTtlMs=settings.addonExportUrlTtlMs;
    if(!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>ADDON_EXPORT_CEILINGS.maxBytes
      ||!Number.isSafeInteger(authorizeTimeoutMs)||authorizeTimeoutMs<1||authorizeTimeoutMs>=10000
      ||[pendingTtlMs,urlTtlMs].some(value=>!Number.isSafeInteger(value)||value<1
        ||value>ADDON_EXPORT_CEILINGS.maxTtlMs))
      throw this.host.failure("invalidExportConfig",T.addonExportConfig);
    return {maxBytes,authorizeTimeoutMs,pendingTtlMs,urlTtlMs,
      maxSupportedBytes:ADDON_EXPORT_CEILINGS.maxBytes,formats:[...ADDON_TEXT_EXPORT_FORMATS,"zip"],
      maxFilenameBytes:255,...ADDON_ZIP_LIMITS,pendingFiles:1,retainedUrls:1};
  }
  current(scope) {
    return scope.epoch===this.epoch&&this.host.frame===scope.frame
      &&this.host.frame?.contentWindow===scope.source&&this.host.active===scope.identifier
      &&this.host.generation===scope.generation;
  }
  requireCurrent(scope) {
    if(!this.current(scope))throw this.host.failure("staleGeneration",T.addonDisabled);
  }
  unicode(text) {
    for(let index=0;index<text.length;index++) {
      const code=text.charCodeAt(index);
      if(code>=0xD800&&code<=0xDBFF) {
        const next=text.charCodeAt(++index);
        if(!(next>=0xDC00&&next<=0xDFFF))return false;
      }else if(code>=0xDC00&&code<=0xDFFF)return false;
    }
    return true;
  }
  exportFilename(filename,format,limits,encoder) {
    if(typeof filename!=="string"||filename.length>limits.maxFilenameBytes)return false;
    const suffix="."+format;
    return filename.endsWith(suffix)&&portableExportName(filename.slice(0,-suffix.length))
      &&encoder.encode(filename).length<=limits.maxFilenameBytes;
  }
  validateText(params,limits) {
    this.host.params(params,["filename","format","text"],["filename","format","text"]);
    const {filename,format,text}=params,encoder=new TextEncoder();
    if(!ADDON_TEXT_EXPORT_FORMATS.includes(format)||typeof filename!=="string"||typeof text!=="string")
      throw this.host.failure("invalidParams");
    // Reject oversized code-unit strings before Unicode/encoding/parser work.
    if(text.length>limits.maxBytes)throw this.host.failure("limitExceeded",T.addonExportLimit);
    if(!this.exportFilename(filename,format,limits,encoder)||!this.unicode(text))
      throw this.host.failure("invalidParams");
    const bytes=encoder.encode(text).length;
    if(bytes>limits.maxBytes)throw this.host.failure("limitExceeded",T.addonExportLimit);
    try {
      if(format==="json")JSON.parse(text);
      else {
        // No DTD/entity declarations or stylesheet processing, even in an inert
        // parser. The text is exported unchanged; it is never inserted as markup.
        if(/<!\s*(?:DOCTYPE|ENTITY)\b|<\?xml-stylesheet\b/i.test(text))throw Error();
        const parsed=new DOMParser().parseFromString(text,"application/xml");
        // Chromium and Firefox use different namespaces for parsererror nodes.
        if(!parsed.documentElement||parsed.getElementsByTagNameNS("*","parsererror").length)throw Error();
      }
    }catch(error){throw this.host.failure("invalidParams",T.addonExportFormat);}
    return {filename,format,text,bytes};
  }
  validateZip(params,limits) {
    this.host.params(params,["filename","entries"],["filename","entries"]);
    const {filename,entries}=params,encoder=new TextEncoder();
    if(!this.exportFilename(filename,"zip",limits,encoder)||!Array.isArray(entries)||!entries.length)
      throw this.host.failure("invalidParams");
    if(entries.length>limits.maxZipEntries)throw this.host.failure("limitExceeded",T.addonExportLimit);
    let size=ZIP_END_RECORD;
    const members=[],paths=[];
    for(const entry of entries) {
      this.host.params(entry,["path","data"],["path","data"]);
      const path=exportZipPath(entry.path,limits,encoder);
      if(!path)throw this.host.failure("invalidParams");
      const {name}=path;
      let data,dataSize;
      try {
        dataSize=BUFFER_SIZE.call(entry.data);
        if(BUFFER_RESIZABLE?.call(entry.data))throw new TypeError();
        data=new Uint8Array(entry.data); // Detached buffers throw even if byteLength was zero.
      }catch(error){throw this.host.failure("invalidParams");}
      size+=ZIP_LOCAL_HEADER+ZIP_CENTRAL_HEADER+2*name.length+dataSize;
      if(size>limits.maxBytes)throw this.host.failure("limitExceeded",T.addonExportLimit);
      members.push({name,data});
      paths.push(path);
    }
    if(!distinctZipPaths(paths))throw this.host.failure("invalidParams");
    return {filename,format:"zip",archive:storedAddonZip(members,size),bytes:size};
  }
  clearPending() {
    clearTimeout(this.pendingTimer);this.pendingTimer=null;
    if(this.record?.cancel)this.record.cancel();
    this.record=null;
    if(this.element)this.element.remove();this.element=null;
  }
  releaseURL(expected=this.url) {
    if(!expected||this.url!==expected)return;
    clearTimeout(this.urlTimer);this.urlTimer=null;
    URL.revokeObjectURL(expected);this.url=null;this.urlExpiresAt=0;
  }
  expire(record) {
    if(this.record!==record)return;
    if(!this.current(record.scope)){this.clearPending();return;}
    const data={filename:record.filename,format:record.format,bytes:record.bytes,reason:"pendingExpired"};
    this.clearPending();
    const status=el("p",{role:"status",class:"addon-export-expired",text:T.addonExportExpired});
    this.host.panel.insertBefore(status,this.host.frame);this.element=status;
    this.host.notify("exports.expired",data);
  }
  pending(record) {
    if(this.record!==record||!this.current(record.scope))return false;
    if(Date.now()>=record.expiresAt){this.expire(record);return false;}
    return true;
  }
  reset() {this.epoch++;this.clearPending();this.releaseURL();}
  request(method,params,scope,receivedAt=Date.now()) {
    const current={...scope,epoch:this.epoch};this.requireCurrent(current);
    if(this.url&&Date.now()>=this.urlExpiresAt)this.releaseURL();
    if(method==="exports.cancel") {
      this.host.params(params,[]);const cancelled=Boolean(this.record);this.clearPending();return {cancelled};
    }
    if(!ADDON_EXPORT_METHODS.includes(method))throw this.host.failure("unknownMethod",T.addonMethod);
    const limits=this.limits();
    if(Date.now()-receivedAt>=limits.authorizeTimeoutMs)
      throw this.host.failure("exportTimeout",T.addonExportTimeout);
    const value=method==="exports.prepareZip"?this.validateZip(params,limits):this.validateText(params,limits);
    this.requireCurrent(current);
    if(Date.now()-receivedAt>=limits.authorizeTimeoutMs)
      throw this.host.failure("exportTimeout",T.addonExportTimeout);
    // Validation is complete before a previous, valid pending file is discarded.
    this.clearPending();
    const ttl=limits.pendingTtlMs;
    const record={...value,scope:current,busy:false,expiresAt:Date.now()+ttl};this.record=record;
    this.pendingTimer=setTimeout(()=>this.expire(record),ttl);
    const group=el("section",{class:"addon-export-controls","aria-label":T.addonExportTitle});
    const status=el("p",{role:"status",text:say(T.addonExportReady,{filename:record.filename,bytes:record.bytes})});
    const download=el("button",{type:"button",text:T.addonExportDownload,on:{click:event=>this.download(record,event)}});
    const cancel=el("button",{type:"button",text:T.addonExportCancel,on:{click:event=>{
      if(event.isTrusted&&this.record===record)this.clearPending();
    }}});
    record.status=status;record.download=download;
    group.appendChild(status);group.appendChild(download);group.appendChild(cancel);
    this.host.panel.insertBefore(group,this.host.frame);this.element=group;
    return {prepared:true,filename:record.filename,format:record.format,bytes:record.bytes};
  }
  async download(record,event) {
    if(!event?.isTrusted||record.busy||!this.pending(record))return;
    record.busy=true;record.download.disabled=true;record.status.textContent=T.addonExportChecking;
    const controller=new AbortController();let timer,cancel;
    const interrupted=new Promise((resolve,reject)=>{cancel=reject;});
    record.cancel=()=>{cancel(this.host.failure("staleGeneration",T.addonDisabled));controller.abort();};
    try {
      const timeout=this.limits().authorizeTimeoutMs;
      const deadline=Date.now()+timeout;
      timer=setTimeout(()=>{cancel(this.host.failure("exportTimeout",T.addonExportTimeout));controller.abort();},timeout);
      const installed=await Promise.race([this.host.json("/api/addons",{signal:controller.signal}),interrupted]);
      this.requireCurrent(record.scope);
      if(!this.pending(record))return;
      if(Date.now()>=deadline)throw this.host.failure("exportTimeout",T.addonExportTimeout);
      const entry=installed.addons.find(row=>row.id===record.scope.identifier&&row.enabled&&row.compatible);
      if(!entry)throw this.host.failure("disabled",T.addonDisabled);
      if(entry.generation!==record.scope.generation)throw this.host.failure("staleGeneration",T.addonDisabled);
      if(typeof URL.createObjectURL!=="function"||typeof URL.revokeObjectURL!=="function"||typeof Blob!=="function")
        throw this.host.failure("exportUnavailable",T.addonExportUnavailable);
      this.releaseURL();
      const blob=record.format==="zip"?new Blob([record.archive],{type:"application/zip"})
        :new Blob([record.text],{type:"text/plain;charset=utf-8"});
      this.url=URL.createObjectURL(blob);
      const createdURL=this.url,urlTtl=this.limits().urlTtlMs;
      this.urlExpiresAt=Date.now()+urlTtl;
      this.urlTimer=setTimeout(()=>this.releaseURL(createdURL),urlTtl);
      // A large Blob allocation may itself cross the pending or authorization deadline.
      if(!this.pending(record)||Date.now()>=deadline) {
        this.releaseURL(createdURL);
        if(this.record===record)throw this.host.failure("exportTimeout",T.addonExportTimeout);
        return;
      }
      const anchor=el("a",{href:this.url,download:record.filename,hidden:"hidden"});
      this.host.panel.appendChild(anchor);
      try{anchor.click();}finally{anchor.remove();}
      // Triggered is not saved: browser prompts/cancellation/disk writes are not
      // observable. Keep at most one URL until the next download or frame reset.
      this.host.notify("exports.requested",{filename:record.filename,format:record.format,bytes:record.bytes});
      record.cancel=null;this.clearPending();
    }catch(error) {
      if(this.record!==record||!this.current(record.scope))return;
      if(["disabled","staleGeneration"].includes(error.code)){this.host.close();return;}
      record.status.textContent=error.code?String(error.message):T.addonExportUnavailable;
      this.releaseURL();
    }finally {
      clearTimeout(timer);record.cancel=null;record.busy=false;record.download.disabled=false;
    }
  }
}
