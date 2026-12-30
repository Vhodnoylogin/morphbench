"""Actual preview-manager/RPC JS with real model facades and a minimal canvas double."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common
from presenters.web import WebPage
from test_workspace_integration import run_browser


ROOT = common.ROOT


PLATFORM = r"""
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.hidden=false;this.parentNode=null;
    this.classes=new Set();this.classList={add:(name)=>this.classes.add(name),remove:(name)=>this.classes.delete(name)};}
  setAttribute(name,value){this[name]=value;}
  appendChild(node){if(node.parentNode)node.remove();node.parentNode=this;this.children.push(node);return node;}
  insertBefore(node,before){if(!this.children.includes(before))throw Error('missing DOM anchor');
    if(node.parentNode)node.remove();node.parentNode=this;this.children.splice(this.children.indexOf(before),0,node);return node;}
  remove(){if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(node=>node!==this);this.parentNode=null;}
}
const viewport=new Element('viewport'),mainCanvas=new Element('canvas'),alreadyHidden=new Element('hidden');
alreadyHidden.hidden=true;viewport.appendChild(mainCanvas);viewport.appendChild(alreadyHidden);
const modelPanel=new Element('aside'),mainPanel=new Element('aside');
document.createElement=(tag)=>new Element(tag);document.createTextNode=(text)=>({textContent:text});
document.getElementById=(id)=>({viewport,'model-panel':modelPanel,panel:mainPanel}[id]);
document.documentElement={lang:'en'};
global.window={location:{href:'http://localhost/?addon=example'},history:{replaceState(){}}};
const surfaces=[];
let surfaceHook=null;
class AddonPreviewSurface {
  constructor(container,payload,options={}){
    this.bench=new BenchMirror(payload);this.bench.workspace_mode('morphs');this.options=options;
    this.disposed=false;this.disposals=0;this.element=new Element('surface');container.appendChild(this.element);
    surfaces.push(this);if(surfaceHook)surfaceHook(this);
  }
  cameraKey(state){return JSON.stringify([state.yaw,state.pitch,state.zoom,state.pan,state.preset,state.focus]);}
  invoke(method,...args){return this.perform(method,args,true);}
  invokeSilent(method,...args){return this.perform(method,args,false);}
  refreshPositions(){this.uploadCount=(this.uploadCount||0)+1;}
  requestDraw(){this.drawCount=(this.drawCount||0)+1;}
  perform(method,args,notify){
    if(this.disposed)throw Object.assign(Error('disposed test surface'),{code:'closedPreview'});
    const before=this.bench.addon_view().state,result=this.bench[method](...args),after=this.bench.addon_view().state;
    if(method==="addon_set_morphs"||method==="addon_reset_morphs")this.refreshPositions();
    this.requestDraw();
    if(notify&&this.options.onCameraChange&&this.cameraKey(before)!==this.cameraKey(after))this.options.onCameraChange(after,method);
    return result;
  }
  dispose(){if(this.disposed)return;this.disposed=true;this.disposals++;this.element.remove();}
}
const HUMAN='meshes/human/body_0.nif',WOLF='meshes/wolf/body_0.nif';
const clone=(value)=>JSON.parse(JSON.stringify(value));
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};};
const delay=(ms)=>new Promise(resolve=>setTimeout(resolve,ms));
function setup(){
  const main=new BenchMirror(DATA);main.server={root:'/synthetic'};
  const context={enabled:true,generation:'generation-1',messages:[],requests:[],mainCalls:[],load:null,registryHook:null,draws:0};
  const source={postMessage:(value)=>context.messages.push(clone(value))};
  const host=Object.create(AddonHost.prototype);
  host.active='example';host.generation='generation-1';host.opened=true;
  host.frame={contentWindow:source,remove(){this.removed=true;}};host.panel=new Element('aside');
  host.paintNav=()=>{};
  host.app={bench:main,panel:{error:{textContent:''}},draw(){context.draws++;},invoke(method,...args){
    context.mainCalls.push(method);
    try{const result=main[method](...args);host.changed(method);return result;}
    catch(error){this.panel.error.textContent=error.message;return undefined;}
  }};
  host.json=async(path,options={})=>{
    context.requests.push(path);
    if(options.signal?.aborted)throw Object.assign(Error('aborted'),{name:'AbortError'});
    if(path==='/api/addons'){
      if(context.registryHook)await context.registryHook();
      return {addons:[{id:'example',name:'Example',version:'dev',enabled:context.enabled,compatible:true,generation:context.generation}]};
    }
    if(path.startsWith('/api/catalog?'))return [{name:HUMAN},{name:WOLF}];
    if(path.startsWith('/api/preview-payload?')){
      const query=new URL('http://localhost'+path).searchParams;
      if(query.get('root')!=='/synthetic'||query.get('all')!=='1')throw Error('incorrect preview load query');
      const name=query.get('name');
      if(![HUMAN,WOLF].includes(name))throw Object.assign(Error('unknown exact catalogue name'),{code:'operationFailed'});
      const payload=context.load?await context.load(name,options.signal):(name===HUMAN?DATA:input.other);
      return clone(payload);
    }
    throw Error('unexpected request '+path);
  };
  let serial=0;
  const request=async(method,params={},sender=source,extra={})=>{
    const id=String(++serial);
    await host.receive({source:sender,data:{type:'morphbench-addon:request',apiVersion:1,id,method,params,...extra}});
    return context.messages.find(row=>row.type==='morphbench-addon:response'&&row.id===id);
  };
  const snapshot=()=>JSON.stringify({scene:main.addon_scene(),morphs:main.addon_morphs(),view:main.addon_view(),geometry:main.addon_geometry('body')});
  Object.assign(context,{host,main,source,request,snapshot,before:snapshot(),manager:host.previewManager()});
  context.events=(name)=>context.messages.filter(row=>row.type==='morphbench-addon:event'&&row.event===name);
  context.create=async(name)=>{const reply=await request('previews.create',{name});if(reply.error)throw Error(JSON.stringify(reply));return reply.result.preview;};
  return context;
}
"""


class TestAddonPreviews(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bench = common.bench(self.tmp.name, common.sample_model(), common.sample_morphs())
        self.payload = WebPage(self.bench).payload()
        self.payload["names"]["nif"] = "body_0.nif"
        other = common.bench(self.tmp.name, common.model(
            common.grid("body", 4, 4, z=3), common.grid("fur", 4, 4, z=4)), common.morph_set(
                common.morph("Wide", "body", range(16), [(7, 0, 0)]),
                common.morph("WolfOnly", "body", [0], [(0, 2, 0)])))
        self.other = WebPage(other).payload()
        self.other["names"]["nif"] = "body_0.nif"

    def run_js(self, code):
        sources = "\n".join(common.script(name).read_text(encoding="utf-8")
                            for name in ("addon_session.js", "addon_fields.js", "addons.js"))
        program = sources + "\n" + PLATFORM + "\n(async()=>{\n" + code
        program += "\n})().catch(error=>{console.error(error);process.exitCode=1;});\n"
        return run_browser(self, self.tmp.name, self.payload, program, other=self.other)

    def test_snapshot_reads_distinct_indices_from_one_morph_pair(self):
        self.payload["morphSource"] = {"nifSha256": "a" * 64, "triSha256": "b" * 64}
        for shape in self.payload["shapes"]:
            shape["addonFrame"]["nifSha256"] = "a" * 64
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF),previews=[a,b];
const info=(await c.request("host.info",{})).result;
if(!info.capabilities.includes("previews.snapshot"))throw Error("capability");
const updates=[{preview:a,values:{Wide:.25}},{preview:b,values:{Wide:.75}}];
await c.request("previews.morphs.batch",{updates,inputRevision:42});
await c.request("previews.view.set",{preview:b,visibleShapes:["body"]});
const params={previews,inputRevision:42,include:["geometry","view","morphs"],items:[
  {preview:b,shape:"fur",indices:[15,2]}, {preview:a,shape:"body",indices:[2,0,2]},
  {preview:b,shape:"body",indices:[4,8,12]}]};
const requests=c.requests.length,reply=await c.request("previews.snapshot",params);
if(reply.error)throw Error(JSON.stringify(reply.error));
const reads=c.requests.length-requests,out=reply.result;
for(const row of out.previews){
  if(row.revision!==out.revision||row.inputRevision!==42)throw Error("wrong revision");
  for(const shape of row.shapes){
    const original=(await c.request("previews.geometry",{preview:row.preview,shape:shape.name})).result;
    for(const key of ["vertices","baseVertices"]){
      const expected=shape.indices.flatMap(i=>original[key].slice(3*i,3*i+3));
      if(JSON.stringify(shape[key])!==JSON.stringify(expected))throw Error("mismatched "+key);
    }
  }
}
const view=(await c.request("previews.snapshot",{previews,revision:out.revision,include:["view"]})).result;
const all=(await c.request("previews.snapshot",{previews,inputRevision:42,include:["geometry"],includeBase:false})).result;
const sparse=out.previews[0].shapes[0],hidden=out.previews[1].shapes[0];
console.log(JSON.stringify({reads,common:out.inputRevision,counts:out.previews.map(row=>row.shapes.length),
  values:out.previews.map(row=>row.morphs.values.Wide),visible:hidden.visible,indices:sparse.indices,
  hashes:[sparse.nifSha256,sparse.triSha256],precision:sparse.precision,space:sparse.space,
  viewOnly:view.previews.every(row=>row.view&&!row.shapes&&!row.morphs),
  complete:all.previews[1].shapes.every(row=>row.vertices.length===3*row.vertexCount&&!row.baseVertices),
  limit:info.snapshotLimits.maxVertices,main:c.snapshot()===c.before}));
""")
        self.assertEqual(result["reads"], 1)
        self.assertEqual(result["common"], 42)
        self.assertEqual(result["counts"], [1, 2])
        self.assertEqual(result["values"], [.25, .75])
        self.assertFalse(result["visible"])
        self.assertEqual(result["indices"], [2, 0, 2])
        self.assertEqual(result["hashes"], ["a" * 64, "b" * 64])
        self.assertEqual((result["precision"], result["space"]), ("float32", "model"))
        self.assertTrue(result["viewOnly"] and result["complete"] and result["main"])
        self.assertGreater(result["limit"], 0)

    def test_snapshot_refuses_mixed_epochs_bad_selections_and_oversize_requests(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF),x=await c.create(HUMAN),y=await c.create(WOLF);
