// Browser checks for the hand and creature fixtures. Node 22+, no third-party packages.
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

const pending = new Map(), downloads = new Map(), errors = [];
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
    if (msg.method === 'Browser.downloadWillBegin') {
      downloads.set(msg.params.guid, {name:msg.params.suggestedFilename, state:'started'});
    }
    if (msg.method === 'Browser.downloadProgress') {
      const entry = downloads.get(msg.params.guid);
      if (entry) entry.state = msg.params.state;
    }
  };
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Browser.setDownloadBehavior', {behavior:'allow', downloadPath:out, eventsEnabled:true});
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
  assert(!existsSync(join(out, name)), 'Unexpected pre-existing download '+name);
  await page(action);
  // Chrome can reserve the name before it finishes writing the file.
  await until(() => {
    const entry = [...downloads.values()].find(row => row.name === name);
    assert.notEqual(entry?.state, 'canceled', 'Cancelled download '+name);
    return entry?.state === 'completed' && existsSync(join(out, name));
  });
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
  const layers = endpoints.length ? {havok:endpoints} : {};
  if (reference.contacts) layers.cbpc = reference.contacts.records.flatMap(([, ends]) => (ends ?? []).map(p => p.slice(0,3)));
  if (!reference.creature) Object.assign(layers, {fsmp:[reference.pivot], cbpc:reference.cbpc[weight]});
  if (reference.fsmp) layers.fsmp = reference.fsmp.map(row => row.origin);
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

const saveSkeleton = () => download(
  "Array.from(ep.root.querySelectorAll('button')).find(x=>x.textContent===T.edSkeleton).click()",
  'morphbench-skeleton.nif');

async function exportSkeleton(edits) {
  for (const [bone, values] of Object.entries(edits)) {
    const updated = await page(`(() => {
      const name = ${JSON.stringify(bone)}, numbers = ${JSON.stringify(values)};
      const i = b.collider_edit_state().capsules.findIndex(c => c.bone===name && c.index===0 && c.editable);
      if (i < 0) throw Error("Missing editable capsule " + name);
      ep.capsuleSelect.value=String(i);
      ep.capsuleSelect.dispatchEvent(new Event('change',{bubbles:true}));
      const {p1,p2,radius}=ep.capsuleFields;
      [...p1,...p2,...radius].forEach((field,k) => {
        if (!field.isConnected || field.disabled) throw Error("Unavailable capsule field " + k);
        field.value=String(numbers[k]);
      });
      ep.apply.click();
      const current = ep.selected();
      return [current.bone, ...current.p1, ...current.p2, current.radius];
    })()`);
    assert.equal(updated[0], bone);
    assert.equal(updated.length, 8);
    assert(values.every((v,i) => Math.abs(updated[i+1] - v) < .00001));
  }
  await saveSkeleton();
  metrics.edits.havok = Object.keys(edits).length;
}

async function exportEdits() {
  metrics.edits = {};
  if (reference.edits.havok) return exportSkeleton(reference.edits.havok);
  for (const [kind, {name, values, text}] of Object.entries(reference.edits)) {
    assert(['cbpc','fsmp'].includes(kind) && /^[\w.-]+\.(txt|xml)$/.test(name));
    await draw("document.getElementById('workspace-tab-" + kind + "').click()");
    assert.notEqual(await page("b.physics_export()"), text);
    const count = await page(`(() => {
      let changed=0;
      for (const [id,value] of Object.entries(${JSON.stringify(values)})) {
        const field=ep.physicsInputs.get(id);
        if (!field || field.disabled || !field.isConnected) throw Error("Uneditable field "+id);
        if (+field.value === value) continue;
        field.value=String(value);
        field.dispatchEvent(new Event('change',{bubbles:true}));
        changed++;
      }
      return changed;
    })()`);
    assert(count > 0);
    assert.equal(await page('mb.panel.error.textContent'), '');
    assert.equal(await page('b.physics_export()'), text);
    const notes = await page('ep.rangeNotes.textContent');
    for (const warning of reference.edits[kind].warnings) assert(notes.includes(warning));
    await download("ep.saveConfig.click()", name);
    assert(readFileSync(join(out,name)).equals(Buffer.from(text)), name+' download changed');
    metrics.edits[kind] = count;
  }
}

