"use strict";
const {chromium} = require("playwright"), fs = require("node:fs"), path = require("node:path");
const test = JSON.parse(fs.readFileSync(0,"utf8"));
async function check(input) {
  const sdk = window.MorphbenchAddon, p = sdk.previews, handles = [];
  const {shape, morph, known} = input;
  const verify = (condition, message) => {if (!condition) throw Error(message);};
  const same = (x, y) => JSON.stringify(x) === JSON.stringify(y);
  const info = await sdk.connect();
  verify(info.capabilities.includes("previews.fields.apply"), "old SDK");
  const before = await sdk.scene.get();
  try {
    for (let i=0;i<2;i++) handles.push((await p.create({name:input.name})).preview);
    const [a,b] = handles;
    await p.link({previews:handles,properties:["orientation","zoom","pan"]});
    const scene = await p.snapshot({previews:handles,include:["morphs","view"]});
    const get = {preview:b, shape, morph, revision:scene.revision};
    const original = await p.fields.get(get);
    const garment = {shape:input.garment[0], morph:input.garment[1]};
    const clothing = await p.fields.get({...get,...garment});
    const many = revision => p.fields.getMany({preview:b, revision, fields:[garment,{shape,morph}]});
    const checkPair = async(revision, values) => {
      const answer=await many(revision);
      verify(answer.preview===b && answer.revision===revision && answer.fields.length===2,"field batch");
      const [other,current]=answer.fields;
      verify(same(other.indices,clothing.indices) && same(other.deltas,clothing.deltas),"linked garment");
      verify(same(current.indices,original.indices) && same(current.deltas,values),"linked body");
    };
    await checkPair(scene.revision,original.deltas);
    verify(original.topology.length===64 && original.triSha256.length===64 &&
      original.nifSha256.length===64 && original.shapeBlock>=0 && original.space==="shape","identity");
    const ordinal = known ? original.indices.indexOf(known[3]) : 0;
    const index = original.indices[ordinal], other = original.indices[ordinal===0?1:0];
    const delta = original.deltas.slice(ordinal*3,ordinal*3+3);
    if (known) verify(original.indices.length===known[2] && delta.every((n,i)=>Math.abs(n-known[4][i])<1e-6),
                      "stock XYZ control");
    verify(original.indices.length>1 && delta.length===3 && delta.some(v=>v!==0),"empty field");
    const edits = original.deltas.slice();
    for(let i=0;i<3;i++) edits[ordinal*3+i]*=.5;
    const update = {...get, indices:original.indices, deltas:edits};
    const change = await p.fields.apply(update);
    verify(change.revision===scene.revision+1,"revision");
    let stale=false;
    try { await p.fields.apply(update); } catch (err) { stale=err.code==="staleRevision"; }
    verify(stale,"stale apply");
    const active = await p.fields.apply({...update,revision:change.revision});
    await checkPair(active.revision,edits);
    const {recipe}=await p.fields.recipe({preview:b,revision:active.revision});
    const inspect=async (coefficient,inputRevision,scale) => {
      const updates=handles.map(preview=>({preview,values:{[morph]:coefficient}}));
      await p.morphs.batch({updates,inputRevision});
      const pair=await p.snapshot({previews:handles,inputRevision,include:["geometry","view"],
        items:handles.map(preview=>({preview,shape,indices:[index,other]}))});
      const [left,right]=pair.previews.map(v=>v.shapes[0]);
      verify(same(left.baseVertices,right.baseVertices) && same(left.vertices.slice(3),right.vertices.slice(3)),
        "untouched vertex");
      for (const [obj, factor] of [[left,1],[right,scale]]) for(let i=0;i<3;i++) {
        const expected = Math.fround(obj.baseVertices[i]+Math.fround(delta[i]*coefficient*factor));
        verify(Math.abs(obj.vertices[i]-expected)<.00001,"signed XYZ");
      }
      return pair.revision;
    };
    await inspect(0,1,.5);await inspect(1,2,.5);
    const revision=await inspect(-.5,3,.5);
    const captures=await p.capture({previews:handles,revision,width:240,height:180});
    verify(captures.previews.every(row=>row.png.byteLength>1024),"empty render");
    await p.fields.reset({preview:b,revision,shape,morph});
    await inspect(-.5,4,1);
    verify(same(before,await sdk.scene.get()),"main viewer changed");
    return {index,recipe};
  } finally { for(const preview of handles.reverse()) await p.close({preview}); }
}

(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:test.chrome||undefined,
    args:["--enable-unsafe-swiftshader","--disable-background-networking"]});
  try {
    const page=await browser.newPage({viewport:{width:1520,height:920}});
    const errors=[];
    page.on("pageerror",e=>{errors.push(e.message);console.error(e.message);});
    await page.goto(test.url,{waitUntil:"domcontentloaded"});
    const frame=await (await page.waitForSelector("iframe",{timeout:15000})).contentFrame();
    await frame.waitForFunction(()=>window.MorphbenchAddon?.previews?.fields);
    for(const [i,entry] of test.cases.entries()){
      const result=await frame.evaluate(check,entry);
      fs.writeFileSync(path.join(test.output,i+".json"),JSON.stringify(result));
      console.log("OK",entry.name.split("/")[0],entry.name.slice(-6),entry.morph,result.index);
    }
    if(errors.length)throw Error(errors.join("\n"));
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