const batch=(first,second)=>c.request("previews.morphs.batch",{inputRevision:7,
  updates:[{preview:first,values:{Wide:.2}},{preview:second,values:{Wide:.8}}]});
await batch(a,b);await batch(x,y);
const args={previews:[a,b],include:["geometry"],inputRevision:7},errors=[];
const reject=async changes=>{
  const response=await c.request("previews.snapshot",{...args,...changes});
  if(response.result||!response.error)throw Error("partial snapshot");
  errors.push(response.error.code);
};
const revision=(await c.request("previews.snapshot",args)).result.revision;
await reject({previews:[a,y]});await reject({inputRevision:8});
await reject({previews:[a,a]});await reject({include:["bad"]});
for(const indices of [[-1],[16],[.5],[null],[],Array(2)])
  await reject({items:[{preview:a,shape:"body"},{preview:b,shape:"body",indices}]});
await reject({items:[{preview:a,shape:"body"},{preview:b,shape:"missing"}]});
await reject({items:[{preview:a,shape:"body",indices:new Array(524289).fill(0)}]});
await c.request("previews.view.set",{preview:a,yaw:99});
await reject({revision});
const fresh=(await c.request("previews.snapshot",args)).result;
await c.request("previews.morphs.reset",{preview:a});
await reject({});
const late=await batch(a,b);
await c.request("previews.close",{preview:b});await reject({});
console.log(JSON.stringify({errors,stillPaired:fresh.inputRevision,late:late.error.code}));
""")
        self.assertEqual(result["errors"], ["staleRevision"] * 2 + ["invalidParams"] * 8 +
                         ["unknownShape", "limitExceeded", "staleRevision", "staleRevision", "unknownPreview"])
        self.assertEqual(result["stillPaired"], 7)
        self.assertEqual(result["late"], "staleRevision")

    def test_link_full_camera_acknowledges_and_follows_actual_view(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const properties=["orientation","pan","zoom"],previews=[a,b];
await c.request("previews.view.set",{preview:a,yaw:77,pitch:21,zoom:1.25,pan:[8,9]});
const link=(await c.request("previews.link",{properties,previews})).result;
const camera=view=>[view.yaw,view.pitch,view.zoom,view.pan];
await c.request("previews.view.set",{preview:b,yaw:4,pitch:2,zoom:2.5,pan:[1,2]});
const pair=(await c.request("previews.snapshot",{previews,include:["view"]})).result;
console.log(JSON.stringify({start:link.views.map(row=>camera(row.view)),end:pair.previews.map(row=>camera(row.view))}));
""")
        self.assertEqual(result["start"], [[77, 21, 1.25, [8, 9]]] * 2)
        self.assertEqual(result["end"], [[4, 2, 2.5, [1, 2]]] * 2)

    def test_capture_rechecks_pair_after_encoding_and_excludes_other_previews(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const args={previews:[a,b],revision:c.manager.revision,width:300,height:200};
const image={width:300,height:200,png:[137,80,78,71]},started=deferred(),gate=deferred();
for(const {surface} of c.manager.items.values())surface.capture=async()=>image;
const ok=(await c.request("previews.capture",args)).result,errors=[];
for(const changes of [{width:1.5},{width:0},{height:5000,width:5000},{previews:[a,a]}])
  errors.push((await c.request("previews.capture",{...args,...changes})).error.code);
c.manager.items.get(a).surface.capture=async()=>{started.resolve();return gate.promise;};
const pending=c.request("previews.capture",args);await started.promise;
errors.push((await c.request("previews.capture",args)).error.code);
await c.request("previews.view.set",{preview:b,visibleShapes:["body"]});
gate.resolve(image);errors.push((await pending).error.code);
const retry=await c.request("previews.capture",{...args,revision:c.manager.revision});
console.log(JSON.stringify({paired:ok.previews.map(item=>item.preview),previews:[a,b],errors,
  fresh:retry.result.previews.length,main:c.snapshot()===c.before}));
""")
        self.assertEqual(result["paired"], result["previews"])
        self.assertEqual(result["errors"], ["invalidParams", "invalidParams", "limitExceeded", "invalidParams",
                                            "captureBusy", "staleRevision"])
        self.assertEqual(result["fresh"], 2)
        self.assertTrue(result["main"])

    def test_read_only_guides_validate_all_items_and_clear_on_close(self):
        result = self.run_js(r"""
const c=setup(),revision=(await c.request("scene.get")).result.revision;
const first={kind:"sphere",center:[1,2,3],radius:7,index:9};
const set=items=>c.request("preview.set",{revision,items});
const added=(await set([first])).result;
const errors=[];
for(const bad of [{...first},{...first,index:2,radius:-1},{...first,index:2,center:[1,2,NaN]},
                  {...first,index:3,kind:"script"},{...first,index:4,html:"unsafe"}])
  errors.push((await set([first,bad])).error.code);
const kept=c.host.guides.length;
c.host.changed("look");
errors.push((await set([])).error.code);
const unchanged=c.snapshot()===c.before;
c.host.destroyFrame();
console.log(JSON.stringify({added:added.count,kept,errors,remaining:c.host.guides.length,unchanged}));
""")
        self.assertEqual(result, {"added": 1, "kept": 1, "remaining": 0, "unchanged": True,
                                  "errors": ["invalidParams"] * 5 + ["staleRevision"]})

    def test_scene_revision_guards_skeleton_and_mesh_reads(self):
        result = self.run_js(r"""
const c=setup(),scene=(await c.request("scene.get",{})).result;
const missing=(await c.request("scene.skeleton",{revision:scene.revision})).error.code;
c.main._payload.skeletonNodes={space:"scene",nodes:[{block:3,name:"Tip"}],parents:{Tip:null},sourceSha256:"b".repeat(64)};
const bones=(await c.request("scene.skeleton",{space:"scene",revision:scene.revision})).result;
const mesh=(await c.request("scene.geometry",{shape:"body",revision:bones.revision})).result;
await c.request("morphs.set",{values:{Wide:.1}});
const changed=c.events("scene.changed").at(-1).data,errors=[];
for(const [method,params] of [["scene.skeleton",{}],["scene.geometry",{shape:"body"}]])
  errors.push((await c.request(method,{revision:scene.revision,...params})).error.code);
console.log(JSON.stringify({missing,bones:bones.nodes,matching:mesh.revision===scene.revision,
  later:changed.revision>scene.revision,errors}));
""")
        self.assertEqual(result["missing"], "noSkeleton")
        self.assertTrue(result["matching"] and result["later"])
        self.assertEqual(result["bones"], [{"block": 3, "name": "Tip"}])
        self.assertEqual(result["errors"], ["staleRevision"] * 2)

    def test_atomic_replacement_binds_revision_and_rolls_back_either_error(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const method='previews.morphs.batch';
const supported=(await c.request('host.info',{})).result.capabilities.includes(method);
const pair=(inputRevision,left,right,second=b)=>c.request(method,{inputRevision,
  updates:[{preview:a,values:left},{preview:second,values:right}]});
const snapshot=()=>JSON.stringify([...c.manager.items.values()].map(item=>
  [item.morphRevision,item.surface.bench.addon_morphs(),item.surface.bench.addon_geometry('body')]));
const first=await pair(4,{Wide:.25,Up:.5},{WolfOnly:.25});
if(first.error)throw Error(JSON.stringify(first.error));
const initial=snapshot(),eventCount=c.events('previews.changed').length;
const errors=[];
const reversed=await c.request(method,{inputRevision:3,updates:[{preview:b,values:{}},{preview:a,values:{}}]});
if(reversed.error?.code!=="staleRevision")throw Error("Swapping previews lost revision");
for(const args of [[5,{Wide:1},{Up:1}],[5,{Wide:1},{Wide:1e300}],[5,{Wide:1},{Wide:3e38}],
                   [5,{Wide:NaN},{}],[5,{},{},a],[4,{},{}],[3,{},{}],[0,{},{}]]) {
  errors.push((await pair(...args)).error?.code);
  if(snapshot()!==initial)throw Error('Invalid pair was partially published');
}
const target=c.manager.items.get(b).surface;
const refresh=target.refreshPositions;
target.refreshPositions=()=>{target.refreshPositions=refresh;throw Error("Cannot upload");};
errors.push((await pair(5,{Wide:1},{Wide:.5})).error?.code);
const rolledBack=snapshot()===initial && c.events('previews.changed').length===eventCount;
const next=await pair(5,{Wide:.75},{});
const fresh=c.events('previews.changed').slice(eventCount);
const changed=c.manager.items.get(a).surface.bench.addon_geometry('body').vertices[0];
const kept=snapshot();
await c.request('previews.close',{preview:b});
const closed=await pair(6,{Wide:1},{});
console.log(JSON.stringify({supported,first:first.result,next:next.result,errors,rolledBack,
  closed:closed.error?.code,kept:JSON.parse(kept)[0][0]===5 && JSON.stringify(JSON.parse(kept)[0])===JSON.stringify(JSON.parse(snapshot())[0]),
  fresh:fresh.map(row=>row.data.revision),changed,main:c.snapshot()===c.before}));
""")
        self.assertTrue(result["supported"] and result["rolledBack"] and result["kept"] and result["main"])
        self.assertEqual(result["errors"], ["invalidParams"] * 5 +
                         ["staleRevision", "staleRevision", "invalidParams", "operationFailed"])
        self.assertEqual(result["closed"], "unknownPreview")
        self.assertEqual(result["first"]["revision"], 4)
        self.assertEqual(result["next"]["revision"], 5)
        self.assertEqual(result["fresh"], [5, 5])
        self.assertEqual([row["values"] for row in result["next"]["updates"]], [{"Wide": .75}, {}])
        self.assertEqual(result["changed"], self.bench.addon_geometry("body")["vertices"][0] + .75)

    def test_authorization_reordering_does_not_overwrite_a_new_pair(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF),gate=deferred();
