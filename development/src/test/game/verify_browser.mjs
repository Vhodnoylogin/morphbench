// Optional browser half of verify_hands.py. Node 22+, no third-party packages.
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {existsSync, mkdirSync, readFileSync} from 'node:fs';
import {join} from 'node:path';
import {setTimeout as wait} from 'node:timers/promises';

const [chrome, url, dir] = process.argv.slice(2);
const reference = JSON.parse(readFileSync(0, 'utf8'));
const profile = join(dir, 'profile'), out = join(dir, 'out');
mkdirSync(out);
assert.equal(new URL(url).hostname, '127.0.0.1');
const child = spawn(chrome, [
  '--headless=new', '--no-first-run', '--disable-background-networking', '--disable-extensions',
  '--disable-sync', '--disable-component-update', '--disable-default-apps', '--disable-breakpad',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', '--proxy-server=http://127.0.0.1:1',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--remote-debugging-port=0',
  '--user-data-dir=' + profile, 'about:blank'
], {windowsHide:true, stdio:'ignore'});

const pending = new Map(), errors = [];
let ws, serial = 0;
async function until(test) {
  for (let i = 0; i < 160; i++) {
    const value = await test();
    if (value) return value;
    await wait(75);
  }
  throw Error('Timeout waiting for ' + test);
}

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++serial;
    const timer = setTimeout(() => reject(Error('Timeout in '+method)), 35000);
    pending.set(id, msg => {
      clearTimeout(timer);
      if (msg.error) reject(Error(msg.error.message));
      else resolve(msg.result);
    });
    ws.send(JSON.stringify({id, method, params}));
  });
}

async function page(expression, returnByValue = true) {
  const {result, exceptionDetails} = await send('Runtime.evaluate', {
    expression, awaitPromise:true, returnByValue, userGesture:true
  });
  if (exceptionDetails) throw Error(exceptionDetails.exception?.description || exceptionDetails.text);
  return returnByValue ? result.value : result.objectId;
}

async function connect() {
  const file = join(profile, 'DevToolsActivePort');
  const port = await until(() => existsSync(file) && Number(readFileSync(file, 'utf8').split('\n')[0]));
  const pages = await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
  ws = new WebSocket(pages.find(p => p.type === 'page').webSocketDebuggerUrl);
  ws.onmessage = ({data}) => {
    const msg = JSON.parse(data);
    if (msg.id) {
      pending.get(msg.id)?.(msg);
      pending.delete(msg.id);
    }
    if (msg.method === 'Runtime.exceptionThrown') errors.push(msg.params.exceptionDetails);
  };
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Browser.setDownloadBehavior', {behavior:'allow', downloadPath:out});
  await send('Emulation.setDeviceMetricsOverride', {width:1560, height:970, deviceScaleFactor:1, mobile:false});
}

async function replay(file) {
  await send('Page.navigate', {url});
  await until(() => page("document.readyState==='complete' && !!window.mb?.editorPanel"));
  await page("window.ep=mb.editorPanel; window.b=mb.bench; window.tab=k=>document.getElementById('workspace-tab-'+k).click(); true");
  assert.equal(await page('b.physics_state().document'), null);
  await send('DOM.setFileInputFiles', {objectId:await page('ep.recipeUpload', false), files:[file]});
  await until(() => page('!!b.physics_state("fsmp").document || !!mb.panel.error.textContent'));
  assert.equal(await page('mb.panel.error.textContent'), '');
  await draw("tab('havok')");
}

async function draw(actions) {
  await page(actions+'; new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))');
}

async function download(action, name) {
  await page(action);
  await until(() => existsSync(join(out, name)));
}

const metrics = {points:0, maxPixel:0, maxBufferGU:0};
async function mesh(raw = false) {
  for (const [name, vertices] of Object.entries(reference.vertices)) {
    const buffer = await page("(()=>{const gl=mb.renderer.gl,n="+JSON.stringify(name)+
      ",old=gl.getParameter(gl.ARRAY_BUFFER_BINDING);gl.bindBuffer(gl.ARRAY_BUFFER,mb.renderer.meshes.get(n).pos);"+
      "const a=new Float32Array(gl.getBufferParameter(gl.ARRAY_BUFFER,gl.BUFFER_SIZE)/4);"+
      "gl.getBufferSubData(gl.ARRAY_BUFFER,0,a);gl.bindBuffer(gl.ARRAY_BUFFER,old);"+
      "return {error:gl.getError(),data:[...a],raw:"+(raw?"[...b.deformed(n)]":"null")+"}})()");
    assert.equal(buffer.error, 0);
    const expected = buffer.raw || vertices;
    assert.equal(buffer.data.length, expected.length);
    const err = buffer.data.reduce((e, x, i) => Math.max(e, Math.abs(x - expected[i])), 0);
    assert(err < .001, 'Position buffer error '+err);
    metrics.maxBufferGU = Math.max(metrics.maxBufferGU, err);
  }
}

function readView() {
  const c = mb.canvas, rect = c.getBoundingClientRect();
  const path = key => ep.overlay.querySelector(key)?.getAttribute('d') || '';
  return {
    w:c.width, h:c.height, width:rect.width, height:rect.height,
    fill:b.settings.frameFill, zoom:b.view.zoom, basis:b.view.basis(),
    frame:b.framing().map(x => typeof x === 'number' ? x : [...x]),
    cbpc:path('[data-points=cbpc]'), fsmp:path('[data-points=fsmp]'), havok:path('[data-physics=havok]'),
    circles:Array.from(ep.overlay.querySelectorAll('[data-points=havok]'),
      p => [+p.getAttribute('cx'), +p.getAttribute('cy')])
  };
}

