'use strict';
// Isolated test profile only. Load the sample hand and its skeleton before opening this tab.
const sdk = MorphbenchAddon, api = sdk.previews;
const report = {tag:'sdk-check'}, previews = [];
function requireCheck(condition, message) { if (!condition) throw Error(message); }
function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

async function pngStats(item) {
  const image = await createImageBitmap(new Blob([item.png], {type:'image/png'}));
  try {
    const {width:w, height:h} = image;
    const ctx = new OffscreenCanvas(w, h).getContext('2d');
    ctx.drawImage(image, 0, 0);
    const colors = new Set(new Uint32Array(ctx.getImageData(0, 0, w, h).data.buffer)).size;
    requireCheck(w === 256 && h === 192 && colors > 5, 'Empty or incorrectly sized image');
    return {bytes:item.png.byteLength, w, h, colors};
  } finally { image.close(); }
}

async function reject(params, code) {
  try { await api.snapshot(params); }
  catch (e) { if (e.code === code) return; throw e; }
  throw Error('Expected '+code);
}

async function run() {
  const {capabilities} = await sdk.connect();
  for (const key of ['preview.set', 'scene.skeleton', 'previews.link.camera', 'previews.snapshot', 'previews.capture'])
    requireCheck(capabilities.includes(key), 'Missing '+key);
  const {revision} = await sdk.scene.get();
  const rig = await sdk.scene.skeleton({revision, space:'scene'});
  report.bones = rig.nodes.length;
  const guide = await sdk.preview.set({revision, items:[{kind:'sphere',index:7,center:[0,0,0],radius:3}]});
  report.guides = guide.count;
  requireCheck(report.bones > 0 && guide.count === 1, 'Skeleton or guide unavailable');
  await sdk.preview.clear();
  const {entries} = await sdk.request('models.list');
  const model = entries.find(row => /(^|\/)(?:fe)?malehands_1\.nif$/i.test(row.name));
  requireCheck(model, 'Missing hand mesh in the catalogue');
  for (let i=0; i<2; i++) previews.push((await api.create({name:model.name})).preview);
  const linked = await api.link({previews, properties:['orientation','zoom','pan']});
  requireCheck(linked.views.length === 2, 'Link acknowledgement');
  await api.view.set({preview:previews[1], yaw:17, pitch:13, zoom:1.3, pan:[.01,.02]});
  await api.morphs.batch({inputRevision:42, updates:previews.map(preview=>({preview,values:{}}))});
  const params = {previews, inputRevision:42, include:['geometry','view','morphs']};
  const full = await api.snapshot(params);
  const items = previews.map((preview,i)=>({preview, shape:full.previews[i].shapes[0].name,
    indices:i ? [4,6,1] : [13,3,13]}));
  const query = {...params, items, revision:full.revision};
  const sparse = await api.snapshot(query);
  requireCheck(same(sparse.previews[0].view,sparse.previews[1].view), 'Different camera states');
  for (const [i,row] of sparse.previews.entries()) {
    const sample = row.shapes[0], reference = full.previews[i].shapes[0];
    requireCheck(row.preview === previews[i] && row.inputRevision === 42 && sample.space === 'model'
      && sample.precision === 'float32' && same(sample.indices, items[i].indices), 'Invalid sample');
    for (const k of ['vertices','baseVertices']) {
      const expected = sample.indices.flatMap(n=>reference[k].slice(3*n, 3*n+3));
      requireCheck(same(sample[k], expected), 'Wrong subset for '+k);
    }
  }
  for (const [i, {preview,shape}] of items.entries()) {
    const row=full.previews[i], first=row.shapes[0];
    const {state}=await api.view.get({preview});
    for (const key of ['yaw','pitch','zoom','pan'])
      requireCheck(same(state[key],row.view[key]), 'Legacy view differs for '+key);
    requireCheck(same((await api.morphs.get({preview})).values,row.morphs.values), 'Legacy sliders differ');
    const geometry=await api.geometry({preview,shape});
    for (const key of ['vertices','baseVertices'])
      requireCheck(same(geometry[key],first[key]), 'Legacy geometry differs for '+key);
  }
  report.pair = true;
  report.size = [JSON.stringify(full).length, JSON.stringify(sparse).length];
  const pics = await api.capture({previews,revision:sparse.revision,width:256,height:192});
  requireCheck(same(pics.previews.map(x=>x.preview),previews), 'Capture order');
  report.images = await Promise.all(pics.previews.map(pngStats));
  await api.view.set({preview:previews[0], yaw:41});
  await reject(query,'staleRevision');
  await reject({...params,items:[{...items[0],indices:[9999999]},items[1]]},'invalidParams');
  report.rejected = true;
}

run().catch(e=>{report.error = String(e);}).finally(async()=>{
  for (const preview of previews) {
    try { await api.close({preview}); }
    catch (e) { report.error ??= String(e); }
  }
  document.querySelector('#result').textContent = JSON.stringify(report,null,2);
  // Send only test counts to the host-side test runner. No geometry or images.
  parent.postMessage(report,'*');
});