const send=(n)=>c.request('previews.morphs.batch',{inputRevision:n,updates:[
  {preview:a,values:{Wide:n}},{preview:b,values:{WolfOnly:n}}]});
c.registryHook=()=>{c.registryHook=null;return gate.promise;};
const older=send(1);
const fresh=await send(2);
gate.resolve();
const stale=await older;
console.log(JSON.stringify({error:stale.error?.code,revision:fresh.result?.revision,
  pair:[...c.manager.items.values()].map(({surface})=>surface.bench.sliders())}));
""")
        self.assertEqual(result, {"error": "staleRevision", "revision": 2,
                                  "pair": [{"Wide": 2}, {"WolfOnly": 2}]})

    def test_single_preview_refresh_failure_restores_state_and_allows_retry(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const baseline=await c.request('previews.morphs.batch',{inputRevision:3,
  updates:[{preview:a,values:{Wide:.25,Up:.5}},{preview:b,values:{WolfOnly:.25}}]});
if(baseline.error)throw Error(JSON.stringify(baseline.error));
const item=c.manager.items.get(a),surface=item.surface;
const snapshot=()=>JSON.stringify([...c.manager.items.values()].map(({morphRevision,surface})=>
  [morphRevision,surface.bench.addon_morphs(),surface.bench.addon_geometry('body')]));
const events=()=>c.events('previews.changed');
const failures=[],success=[];
for(const [method,params] of [['previews.morphs.set',{preview:a,values:{Wide:.75}}],
                             ['previews.morphs.reset',{preview:a}]]) {
  const before=snapshot(),count=events().length;
  for(const hook of ['refreshPositions','requestDraw']){
    const original=surface[hook];
    surface[hook]=()=>{surface[hook]=original;throw Error('injected upload failure');};
    failures.push((await c.request(method,params)).error?.code);
    if(snapshot()!==before||events().length!==count)throw Error('Failed '+method+' changed preview state');
  }
  const retry=await c.request(method,params);
  if(retry.error)throw Error(JSON.stringify(retry.error));
  success.push(retry.result.values);
  await c.request(method,params);
  if(events().length!==count+1||events().at(-1).data.method!==method||item.morphRevision!==3)
    throw Error('Single update changed revision or duplicate notification');
}
console.log(JSON.stringify({failures,success,other:c.manager.items.get(b).surface.bench.sliders(),main:c.snapshot()===c.before}));
""")
        self.assertEqual(result["failures"], ["operationFailed"] * 4)
        self.assertEqual(result["success"], [{"Wide": .75, "Up": .5}, {}])
        self.assertEqual(result["other"], {"WolfOnly": .25})
        self.assertTrue(result["main"])

    def test_model_targeting_geometry_and_reset_keep_other_and_main_unchanged(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const beforeB=(await c.request('previews.geometry',{preview:b,shape:'body'})).result;
await c.request('previews.morphs.set',{preview:a,values:{Wide:.25,Up:.5}});
const afterB=(await c.request('previews.geometry',{preview:b,shape:'body'})).result;
await c.request('previews.morphs.set',{preview:b,values:{Wide:.5}});
const aGeom=(await c.request('previews.geometry',{preview:a,shape:'body'})).result;
const bGeom=(await c.request('previews.geometry',{preview:b,shape:'body'})).result;
aGeom.baseVertices[0]=999;
const detached=(await c.request('previews.geometry',{preview:a,shape:'body'})).result.baseVertices[0]!==999;
const scene=(await c.request('previews.scene.get',{preview:b})).result;
const states=[(await c.request('previews.morphs.get',{preview:a})).result,(await c.request('previews.morphs.get',{preview:b})).result];
await c.request('previews.morphs.reset',{preview:a});
const reset=(await c.request('previews.morphs.get',{preview:a})).result;
console.log(JSON.stringify({states,reset,aGeom,bGeom,beforeB,afterB,detached,scene,mainUnchanged:c.before===c.snapshot(),changes:c.events('previews.changed').map(row=>row.data.method)}));
""")
        self.assertEqual(result["states"][0]["values"], {"Wide": 0.25, "Up": 0.5})
        self.assertEqual(result["states"][1]["values"], {"Wide": 0.5})
        self.assertEqual(result["reset"]["values"], {})
        self.assertEqual(result["beforeB"], result["afterB"])
        self.assertAlmostEqual(result["aGeom"]["vertices"][0], 0.25)
        self.assertAlmostEqual(result["bGeom"]["vertices"][0], 3.5)
        self.assertEqual(result["bGeom"]["vertices"][2], 3)
        self.assertTrue(result["detached"])
        self.assertTrue(result["scene"]["open"])
        self.assertTrue(result["mainUnchanged"])
        self.assertEqual(result["changes"], ["previews.create", "previews.create", "previews.morphs.set", "previews.morphs.set", "previews.morphs.reset"])

    def test_invalid_targets_shapes_and_morph_batches_are_atomic(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
await c.request('previews.morphs.set',{preview:a,values:{Wide:.25}});
const snapshot=()=>JSON.stringify([...c.manager.items.values()].map(item=>({geometry:item.surface.bench.addon_geometry('body'),morphs:item.surface.bench.addon_morphs(),view:item.surface.bench.addon_view()})));
const before=snapshot(),events=c.events('previews.changed').length,codes=[];
for(const [method,params] of [
 ['previews.morphs.get',{preview:'missing'}],['previews.geometry',{preview:a,shape:'missing'}],
 ['previews.morphs.set',{preview:a,values:{Wide:2,WolfOnly:1}}],['previews.morphs.set',{preview:b,values:{Up:1}}],
 ['previews.morphs.set',{preview:a,values:{Wide:NaN}}],['previews.morphs.set',{preview:a,values:{Wide:Infinity}}],
 ['previews.morphs.set',{preview:a,values:{Wide:1e300}}],['previews.morphs.set',{preview:a,values:{Wide:true}}],
 ['previews.morphs.set',{preview:a,values:[]}],['previews.view.set',{preview:a,yaw:21,visibleShapes:['missing']}],
 ['previews.view.set',{preview:a,pan:[1e308,0]}],['previews.view.set',{preview:a,pitch:false}],
 ['previews.morphs.reset',{preview:a,extra:true}]
]){const reply=await c.request(method,params);codes.push(reply.error?.code);if(snapshot()!==before)throw Error('invalid batch changed a preview');}
console.log(JSON.stringify({codes,unchanged:before===snapshot(),noEvents:events===c.events('previews.changed').length,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["codes"], ["unknownPreview", "unknownShape"] + ["invalidParams"] * 11)
        self.assertTrue(result["unchanged"])
        self.assertTrue(result["noEvents"])
        self.assertTrue(result["mainUnchanged"])

    def test_staged_replacements_keep_both_screen_positions_and_counterpart_state(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
await c.request('previews.morphs.set',{preview:b,values:{Wide:.5,WolfOnly:.25}});
await c.request('previews.view.set',{preview:b,yaw:31,pitch:10,zoom:2,pan:[3,4]});
const kept=c.manager.target(b).surface,old=c.manager.target(a).surface;
const wolf=JSON.stringify({m:kept.bench.addon_morphs(),v:kept.bench.addon_view(),g:kept.bench.addon_geometry('body')});
const next=(await c.request('previews.create',{name:HUMAN,before:a})).result.preview;
const replacement=c.manager.target(next).surface;
const staged=c.manager.stage.children.map(node=>node===replacement.element?'new-human':node===old.element?'old-human':'wolf');
await c.request('previews.close',{preview:a});
const afterHuman=c.manager.stage.children.map(node=>node===replacement.element?'human':'wolf');
const wolf2=(await c.request('previews.create',{name:WOLF,before:b})).result.preview;
const replacementWolf=c.manager.target(wolf2).surface;
const beforeWolfClose=c.manager.stage.children.map(node=>node===replacement.element?'human':node===replacementWolf.element?'new-wolf':'old-wolf');
await c.request('previews.close',{preview:b});
const final=c.manager.stage.children.map(node=>node===replacement.element?'human':'wolf');
console.log(JSON.stringify({staged,afterHuman,beforeWolfClose,final,
  kept:!kept.disposed||kept.disposals===1,
  untouchedBeforeClose:wolf===JSON.stringify({m:kept.bench.addon_morphs(),v:kept.bench.addon_view(),g:kept.bench.addon_geometry('body')}),
  newHuman:replacement.bench.addon_morphs().values,newWolf:replacementWolf.bench.addon_morphs().values,
  mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["staged"], ["new-human", "old-human", "wolf"])
        self.assertEqual(result["afterHuman"], ["human", "wolf"])
        self.assertEqual(result["beforeWolfClose"], ["human", "new-wolf", "old-wolf"])
        self.assertEqual(result["final"], ["human", "wolf"])
        self.assertTrue(result["kept"])
        self.assertTrue(result["untouchedBeforeClose"])
        self.assertEqual(result["newHuman"], {})
        self.assertEqual(result["newWolf"], {})
        self.assertTrue(result["mainUnchanged"])

    def test_before_requires_a_live_owned_handle_and_absence_still_appends(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const before=JSON.stringify([...c.manager.items.values()].map(item=>({id:item.id,m:item.surface.bench.addon_morphs(),v:item.surface.bench.addon_view()})));
const loads=c.requests.filter(path=>path.startsWith('/api/preview-payload?')).length,codes=[];
for(const anchor of [null,true,1,{},[],'','missing','foreign-frame-preview'])
  codes.push((await c.request('previews.create',{name:HUMAN,before:anchor})).error?.code);
const preserved=before===JSON.stringify([...c.manager.items.values()].map(item=>({id:item.id,m:item.surface.bench.addon_morphs(),v:item.surface.bench.addon_view()})));
const rejectedBeforeLoad=loads===c.requests.filter(path=>path.startsWith('/api/preview-payload?')).length;
await c.request('previews.close',{preview:a});
const retired=(await c.request('previews.create',{name:HUMAN,before:a})).error?.code;
const appended=await c.create(HUMAN),order=c.manager.stage.children.map(node=>node===c.manager.target(b).surface.element?'wolf':'appended');
const flag=(await c.request('host.info')).result.capabilities.includes('previews.create.before');
const notAMethod=(await c.request('previews.create.before',{})).error?.code;
console.log(JSON.stringify({codes,preserved,rejectedBeforeLoad,retired,order,flag,notAMethod,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["codes"], ["invalidParams"] * 6 + ["unknownPreview"] * 2)
        self.assertTrue(result["preserved"])
        self.assertTrue(result["rejectedBeforeLoad"])
        self.assertEqual(result["retired"], "unknownPreview")
        self.assertEqual(result["order"], ["wolf", "appended"])
        self.assertTrue(result["flag"])
        self.assertEqual(result["notAMethod"], "unknownMethod")
        self.assertTrue(result["mainUnchanged"])

    def test_closing_anchor_during_load_rejects_candidate_without_touching_counterpart(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF),gate=deferred(),started=deferred();
const counterpart=c.manager.target(b).surface,snapshot=JSON.stringify(counterpart.bench.addon_scene());
c.load=async()=>{started.resolve();return gate.promise;};
const pending=c.request('previews.create',{name:HUMAN,before:a});await started.promise;
await c.request('previews.close',{preview:a});gate.resolve(DATA);const reply=await pending;
console.log(JSON.stringify({code:reply.error?.code,items:[...c.manager.items.keys()],surfaces:surfaces.length,
  pending:c.manager.pending.size,stage:c.manager.stage.children.length,
  sameCounterpart:c.manager.target(b).surface===counterpart&&!counterpart.disposed,
  unchanged:snapshot===JSON.stringify(counterpart.bench.addon_scene()),b,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["code"], "unknownPreview")
        self.assertEqual(result["items"], [result["b"]])
        self.assertEqual(result["surfaces"], 2)
        self.assertEqual(result["pending"], 0)
        self.assertEqual(result["stage"], 1)
        self.assertTrue(result["sameCounterpart"])
        self.assertTrue(result["unchanged"])
        self.assertTrue(result["mainUnchanged"])

    def test_anchor_closed_during_surface_construction_rolls_back_only_new_surface(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF),counterpart=c.manager.target(b).surface;
surfaceHook=()=>c.manager.close(a);
const reply=await c.request('previews.create',{name:HUMAN,before:a});
console.log(JSON.stringify({code:reply.error?.code,items:[...c.manager.items.keys()],b,
  pending:c.manager.pending.size,stage:c.manager.stage.children.length,
  counterpart:!counterpart.disposed,disposed:surfaces.map(surface=>surface.disposed),
  created:c.events('previews.changed').filter(row=>row.data.method==='previews.create').length,
  mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["code"], "unknownPreview")
        self.assertEqual(result["items"], [result["b"]])
        self.assertEqual(result["pending"], 0)
        self.assertEqual(result["stage"], 1)
        self.assertTrue(result["counterpart"])
        self.assertEqual(result["disposed"], [True, False, True])
        self.assertEqual(result["created"], 2)
        self.assertTrue(result["mainUnchanged"])

    def test_orientation_link_uses_canonical_angles_without_pan_zoom_or_echoes(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
const view=async(preview)=>(await c.request('previews.view.get',{preview})).result.state;
await c.request('previews.view.set',{preview:a,yaw:31.125,pitch:21.25,zoom:2,pan:[3,4]});
await c.request('previews.view.set',{preview:b,yaw:151,pitch:-9,zoom:4,pan:[10,20]});
c.messages.length=0;
const linked=(await c.request('previews.link',{previews:[a,b],properties:['orientation']})).result;
const initial=[await view(a),await view(b)];
await c.request('previews.view.set',{preview:b,yaw:450,pitch:200});
const canonical=[await view(a),await view(b)],beforeNoop=c.events('previews.view.changed').length;
await c.request('previews.view.set',{preview:a,yaw:90,pitch:89});
await c.request('previews.view.set',{preview:b,yaw:90,pitch:89});
const noEcho=c.events('previews.view.changed').length===beforeNoop;
c.manager.target(a).surface.invoke('orbit',5,-2);
const fromA=[await view(a),await view(b)];
c.manager.target(b).surface.invoke('orbit',-7,-3);
const fromB=[await view(a),await view(b)];
await c.request('previews.view.set',{preview:a,zoom:3,pan:[7,8]});
const separate=[await view(a),await view(b)],events=c.events('previews.view.changed').map(row=>row.data);
console.log(JSON.stringify({a,b,linked,initial,canonical,fromA,fromB,separate,noEcho,events,mainUnchanged:c.before===c.snapshot()}));
""")
        a, b = result["a"], result["b"]
        self.assertEqual(result["linked"], {"previews": [a, b], "properties": ["orientation"]})
        for row in result["initial"]:
            self.assertEqual([row["yaw"], row["pitch"]], [31.125, 21.25])
        for row in result["canonical"]:
            self.assertEqual([row["yaw"], row["pitch"]], [90, 89])
        for rows in (result["fromA"], result["fromB"]):
            self.assertEqual([rows[0]["yaw"], rows[0]["pitch"]], [rows[1]["yaw"], rows[1]["pitch"]])
        self.assertEqual(result["separate"][0]["pan"], [7, 8])
        self.assertEqual(result["separate"][1]["pan"], [10, 20])
        self.assertEqual([row["zoom"] for row in result["separate"]], [3, 4])
        self.assertTrue(result["noEcho"])
        self.assertTrue(result["mainUnchanged"])
        self.assertEqual(len(result["events"]), 8)
        for preview in (a, b):
            revisions = [row["revision"] for row in result["events"] if row["preview"] == preview]
            self.assertEqual(revisions, list(range(revisions[0], revisions[0] + len(revisions))))
        self.assertTrue(any(row["preview"] == a and row["source"] == b for row in result["events"]))
        self.assertTrue(any(row["preview"] == b and row["source"] == a for row in result["events"]))

    def test_invalid_links_preserve_group_then_unlink_and_close_restore_stage(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),b=await c.create(WOLF);