async function points(weight = 100) {
  const view = await page('('+readView+')()');
  const [centre, half] = view.frame;
  const scale = Math.min(view.w, view.h) * view.fill / (2 * half) * view.zoom;
  const endpoints = Object.values(reference.capsules).flatMap(v => [v.slice(0,3), v.slice(3,6)]);
  const layers = {havok:endpoints, fsmp:[reference.pivot], cbpc:reference.cbpc[weight]};
  for (const [name, expected] of Object.entries(layers)) {
    const actual = Array.from(view[name].matchAll(/M([^ ]+) ([^mhL ]+)/g), z => [+z[1], +z[2]]);
    if (name === 'havok') actual.push(...view.circles);
    assert.equal(actual.length, expected.length, name+' point count');
    for (const point of expected) {
      const project = dir => point.reduce((sum, x, i) => sum + (x - centre[i]) * dir[i], 0);
      const u = (.5 + scale * project(view.basis.right) / view.w) * view.width;
      const v = (.5 - scale * project(view.basis.up) / view.h) * view.height;
      const distances = actual.map(([x,y]) => Math.hypot(x-u, y-v));
      const best = Math.min(...distances);
      assert(best < .05, name+' projection error '+best);
      actual.splice(distances.indexOf(best), 1);
      metrics.maxPixel = Math.max(metrics.maxPixel, best);
      metrics.points++;
    }
  }
}

async function physics() {
  await replay(join(dir, 'hands.json'));
  const layers = () => page('[!!mb.renderer._colliderChunks(b).length, !!ep.overlay.querySelector("[data-physics=cbpc]"), !!ep.overlay.querySelector("[data-physics=fsmp]")]');
  const state = () => page('JSON.stringify([b.physics_export("cbpc"),b.physics_export("fsmp"),b.collider_edit_state().capsules.map(c=>[c.p1,c.p2,c.radius]),b.workspace_state(),b.physics_layers(),b.physics_state().previewWeight,b.physics_kind()])');
  assert.deepEqual(await layers(), [true,true,true]);
  await mesh();
  await points();
  await draw("mb.invoke('orbit',31,19);mb.invoke('zoom',1.08);mb.invoke('pan',.5,-.4)");
  await points();
  const hand = reference.capsules['NPC R Hand [RHnd]'];
  const centre = hand.slice(0,3).map((v,i) => (v + hand[i+3])/2);
  await draw("b.view.focus_on("+JSON.stringify(centre)+",10,'Right hand');mb.invoke('orbit',36,-21)");
  await points();
  await draw("mb.invoke('focus_all');mb.invoke('orbit',-36,21)");
  for (const weight of [0,50,100]) {
    await draw("tab('cbpc');ep.contactWeight.value="+weight+";ep.contactWeight.dispatchEvent(new Event('change'));tab('havok')");
    await points(weight);
  }
  for (let mask = 0; mask < 8; mask++) {
    const expected = [1,2,4].map(bit => !!(bit & mask));
    await draw("Object.values(ep.layerBoxes).forEach((x,i)=>{if(x.checked!=="+JSON.stringify(expected)+"[i])x.click()})");
    assert.deepEqual(await layers(), expected);
    await draw("tab('fsmp');tab('cbpc');tab('havok')");
    assert.deepEqual(await layers(), expected);
  }
  await draw("mb.invoke('workspace_mode','morphs')");
  await mesh(true);
  await draw("mb.workspace.modeButtons.get('physics').click();tab('havok')");
  await mesh();
  assert.deepEqual(await layers(), [true,true,true]);
  await download("Array.from(ep.root.querySelectorAll('button')).find(x=>x.textContent===T.edSkeleton).click()", 'morphbench-skeleton.nif');
  await download("tab('cbpc');ep.saveConfig.click()", 'CBPCollisionConfig.txt');
  await download("tab('fsmp');ep.saveConfig.click()", 'MBHand.xml');
  await draw("tab('havok')");
  const before = await state();
  await download("ep.root.querySelector('.session-buttons button:last-child').click()", 'morphbench-workspace.json');
  await replay(join(out, 'morphbench-workspace.json'));
  assert.equal(await state(), before);
  assert.deepEqual(await layers(), [true,true,true]);
  await mesh();
  await points();
}

async function sdk() {
  const result = await page("new Promise(resolve=>{window.addEventListener('message',e=>{"+
    "if(e.data?.tag==='sdk-check')resolve(e.data)});document.querySelector('#addon-tab-sdk-check').click()})");
  assert(!result.error, result.error);
  assert(result.bones && result.guides === 1 && result.pair && result.rejected);
  assert.equal(result.images.length, 2);
  assert(result.images.every(i => i.w === 256 && i.h === 192 && i.bytes > 500 && i.colors > 5));
  assert.equal(await page("document.querySelectorAll('[data-plugin-guide]').length"), 0);
  return result;
}

try {
  await connect();
  await physics();
  metrics.sdk = await sdk();
  assert.deepEqual(errors, []);
  console.log(JSON.stringify(metrics));
} finally {
  if (ws?.readyState === 1) {
    await send('Browser.close').catch(()=>{});
    ws.close();
  }
  if (child.exitCode === null) {
    await new Promise(resolve => {
      const timer = setTimeout(() => child.kill(), 3000);
      child.once('exit', () => { clearTimeout(timer); resolve(); });
    });
  }
}