// One simple capsule per body. Check the actual WebGL buffers in addition to SVG handles.
async function creature() {
  await send('Page.navigate', {url});
  await until(() => page("document.readyState==='complete' && !!window.mb?.editorPanel"));
  await draw("window.ep=mb.editorPanel;window.b=mb.bench;mb.workspace.modeButtons.get('physics').click();document.getElementById('workspace-tab-havok').click();if(!ep.layerBoxes.havok.checked)ep.layerBoxes.havok.click()");
  if (reference.edits) return exportEdits();
  if (reference.contacts) {
    await draw("document.getElementById('workspace-tab-cbpc').click();if(!ep.layerBoxes.cbpc.checked)ep.layerBoxes.cbpc.click()");
    assert.equal(await page('mb.panel.error.textContent'), '');
    assert.equal(await page('b.physics_export("cbpc")'), reference.contacts.text);
    const records = await page('ep.preview("cbpc").records.filter(r=>r.type==="contact").map(r=>[r.node,r.status,r.world_endpoints])');
    assert.equal(records.length, reference.contacts.records.length);
    for (const [i, [node, status, ends]] of records.entries()) {
      const [bone, world, withheld = 'unresolved_node'] = reference.contacts.records[i];
      assert.equal(node, bone);
      if (world === null) {
        assert.equal(status, withheld);
        assert.equal(ends, null);
        continue;
      }
      assert.equal(status, 'resolved');
      assert.equal(ends.length, world.length);
      const expected = world.flat();
      assert.equal(ends.flat().length, expected.length);
      assert(ends.flat().every((v, j) => Number.isFinite(v) && Math.abs(v-expected[j]) < .00005));
    }
    if (!reference.fsmp) return inspectViews('cbpc');
  }
  if (reference.fsmp) {
    await draw("document.getElementById('workspace-tab-fsmp').click();if(!ep.layerBoxes.fsmp.checked)ep.layerBoxes.fsmp.click()");
    const preview = await page("ep.preview('fsmp').records.map(r=>(r.attachment_setup || r).setup_node_joint_frames)");
    assert.equal(preview.length, reference.fsmp.length);
    metrics.jointFrames = 0;
    for (const [i, joint] of preview.entries()) for (const side of ['a','b']) {
      const expected = reference.fsmp[i].frames[side], actual = joint[side];
      assert.equal(expected.body, actual.body);
      const m = expected.matrix.flat(), v = actual.matrix.flat();
      assert.equal(v.length,16);
      assert(v.every((x,j) => Number.isFinite(x) && Math.abs(x-m[j]) < .00005));
      metrics.jointFrames++;
    }
    await draw("document.getElementById('workspace-tab-havok').click()");
  }
  assert.equal(await page('mb.panel.error.textContent'), '');
  const rows = await page(`(() => {
    const gl = mb.renderer.gl, old = gl.getParameter(gl.ARRAY_BUFFER_BINDING);
    const buffers = mb.renderer._colliderChunks(b).map(chunk => {
      gl.bindBuffer(gl.ARRAY_BUFFER, mb.renderer.meshes.get(chunk.name).pos);
      const a = new Float32Array(gl.getBufferParameter(gl.ARRAY_BUFFER, gl.BUFFER_SIZE) / 4);
      gl.getBufferSubData(gl.ARRAY_BUFFER, 0, a);
      return [chunk.bone, [...a]];
    });
    gl.bindBuffer(gl.ARRAY_BUFFER, old);
    return {buffers, error:gl.getError()};
  })()`);
  assert.equal(rows.error, 0);
  assert.deepEqual(rows.buffers.map(([name]) => name).sort(), Object.keys(reference.capsules).sort());
  metrics.shellVertices = 0;
  for (const [bone, data] of rows.buffers) {
    const cap = reference.capsules[bone], r = cap[6];
    const d = cap.slice(3,6).map((x,i) => x-cap[i]), length = Math.hypot(...d);
    assert(length > 0 && r > 0 && data.length > 0 && data.length % 3 === 0);
    const axis = d.map(x => x/length);
    // Tip samples use the independently rotated local axis when the engine quantizes world positions.
    const delta = reference.axes?.[bone] || d;
    const direction = delta.map(x => x/Math.hypot(...delta));
    const alongAxis = v => v.reduce((s,x,j) => s+x*direction[j], 0);
    let low = Infinity, high = -Infinity;
    for (let i = 0; i < data.length; i += 3) {
      const v = data.slice(i,i+3).map((x,j) => x-cap[j]);
      const t = v.reduce((s,x,j) => s+x*axis[j], 0);
      const tip = alongAxis(v);
      low = Math.min(low,tip); high = Math.max(high,tip);
      const along = Math.max(0,Math.min(t,length));
      const radius = Math.hypot(...v.map((x,j) => x-along*axis[j]));
      metrics.maxBufferGU = Math.max(metrics.maxBufferGU, Math.abs(radius-r));
      metrics.shellVertices++;
    }
    metrics.maxBufferGU = Math.max(metrics.maxBufferGU, Math.abs(low+r), Math.abs(high-alongAxis(d)-r));
    assert(metrics.maxBufferGU < (reference.axes ? .005 : .001), bone+' surface error '+metrics.maxBufferGU);
  }
  await inspectViews('havok');
}

async function inspectViews(layer) {
  await points();
  await draw("mb.invoke('orbit',47,29);mb.invoke('zoom',1.1);mb.invoke('pan',.1,-.2)");
  await points();
  await draw("mb.invoke('orbit',-118,-47)");
  await points();
  const toggle = () => draw(`ep.layerBoxes.${layer}.click()`);
  await toggle();
  if (layer === 'havok') assert(await page('!mb.renderer._colliderChunks(b).length'));
  assert(await page(`!ep.overlay.querySelector("[data-physics=${layer}],[data-points=${layer}]")`));
  await toggle();
  await points();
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
  await saveSkeleton();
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
  if (reference.creature) await creature();
  else {
    await physics();
    metrics.sdk = await sdk();
  }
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