await c.request('previews.link',{previews:[a,b],properties:['orientation']});
const links=JSON.stringify([...c.manager.links]),codes=[];
for(const params of [{previews:[a,a],properties:['orientation']},{previews:[a,'missing'],properties:['orientation']},{previews:[a,b],properties:['zoom']},{previews:[a],properties:['orientation']},{previews:[a,b],properties:['orientation','pan']}]){
 const reply=await c.request('previews.link',params);codes.push(reply.error?.code);if(JSON.stringify([...c.manager.links])!==links)throw Error('invalid link replaced group');
}
const listed=(await c.request('previews.list')).result;
const unlinked=(await c.request('previews.unlink')).result;
const aBefore=c.manager.target(a).surface.bench.addon_view();c.manager.target(b).surface.invoke('orbit',7,3);
const independent=JSON.stringify(aBefore)===JSON.stringify(c.manager.target(a).surface.bench.addon_view());
await c.request('previews.link',{previews:[a,b],properties:['orientation']});
await c.request('previews.close',{preview:a});const remaining=(await c.request('previews.list')).result;
const firstClose={links:c.manager.links.size,stage:!!c.manager.stage,active:c.host.app.previewStageActive,modelPanelVisible:!modelPanel.hidden};
const closedReply=await c.request('previews.close',{preview:a});
await c.request('previews.close',{preview:b});
console.log(JSON.stringify({a,b,codes,listed,unlinked,independent,remaining,firstClose,closedCode:closedReply.error?.code,
 clean:surfaces.every(item=>item.disposed&&item.disposals===1),stage:c.manager.stage,active:c.host.app.previewStageActive,
 children:viewport.children.length,hidden:[mainCanvas.hidden,alreadyHidden.hidden,modelPanel.hidden],mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["codes"], ["invalidParams", "unknownPreview", "invalidParams", "invalidParams", "invalidParams"])
        self.assertEqual(len(result["listed"]["previews"]), 2)
        self.assertEqual(result["unlinked"], {"previews": [], "properties": []})
        self.assertTrue(result["independent"])
        self.assertEqual(result["remaining"]["previews"], [{"preview": result["b"], "name": "meshes/wolf/body_0.nif"}])
        self.assertEqual(result["firstClose"], {"links": 0, "stage": True, "active": True, "modelPanelVisible": True})
        self.assertEqual(result["closedCode"], "unknownPreview")
        self.assertTrue(result["clean"])
        self.assertIsNone(result["stage"])
        self.assertFalse(result["active"])
        self.assertEqual(result["children"], 2)
        self.assertEqual(result["hidden"], [False, True, False])
        self.assertTrue(result["mainUnchanged"])

    def test_pending_loads_count_toward_limit_and_failure_preserves_existing(self):
        result = self.run_js(r"""
const c=setup();c.main.settings.addonMaxPreviews=2;
const a=await c.create(HUMAN),gate=deferred(),started=deferred();
const before=JSON.stringify(c.manager.target(a).surface.bench.addon_scene());
c.load=async()=>{started.resolve();return gate.promise;};
const pending=c.request('previews.create',{name:WOLF});await started.promise;
const limited=await c.request('previews.create',{name:HUMAN});
const counts=[c.manager.items.size,c.manager.pending.size];
gate.reject(Object.assign(Error('failed test load'),{code:'operationFailed'}));const failed=await pending;
c.load=null;const b=await c.create(WOLF);
console.log(JSON.stringify({codes:[limited.error?.code,failed.error?.code],counts,after:[c.manager.items.size,c.manager.pending.size],
 original:before===JSON.stringify(c.manager.target(a).surface.bench.addon_scene()),a,b,surfaces:surfaces.length,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["codes"], ["previewLimit", "operationFailed"])
        self.assertEqual(result["counts"], [1, 1])
        self.assertEqual(result["after"], [2, 0])
        self.assertEqual(result["surfaces"], 2)
        self.assertTrue(result["original"])
        self.assertTrue(result["mainUnchanged"])

    def test_timeout_budget_has_no_late_surface_or_main_change(self):
        result = self.run_js(r"""
const c=setup();c.main.settings.addonPreviewLoadTimeoutMs=100;
const gate=deferred(),started=deferred();let signal;
c.load=async(name,currentSignal)=>{signal=currentSignal;started.resolve();return gate.promise;};
const pending=c.request('previews.create',{name:HUMAN});await started.promise;
const reply=await pending;gate.resolve(DATA);await delay(10);
console.log(JSON.stringify({code:reply.error?.code,aborted:signal.aborted,items:c.manager.items.size,pending:c.manager.pending.size,
 surfaces:surfaces.length,stage:c.manager.stage,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["code"], "previewTimeout")
        self.assertTrue(result["aborted"])
        self.assertEqual([result["items"], result["pending"], result["surfaces"]], [0, 0, 0])
        self.assertIsNone(result["stage"])
        self.assertTrue(result["mainUnchanged"])

    def test_authorization_time_counts_in_create_budget(self):
        result = self.run_js(r"""
const c=setup();c.main.settings.addonPreviewLoadTimeoutMs=10;c.registryHook=()=>delay(25);
const reply=await c.request('previews.create',{name:HUMAN});
console.log(JSON.stringify({code:reply.error?.code,loads:c.requests.filter(path=>path.startsWith('/api/preview-payload?')).length,
 items:c.manager.items.size,pending:c.manager.pending.size,surfaces:surfaces.length,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertEqual(result["code"], "previewTimeout")
        self.assertEqual([result["loads"], result["items"], result["pending"], result["surfaces"]], [0, 0, 0, 0])
        self.assertTrue(result["mainUnchanged"])

    def test_frame_close_cancels_pending_and_old_frame_cannot_reuse_handles(self):
        result = self.run_js(r"""
const c=setup(),a=await c.create(HUMAN),gate=deferred(),started=deferred();
c.load=async()=>{started.resolve();return gate.promise;};
const pending=c.request('previews.create',{name:WOLF});await started.promise;
const repliesBefore=c.messages.filter(row=>row.type==='morphbench-addon:response').length;
c.host.destroyFrame();gate.resolve(input.other);const reply=await pending;await delay(5);
const oldIgnored=reply===undefined&&c.messages.filter(row=>row.type==='morphbench-addon:response').length===repliesBefore;
const source2={postMessage:(value)=>c.messages.push(clone(value))};c.host.frame={contentWindow:source2,remove(){}};c.host.generation='generation-2';c.generation='generation-2';
const requestsBefore=c.requests.length;await c.request('previews.list',{},c.source);
const forged=await c.request('previews.morphs.get',{preview:a},source2);
console.log(JSON.stringify({oldIgnored,noOldRegistryRequest:c.requests.length===requestsBefore+1,forgedCode:forged.error?.code,
 items:c.manager.items.size,pending:c.manager.pending.size,surfaces:surfaces.length,disposed:surfaces.every(item=>item.disposed),
 stage:c.manager.stage,active:c.host.app.previewStageActive,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertTrue(result["oldIgnored"])
        self.assertTrue(result["noOldRegistryRequest"])
        self.assertEqual(result["forgedCode"], "unknownPreview")
        self.assertEqual([result["items"], result["pending"], result["surfaces"]], [0, 0, 1])
        self.assertTrue(result["disposed"])
        self.assertIsNone(result["stage"])
        self.assertFalse(result["active"])
        self.assertTrue(result["mainUnchanged"])

    def test_postload_disable_or_replacement_closes_before_surface_publish(self):
        for changed, code in (("disabled", "disabled"), ("generation", "staleGeneration")):
            with self.subTest(change=changed):
                result = self.run_js(r"""
const c=setup();await c.create(HUMAN);
c.load=async()=>{CHANGE;return input.other;};
const reply=await c.request('previews.create',{name:WOLF});
console.log(JSON.stringify({code:reply.error?.code,closed:c.host.frame===null,items:c.manager.items.size,pending:c.manager.pending.size,
 surfaces:surfaces.length,disposed:surfaces.every(item=>item.disposed),stage:c.manager.stage,mainUnchanged:c.before===c.snapshot()}));
""".replace("CHANGE", "c.enabled=false" if changed == "disabled" else "c.generation='generation-2'"))
                self.assertEqual(result["code"], code)
                self.assertTrue(result["closed"])
                self.assertEqual([result["items"], result["pending"], result["surfaces"]], [0, 0, 1])
                self.assertTrue(result["disposed"])
                self.assertIsNone(result["stage"])
                self.assertTrue(result["mainUnchanged"])

    def test_frame_destroyed_during_surface_construction_disposes_late_surface(self):
        result = self.run_js(r"""
const c=setup();surfaceHook=()=>c.host.destroyFrame();
const reply=await c.request('previews.create',{name:HUMAN});await delay(5);
console.log(JSON.stringify({ignored:reply===undefined,items:c.manager.items.size,pending:c.manager.pending.size,
 disposed:surfaces.every(item=>item.disposed),surfaces:surfaces.length,stage:c.manager.stage,active:c.host.app.previewStageActive,mainUnchanged:c.before===c.snapshot()}));
""")
        self.assertTrue(result["ignored"])
        self.assertEqual([result["items"], result["pending"], result["surfaces"]], [0, 0, 1])
        self.assertTrue(result["disposed"])
        self.assertIsNone(result["stage"])
        self.assertFalse(result["active"])
        self.assertTrue(result["mainUnchanged"])

    def test_sparse_field_transactions_and_python_replay(self):
        from morphbench.morphs.fields import preview_source
        import numpy as np
        self.bench.model.source_sha256 = "a"*64
        self.bench.morph_set.source_sha256 = "b"*64
        self.payload["fieldSource"] = preview_source(self.bench.model, self.bench.morph_set)
        result = self.run_js(r"""
const assert=require("node:assert/strict"),c=setup(),a=await c.create(HUMAN),b=await c.create(HUMAN);
const previews=[a,b],values={Up:1},updates=previews.map(preview=>({preview,values}));
const info=(await c.request("host.info")).result;
assert(info.capabilities.includes("previews.fields.apply"));
const snap=async (args={})=>c.request("previews.snapshot",{previews,include:["geometry","morphs","view"],...args});
await c.request("previews.morphs.batch",{inputRevision:42,updates});
const initial=(await snap({inputRevision:42})).result;
const field=(action,args)=>c.request("previews.fields."+action,{preview:b,revision:c.manager.revision,...args});
const pair={shape:"body",morph:"Up"};
const original=(await field("get",pair)).result;
assert(original.indices.length>0);
assert.equal(original.deltas[2],1);
assert(info.capabilities.includes("previews.fields.getMany"));
const fur={shape:"fur",morph:"Up"},pairs=[fur,pair];
const many=async(args={})=>field("getMany",{fields:pairs,...args});
const copy=(await many()).result;
assert.equal(copy.preview,b);
assert.equal(copy.revision,initial.revision);
assert.deepEqual(copy.fields.map(x=>x.shape),["fur","body"]);
assert.deepEqual(copy.fields[1].indices,original.indices);
copy.fields[1].indices[0]=333;
copy.fields[1].deltas[2]=42;
assert.deepEqual((await field("get",pair)).result,original);
for(const args of [
  {fields:[]},{fields:[pair,pair]},{fields:[pair,null]},{fields:[pair,{...fur,morph:"missing"}]},
  {fields:[pair,{...fur,extra:1}]},{fields:[pair,{...fur,shape:"absent"}]},
  {fields:new Array(2)},{fields:new Array(info.fieldLimits.maxFields+1).fill(pair)},
  {source:null},{revision:undefined}
]){
  const response=await many(args);
  assert(response.error && !response.result);
}
assert.deepEqual((await snap({inputRevision:42})).result,initial);
const outOfOrder={indices:Uint32Array.of(3,1,2),offsets:Float32Array.of(1,2,3,4,5,6,0,0,0),count:3};
assert.deepEqual(sparseField(outOfOrder),{indices:[1,3],deltas:[4,5,6,1,2,3]});
assert.deepEqual([...outOfOrder.indices],[3,1,2]);
const at=original.indices[0],doubled={...pair,indices:[at],deltas:[0,0,2]};
const batch=[doubled,{...doubled,shape:"fur",deltas:[0,0,3]}];
for(const row of [
  {indices:[at,at],deltas:Array(6).fill(0)},{indices:[2,1],deltas:Array(6).fill(0)},
  {indices:[-1]},{indices:[.2]},{indices:[original.vertexCount]},{indices:new Array(1)},
  {deltas:[1,2]},{deltas:[1,2,3,4]},{deltas:[1,2,"0"]},{deltas:[1,2,NaN]},
  {deltas:[1,2,Infinity]},{deltas:[1,2,1e42]},{shape:"missing"},{morph:"typo"},
  {morph:"Up",create:true},{create:1},{unknown:true}
]){
  const r=await field("apply",{updates:[batch[0],{...batch[1],...row}]});
  assert(r.error,JSON.stringify(row));
  assert.deepEqual((await snap({inputRevision:42})).result,initial);
}
assert((await field("apply",{updates:[doubled,doubled]})).error);
assert((await field("apply",{updates:Array(info.fieldLimits.maxFields+1).fill(doubled)})).error);
const surface=c.manager.target(b).surface;
surface.draw=()=>{throw Error("GPU failure");};
assert((await field("apply",{updates:batch})).error);
delete surface.draw;
assert.deepEqual((await snap({inputRevision:42})).result,initial);
assert.deepEqual((await field("get",pair)).result,original);
const applied=(await field("apply",{updates:batch})).result;
assert.equal(applied.revision,initial.revision+1);
assert.equal((await field("reset",{revision:initial.revision})).error.code,"staleRevision");
assert.equal((await snap({inputRevision:42})).error.code,"staleRevision");
assert.equal((await snap({revision:initial.revision})).error.code,"staleRevision");
const after=(await snap()).result;
assert.deepEqual(after.previews[0].shapes,initial.previews[0].shapes);
assert.deepEqual(after.previews[1].view,initial.previews[1].view);
assert.deepEqual(after.previews[1].morphs.values,values);
const right=after.previews[1],body=right.shapes.find(s=>s.name==="body");
assert.equal(body.vertices[at*3+2]-body.baseVertices[at*3+2],2);
assert.equal((await field("get",{...pair,source:"base"})).result.deltas[2],1);
assert.equal((await field("get",pair)).result.deltas[2],2);
assert.deepEqual((await many()).result.fields.map(row=>row.deltas[2]),[3,2]);
assert.equal((await many({source:"base"})).result.fields[1].deltas[2],1);
assert.equal((await many({revision:initial.revision})).error.code,"staleRevision");
const fieldsOwner=c.manager.target(b).fields;
const stored=fieldsOwner.edits.get(fieldsOwner.key("body","Up")).field;
const count=stored.count;
stored.count=info.fieldLimits.maxVertices;
try{assert.equal((await many()).error.code,"limitExceeded");}finally{stored.count=count;}
await field("apply",doubled);
assert.deepEqual((await snap()).result.previews[1].shapes,right.shapes);
await field("apply",{...doubled,morph:"New",create:true});
assert(!Object.hasOwn((await snap()).result.previews[1].morphs.values,"New"));
const exported=(await field("recipe",{})).result;
await c.request("previews.morphs.reset",{preview:b});
assert.equal((await field("get",pair)).result.deltas[2],2);
await field("reset",pair);
assert.equal((await field("get",pair)).result.deltas[2],1);
assert.equal((await field("get",{...pair,shape:"fur"})).result.deltas[2],3);
await field("reset",{});
assert((await field("get",{...pair,morph:"New"})).error);
await c.request("previews.morphs.batch",{inputRevision:43,updates});
assert.deepEqual((await snap()).result.previews[1].shapes,initial.previews[1].shapes);
assert.equal(c.before,c.snapshot());
await c.request("previews.close",{preview:b});
assert.equal((await field("get",pair)).error.code,"unknownPreview");
console.log(JSON.stringify({at,recipe:exported.recipe}));
""")
        editor = self.bench.field_editor()
        editor.check_files = lambda: None  # synthetic in-memory model
        editor.replay(result["recipe"])
        np.testing.assert_equal(editor.delta("body", "New")[result["at"]], [0, 0, 2])
        np.testing.assert_equal(editor.delta("fur", "Up")[result["at"]], [0, 0, 3])

    def test_capabilities_limits_and_legacy_targets_keep_original_contract(self):
        result = self.run_js(r"""
const c=setup(),info=(await c.request('host.info')).result,a=await c.create(HUMAN),b=await c.create(WOLF);
const before=JSON.stringify([...c.manager.items.values()].map(item=>({m:item.surface.bench.addon_morphs(),v:item.surface.bench.addon_view()})));
await c.request('morphs.set',{values:{Wide:.5}});await c.request('view.set',{yaw:31,zoom:2});
const changed=c.snapshot(),bad=await c.request('morphs.set',{values:{Wide:3},preview:a});
const aliases=[await c.request('previews.create',{name:'human'}),await c.request('previews.create',{name:HUMAN.toUpperCase()})];
const incompatible=await c.request('previews.list',{},c.source,{apiVersion:2});
console.log(JSON.stringify({info,mainMorphs:c.main.addon_morphs(),mainView:c.main.addon_view(),unchanged:before===JSON.stringify([...c.manager.items.values()].map(item=>({m:item.surface.bench.addon_morphs(),v:item.surface.bench.addon_view()}))),
 badCode:bad.error?.code,mainBatchAtomic:changed===c.snapshot(),aliasCodes:aliases.map(row=>row.error?.code),apiCode:incompatible.error?.code,mainCalls:c.mainCalls}));
""")
        self.assertEqual(result["info"]["apiVersion"], 1)
        self.assertEqual(result["info"]["previewLimits"], {"maxPreviews": 4, "loadTimeoutMs": 8000})
        for name in ("previews.create", "previews.close", "previews.list", "previews.scene.get", "previews.geometry",
                     "previews.morphs.get", "previews.morphs.set", "previews.morphs.reset", "previews.view.get",
                     "previews.view.set", "previews.link", "previews.unlink", "models.open", "morphs.set", "view.set"):
            self.assertIn(name, result["info"]["capabilities"])
        self.assertEqual(result["mainMorphs"]["values"], {"Wide": 0.5})
        self.assertEqual(result["mainView"]["state"]["yaw"], 31)
        self.assertTrue(result["unchanged"])
        self.assertTrue(result["mainBatchAtomic"])
        self.assertEqual(result["badCode"], "invalidParams")
        self.assertEqual(result["aliasCodes"], ["operationFailed", "operationFailed"])
        self.assertEqual(result["apiCode"], "incompatibleApi")
        self.assertEqual(result["mainCalls"], ["addon_set_morphs", "addon_set_view"])


if __name__ == "__main__":
    common.main()
