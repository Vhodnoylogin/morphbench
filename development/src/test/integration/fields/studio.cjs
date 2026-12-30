"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const {chromium} = require("playwright");
const test = JSON.parse(fs.readFileSync(0,"utf8"));
(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:test.chrome||undefined,
    args:["--enable-unsafe-swiftshader","--disable-background-networking"]});
  const page=await browser.newPage({viewport:{width:1540,height:960},acceptDownloads:true});
  page.setDefaultTimeout(12000);
  const errors=[];
  page.on("pageerror",e=>{errors.push(e.message);console.error(e.stack);});
  page.on("requestfailed",r=>{
    if(["script","stylesheet"].includes(r.resourceType())) errors.push([r.url(),r.failure()]);
  });
  page.on("response",r=>{if(r.status()>=400) console.error(r.status(),r.url());});
  page.on("dialog",d=>d.accept());
  const loc=k=>page.locator("#fs-"+k);
  const wait=async()=>{
    await page.waitForFunction(()=>document.querySelector(".field-studio[aria-busy=false]")&&!window.mb.panel.sliders.studio.busy);
    assert.equal(await loc("status").evaluate(e=>e.classList.contains("fs-error")),false,await loc("status").innerText());
  };
  const click=async k=>{await loc(k).click();await wait();};
  const select=async (k,value)=>{await loc(k).selectOption(value);await wait();};
  const picture=async name=>{ if(test.pictures)await page.screenshot({path:path.join(test.pictures,test.family+"-"+name+".png")}); };
  const download=async (key,file)=>{
    const pending=page.waitForEvent("download");
    await loc(key).click();
    const item=await pending;
    const out=path.join(test.output,file);
    await item.saveAs(out);
    await wait();
    return out;
  };
  const max=async()=>Number(await loc("peak").innerText());
  const checkGainControls=async()=>{
    assert.equal(await loc("kind").inputValue(),"gain");
    assert(await loc("inside").isHidden() && await loc("amount").isVisible());
    assert.equal(await loc("amount").inputValue(),"-0.25");
    assert(await loc("target").isHidden());
    assert.equal(await loc("axis").isChecked(),false);
    assert.equal(await loc("display").inputValue(),"length");
  };
  const openProject=async()=>{
    if(!await loc("roots").isVisible())await click("source");
    await loc("roots").fill(test.library);
    await loc("scan").click();
    await page.waitForFunction(()=>document.querySelector("#fs-project").options.length>0);
    if(test.builds){
      await loc("preset").selectOption({label:test.preset});
    }
    await loc("filter").fill(test.project);
    await loc("open").click();
    await wait();
    assert.equal(await loc("name").innerText(),test.project);
    assert(await loc("package").isVisible());
    if(test.family==="3ba"){
      assert.match(await loc("rows").innerText(),/18436.*16277/);
      const counts=await page.evaluate(()=>mb.panel.sliders.studio.views.panes.map(p=>{
        const {drawn,tris}=p.selected;
        return [drawn.length,drawn.reduce((a,b)=>a+b,0),new Set(tris).size];
      }));
      for(const [source,shown,used] of counts) {
        assert.equal(source,18436);
        assert.equal(shown,used);
        assert(shown>0 && shown<=16277);
      }
    }
  };
  const main=()=>{
    assert.deepEqual(errors,[]);
    return page.evaluate(()=>[mb.bench.view.as_dict(true),mb.bench._payload.morphSource,mb.bench.sliders()]);
  };
  try {
    if(!test.builds && test.family==="himbo"){
      await page.setViewportSize({width:1280,height:720});
      await page.goto(new URL(test.url).origin,{waitUntil:"domcontentloaded"});
      const empty=await main();
      assert.equal(empty[1],null);
      await page.locator(".fs-entry").click();
      assert(await loc("built").isDisabled());
      await openProject();
      await select("morph","EYS_ForearmTaper");
      await picture("from-empty");
      await click("close");
      assert.deepEqual(await main(),empty);
      await page.setViewportSize({width:1540,height:960});
    }
    await page.goto(test.url,{waitUntil:"domcontentloaded"});
    const initial=await main();
    await page.locator(".fs-entry").click();
    await wait();
    assert(await loc("package").isHidden());
    if(test.builds) {
      await openProject();
      await loc("file").setInputFiles(path.join(test.output,"source.json"));await wait();
      await click("verify");
      assert(await loc("download").isHidden());
      await click("build");
      assert(await loc("download").isVisible(),await loc("buildMsg").innerText());
      assert.match(await loc("buildMsg").innerText(),/XYZ/);
      await picture("body-slide");
      await download("download","meshes.zip");
      await loc("manual").locator("summary").click();
      for(const [i,nif] of test.builds.entries()) {
        await loc("nif").fill(nif);
        await loc("endpoint").selectOption(String(i*100));
        const answer=page.waitForResponse(r=>r.url().endsWith("/api/fields")&&r.request().postDataJSON().op==="verify");
        await loc("check").click();
        const result=await (await answer).json();
        assert(result.source?.triSha256?.length===64,JSON.stringify(result));
        await loc("verifyMsg").locator("b").waitFor();
        const total=Object.values(result.shapes).flatMap(s=>Object.values(s.fields||{}));
        assert.equal(total.length,Number(await loc("changed").innerText()));
        assert(Math.max(...total)<.0002);
      }
      await picture("checked");await click("done");
      assert.deepEqual(await main(),initial);assert.deepEqual(errors,[]);
      console.log("Browser checked both real builds",test.family);
      return;
    }
    await select("morph","EYS_ForearmTaper");
    const choices=()=>loc("kind").evaluate(e=>[...e.options].map(o=>o.value));
    assert.deepEqual(await choices(),["gain","radial","patch"]);
    assert.equal(await page.locator("#fs-paint,#fs-new,#fs-erase").count(),0);
    await select("kind","patch");
    assert(await loc("linked").isHidden()&&await loc("region").isHidden());
    await loc("vertex").fill("0.25");
    assert(await loc("apply").isDisabled()&&await loc("dX").isDisabled());
    await loc("vertex").fill("0");
    await click("pickVertex");
    const pos=await page.evaluate(()=>{
      const pane=mb.panel.sliders.studio.views.panes[1];
      const rect=pane.canvas.getBoundingClientRect(),p=pane.proj.point([23,-.3,84]);
      return [rect.left+p[0],rect.top+p[1]];
    });
    await page.mouse.click(...pos);await wait();
    assert(Number(await loc("vertex").inputValue())>0,"vertex missed");
    await click("to0");
    const {index,values}=await page.evaluate(()=>{
      const {field}=mb.panel.sliders.studio.views.panes[1].selected;
      let index=0,max=0;
      for(let k=0;k<field.length;k+=3) {
        const r=Math.hypot(...field.subarray(k,k+3));
        if(r>max){max=r;index=k/3;}
      }
      return {index,values:[...field.subarray(index*3,index*3+3)]};
    });
    await loc("vertex").fill(String(index));
    const axes=["dX","dY","dZ"];
    const current=()=>Promise.all(axes.map(async k=>Math.fround(Number(await loc(k).inputValue()))));
    assert.deepEqual(await current(),values);
    for(const [n,key] of axes.entries())await loc(key).fill(String(-values[n]));
    await wait();
    assert.equal(await max(),0);
    assert(await loc("vertex").isDisabled()&&await loc("shape").isDisabled());
    await click("to1");assert(await max()>0);
    await picture("vertex");
    await click("apply");const changed=await max();assert(changed>0);
    await click("undo");assert.equal(await max(),0);
    await click("redo");assert.equal(await max(),changed);
    const built=await download("save","built.json");
    const recipe=JSON.parse(fs.readFileSync(built,"utf8"));
    assert.deepEqual(recipe.operations.map(e=>[e.op,e.indices]),[["patch",[index]]]);
    await download("tri","changed.tri");
    await click("undo");
    await select("kind","radial");
    assert(await loc("target").isHidden() && await loc("axis").isChecked());
    await loc("file").setInputFiles(built);await wait();
    await checkGainControls();
    assert.equal(await max(),changed);
    await select("weight","0");await click("to-1");
    assert(Math.abs(await max()-changed)<.00002);
    await click("to0");assert.equal(await max(),0);
    await click("to1");await select("weight","1");
    await click("vectors");await select("display","length");
    await click("focus");
    await picture("forearm");
    const pane=page.locator(".fs-pane[data-side=before] canvas").last();
    await pane.hover();await page.mouse.wheel(0,-70);
    await page.mouse.down();await page.mouse.move(550,310,{steps:4});await page.mouse.up();
    assert(await page.evaluate(()=>{const [a,b]=mb.panel.sliders.studio.views.panes;
      return a.view===b.view&&a.view.zoom>1&&a.view.yaw!==0&&Math.abs(a.proj.scale-b.proj.scale)<.01;}));
    await click("vectors");
    await select("kind","patch");
    await openProject();
    assert.deepEqual(await choices(),["gain","radial","split"]);
    await checkGainControls();
    await select("morph","EYS_ForearmTaper");
    await select("kind","split");
    assert(await loc("inside").isVisible() && await loc("amount").isHidden());
    await loc("axisGroup").locator("summary").click();
    await click("axis");
    await click("apply");
    await click("combine");
    assert(await max()<.000002,"split did not reconstruct");
    for(const mode of ["bodyslide","trip","source"]) {
      await select("precision",mode);
      assert(await max()<(mode==="source"?.000002:.0003),"unexpected split error "+mode);
    }
    await loc("measureGroup").locator("summary").click();
    await click("cross");assert((await loc("cut").innerText()).includes("→"));
    await picture("split");
    // Rebuild the analytic taper through Outfit Studio and verify the OSD.
    await select("morph","EYS_ForearmTaper");
    await select("kind","radial");
    await loc("target").fill("MB_Radial");await wait();
    await click("apply");
    assert.equal(await loc("morph").inputValue(),"MB_Radial");
    await click("section");await picture("radial");
    await select("morph","EYS_RibContour");
    await click("clear");await select("kind","gain");
    await click("linked");await click("apply");
    assert.equal(Number(await loc("changed").innerText()),test.family==="himbo"?5:6);
    await select("weight","1");await click("fit");
    await loc("shape").scrollIntoViewIfNeeded();
    await picture("paired");
    await download("save","source.json");
    await click("package");await loc("projectName").fill(test.target);
    await download("zip","project.zip");
    await click("close");
    assert.deepEqual(await main(),initial);
    assert.deepEqual(errors,[]);
    console.log("Browser comparison OK",test.family);
  } catch(err) {
    console.error(await loc("status").textContent({timeout:1000}).catch(()=>"no editor"),
      await loc("sourceMsg").textContent({timeout:1000}).catch(()=>""));
    await picture("error");
    throw err;
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
