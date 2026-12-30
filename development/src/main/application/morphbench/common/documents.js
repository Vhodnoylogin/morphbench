"use strict";

// JSON.parse validates syntax but overwrites duplicate properties. Scan only keys,
// object boundaries and numbers, without copying a large array of vertex tokens.
function parseDocument(text) {
  const value=JSON.parse(text), scopes=[];
  for(const [token,name,colon] of text.matchAll(/("(?:[^"\\]|\\.)*")(\s*:)?|[{}]|-?\d[\d.eE+-]*/g)) {
    if(token==="{") scopes.push(new Set());
    else if(token==="}") scopes.pop();
    else if(colon) {
      const key=JSON.parse(name), seen=scopes.at(-1);
      if(seen.has(key)) throw Error(say(T.edDuplicateKey,{key}));
      seen.add(key);
    } else if(!name&&!Number.isFinite(+token)) throw Error(T.edInvalid);
  }
  return value;
}

async function readDocument(file,limit,json=true) {
  if(file.size>limit) throw Error(T.edTooLarge);
  const text=file.arrayBuffer ? new TextDecoder("utf-8",{fatal:true,ignoreBOM:!json}).decode(await file.arrayBuffer())
    : await file.text();
  return json ? parseDocument(text) : text;
}

async function postDocument(path,data,{limit,binary,signal,reason}={}) {
  const body=JSON.stringify(data);
  if(limit!==undefined&&new Blob([body]).size>limit) throw Error(T.edTooLarge);
  const response=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body,signal});
  if(binary&&response.ok) return response.arrayBuffer();
  const result=await response.json();
  if(!response.ok) throw Error(reason?.(result.code)||result.error||response.statusText);
  return result;
}

function downloadDocument(name, content, type="application/json") {
  const url=URL.createObjectURL(new Blob([content], {type}));
  const link=el("a", {href:url, download:name});
  try {
    document.body.appendChild(link);
    link.click();
  } finally {
    link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
}
