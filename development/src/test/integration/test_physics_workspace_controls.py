"""Contact preview weight is explicit, replayable and atomic across Python/browser."""
from pathlib import Path
import tempfile
import unittest

import common
from presenters.physics_document import parse_document
from presenters.web import WebPage
from browser_host import run_browser
from test_workspace_integration import action, make_bench


class TestCombinedPhysics(unittest.TestCase):
    def test_distinct_body_and_node_frames_coincide_in_world_and_in_the_overlay(self):
        import numpy as np
        from test_colliders import body, cap, rig
        from test_physics_workspace import XML

        with tempfile.TemporaryDirectory() as folder:
            b = common.MorphBench(common.config(folder, collidersFollowParts=False))
            # Hand-computed: node(x,y,z) = (10-2y,20+2x,30+2z).
            # The ragdoll body has a different rotation, translation and scale.
            node = np.array([[0, -2, 0, 10], [2, 0, 0, 20], [0, 0, 2, 30], [0, 0, 0, 1]], np.float32)
            b.rig = rig(body("Anchor", cap("Anchor", p1=(0, 0, -2), p2=(0, 0, 2))), matrices={"Anchor": node})
            b.rig.body_matrices["Anchor"] = np.array(
                [[0, 0, 1, 8], [0, 1, 0, 22], [-1, 0, 0, 36], [0, 0, 0, 1]], np.float32)
            b.collider_select("Anchor", 0)
            b.workspace_mode("colliders")
            txt = "[Anchor]\r\n0,1,2,1 & 0,-1,2,2 | 2,3,4,1 & 2,1,4,2\r\n[Missing]\r\n5,5,5,1\r\n"
            b.physics_replace(parse_document("cbpc", txt))
            b.physics_replace(parse_document("fsmp", XML))
            b.physics_weight(50)
            contact, missing = b.physics_envelopes("cbpc")["records"]
            joint = b.physics_envelopes("fsmp")["records"][0]
            self.assertEqual(contact["world_endpoints"], [[6, 22, 36, 2], [10, 22, 36, 4]])
            self.assertIsNone(missing["world_endpoints"])
            self.assertEqual(joint["world_origin"], [6, 22, 36])
            self.assertEqual(joint["world_axes"], [[0, 2, 0], [-2, 0, 0], [0, 0, 2]])
            result = run_browser(self, folder, WebPage(b).payload(), r"""
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\n;input.EditorPanel=EditorPanel;');
const bench=new BenchMirror(DATA);
document.createElementNS=()=>({style:{},setAttribute(k,v){this[k]=v;},appendChild(){},addEventListener(){}});
const panel=Object.assign(Object.create(input.EditorPanel.prototype),{bench,groups:{value:''},
  overlay:{appendChild(e){nodes.push(e);}},projection:()=>({centre:[0,0,0],width:100,height:200,
    scale:2,basis:{right:[1,0,0],up:[0,0,1]}})});
let nodes=[],builds=0;
const compute=bench.physics_envelopes.bind(bench);
bench.physics_envelopes=(...args)=>{builds++;return compute(...args);};
const draw=()=>{
 nodes=[];panel.drawOverlay();
 const points=k=>nodes.filter(e=>e['data-points']===k);
 return {havok:points('havok').map(p=>[+p.cx,+p.cy]),cbpc:points('cbpc')[0]?.d,fsmp:points('fsmp')[0]?.d};
};
const overlap=draw(), repeated=draw();
panel.app={addons:{guides:[{index:3,center:[6,22,36],radius:2}]}};
const guided=draw(),guide=nodes.find(e=>e["data-plugin-guide"]==="3");
panel.app.addons.guides=[];
draw();
const removed=!nodes.some(e=>e["data-plugin-guide"]!==undefined);
const visible=[];
for(let mask=0;mask<8;mask++){
 ['havok','cbpc','fsmp'].forEach((k,i)=>bench.physics_visible(k,!!(mask&(1<<i))));
 const view=draw();
 visible.push([view.havok.length>0,!!view.cbpc,!!view.fsmp]);
}
const cached=builds;
bench.physics_weight(0);
const low=draw();
bench.physics_weight(100);
const high=draw();
console.log(JSON.stringify({overlap,repeated,visible,cached,builds,low,high,guided,guide,removed}));
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result["overlap"], result["repeated"])
            self.assertEqual(result["overlap"], result["guided"])
            self.assertEqual([float(result["guide"][k]) for k in ("cx", "cy", "rx", "ry")], [62, 28, 4, 4])
            self.assertTrue(result["removed"])
            self.assertEqual(result["overlap"]["havok"], [[62, 28], [70, 28]])
            self.assertEqual(result["overlap"]["cbpc"], "M62 28h0M70 28h0")
            self.assertTrue(result["overlap"]["fsmp"].startswith("M62 28m"))
            self.assertEqual(result["visible"], [[bool(n & bit) for bit in (1, 2, 4)] for n in range(8)])
            self.assertEqual((result["cached"], result["builds"]), (2, 4))
            self.assertEqual(result["low"]["cbpc"], "M66 32h0M74 32h0")
            self.assertEqual(result["high"]["cbpc"], "M58 24h0M66 24h0")

    def test_combined_recipe_keeps_same_named_fields_separate_and_failure_is_atomic(self):
        from test_physics_workspace import XML
        txt = "\ufeff[Anchor]\r\n0,1,2,1 # preserve\r\n"
        xml = parse_document("fsmp", XML, source_name="Motion.xml")
        cbpc = parse_document("cbpc", txt, source_name="Touch.txt")
        with tempfile.TemporaryDirectory() as folder:
            b = common.MorphBench(common.config(folder))
            result = run_browser(self, folder, WebPage(b).payload(), r"""
const bench=new BenchMirror(DATA);
for(const [doc,value] of [[input.xml,3],[input.cbpc,8]]) {
  bench.physics_replace(doc);bench.physics_set('f0',value);
}
bench.workspace_mode('physics','fsmp');
bench.physics_visible('havok',false);bench.physics_visible('cbpc',false);
bench.physics_weight(42);
const recipe=JSON.parse(JSON.stringify(bench.workspace_recipe()));
const fresh=new BenchMirror(DATA);
fresh.workspace_replay(recipe.actions,recipe.physicsView);
const before=JSON.stringify(fresh.workspace_recipe());
const unchanged=[];
for(const bad of [
  {...recipe,physicsView:{...recipe.physicsView,layers:{havok:false}}},
  {...recipe,actions:recipe.actions.concat({method:'physics_set',args:['missing',9]})},
  {actions:[{method:'physics_set',args:['f0',5]},{method:'physics_replace',args:[input.cbpc]},
            {method:'physics_set',args:['f0',6]},{method:'physics_weight',args:[101]}]}
]){
  try{fresh.workspace_replay(bad.actions,bad.physicsView);unchanged.push(false);}
  catch(_){unchanged.push(before===JSON.stringify(fresh.workspace_recipe()));}
}
const actual=[fresh.physics_export('cbpc'),fresh.physics_export('fsmp')];
const restored=fresh.workspace_recipe();
fresh.physics_replace(input.xml);
const retained=fresh.physics_export('cbpc');
const single=new BenchMirror(DATA);single.physics_replace(input.xml);
const saved=single.workspace_recipe();
fresh.workspace_replay(saved.actions,saved.physicsView);
console.log(JSON.stringify({recipe,restored,unchanged,actual,retained,cleared:fresh.physics_state('cbpc').document}));
""", xml=xml, cbpc=cbpc)
            self.assertEqual(result["restored"], result["recipe"])
            self.assertEqual(result["unchanged"], [True] * 3)
            self.assertIsNone(result["cleared"])
            expected = [txt.replace("0,1,2", "8,1,2"), XML.replace("<mass>0", "<mass>3")]
            self.assertEqual(result["actual"], expected)
            self.assertEqual(result["retained"], expected[0])
            actions = b.workspace_actions(result["recipe"])
            b.workspace_replay(actions)
            self.assertEqual(b.physics_kind(), "fsmp")
            self.assertEqual(b.physics_state("cbpc")["previewWeight"], 42)
            with self.assertRaises(ValueError):
                b.workspace_replay(actions + [action("physics_set", "missing", 4)])
            self.assertEqual([b.physics_export(k) for k in ("cbpc", "fsmp")], expected)
            self.assertEqual(b.physics_export(), expected[1])
            b.cfg._values["workspaceActionLimit"] = len(actions)
            with self.assertRaises(ValueError):
                b.physics_set("f1", 5)
            self.assertEqual(b.physics_export(), expected[1])


class TestPhysicsWeight(unittest.TestCase):
    def test_fsmp_export_and_preview_use_the_same_provider_float32_boundary(self):
        source = ('<system><generic-constraint bodyA="A" bodyB="B">'
                  '<linearLowerLimit x="1" y="0" z="0"/>'
                  '<linearUpperLimit x="2" y="0" z="0"/>'
                  '</generic-constraint></system>')
        document = parse_document("fsmp", source)
        upper_x = next(field["id"] for field in document["fields"] if field["label"] == "linearUpperLimit.x")
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            bench.physics_replace(document)
            payload = WebPage(bench).payload()
            bench.physics_set(upper_x, 1.00000001)
            bounds = bench.physics_envelopes()["records"][0]["linear"][0]
            exported = bench.physics_export()
            self.assertEqual(bounds, {"axis": "x", "lower": 1, "upper": 1, "status": "locked"})
            self.assertEqual(exported, source.replace('x="2"', 'x="1.00000001"'))
            bench.physics_replace(parse_document("fsmp", exported))
            self.assertEqual(bench.physics_envelopes()["records"][0]["linear"][0], bounds)
            result = run_browser(self, temporary, payload, """
const bench=new BenchMirror(DATA);
bench.physics_set(input.id,1.00000001);
console.log(JSON.stringify([bench.physics_envelopes().records[0].linear[0],bench.physics_export()]));
""", id=upper_x)
            self.assertEqual(result, [bounds, exported])

    def test_browser_detects_engine_by_extension_and_saves_the_applied_source_by_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), r"""
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\n;input.EditorPanel=EditorPanel;');
const imported=[], downloads=[], errors=[];
downloadDocument=(name,text)=>downloads.push([name,text]);
const panel=Object.assign(Object.create(input.EditorPanel.prototype),{
  kind:{value:'fsmp'}, rawDirty:false, configUpload:{files:[]},
  bench:{settings:{physicsMaxChars:1000}, physics_state:()=>({document:panel.config}),
    physics_export:()=>panel.config.text, workspace_recipe:()=>({version:1})},
  async _importDocument(kind,text,sourceName){imported.push(kind);return {kind,text,sourceName};},
  app:{invoke(method,doc){if(method==='physics_replace')return panel.config=doc;}},
  refresh(){}, fail(error){errors.push(error.message);}
});
async function load(name,text){
  const bytes=new TextEncoder().encode(text);
  panel.configUpload.files=[{name,size:bytes.byteLength,arrayBuffer:async()=>bytes.buffer}];
  await panel.importPhysics();
}
(async()=>{
  await load('CBPCollisionConfig_CLAW.TXT','\ufeff# comment\r\n[Ear]\r\n0,0,0,1\r\n');
  panel.exportPhysics();
  panel.rawDirty=true;
  panel.exportPhysics();panel.exportPhysics(true);
  panel.rawDirty=false;
  await load('CLAWMotionFemale.xml','<system/>\r\n');
  panel.exportPhysics();
  panel.config.sourceName=undefined;
  panel.exportPhysics();
  console.log(JSON.stringify({imported,downloads,errors}));
})();
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result["imported"], ["cbpc", "fsmp"])
            self.assertEqual(result["downloads"], [
                ["CBPCollisionConfig_CLAW.TXT", "\ufeff# comment\r\n[Ear]\r\n0,0,0,1\r\n"],
                ["CLAWMotionFemale.xml", "<system/>\r\n"],
                ["morphbench-physics.xml", "<system/>\r\n"],
            ])
            self.assertEqual(result["errors"], ["Validate and apply the edited source text before downloading."] * 2)

    def test_apply_unedited_source_preserves_endings_but_applies_real_source_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\\n;input.EditorPanel=EditorPanel;');
const original='\\ufeff<system>\\r\\n<!-- keep -->\\r<bone/>\\n</system>\\r\\n';
const applied=[],panel={rawDirty:false,kind:{value:'fsmp'},source:{value:original.replace(/\\r\\n?/g,'\\n')},
  bench:{physics_kind:()=>'fsmp',physics_export(){return original;},physics_state(){return {document:{kind:'fsmp',sourceName:'Motion.xml'}};}},
  async _importDocument(kind,text,sourceName){return {kind,text,sourceName};},
  app:{invoke(method,doc){applied.push([doc.text,doc.sourceName]);return doc;}},refreshPhysics(){},fail(error){throw error;}};
(async()=>{
  await input.EditorPanel.prototype.applySource.call(panel);
  panel.rawDirty=true;panel.source.value='<system><bone name="changed"/></system>';
  await input.EditorPanel.prototype.applySource.call(panel);
  console.log(JSON.stringify({applied,rawDirty:panel.rawDirty}));
})();
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result, {"applied": [['\ufeff<system>\r\n<!-- keep -->\r<bone/>\n</system>\r\n', "Motion.xml"],
                                                  ['<system><bone name="changed"/></system>', "Motion.xml"]], "rawDirty": False})

    def test_nif_link_and_preview_identity_are_independent(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            path = r"SKSE\Plugins\hdtSkinnedMeshConfigs\CLAW\Motion.xml"
            bench.model.fsmp_bindings = (path,)
            source = "<system>\r\n<bone name='A'/>\r\n</system>\r\n"
            documents = [parse_document("fsmp", source, source_name=name)
                         for name in ("Other.xml", "motion.XML", None)]
            data = WebPage(bench).payload()
            self.assertEqual(data["physics"]["nifFsmpBindings"], [path])
            self.assertIsNone(data["physics"]["document"])
            result = run_browser(self, temporary, data, r"""
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\n;input.bindingNote=fsmpBindingNote;');
const bench=new BenchMirror(DATA);
const note=()=>{const state=bench.physics_state();return input.bindingNote(state.nifFsmpBindings,state.document);};
const notes=[note()];
for(const config of input.documents){bench.physics_replace(config);notes.push(note());}
const known=bench.physics_state().document;
let rejected=false;
try{bench.physics_replace({...known,sourceName:'../Motion.xml'});}catch(_){rejected=true;}
console.log(JSON.stringify({notes,exported:bench.physics_export(),rejected,
  absent:input.bindingNote([],known),unknown:input.bindingNote(null,known)}));
""", panelScript=str(common.script("editor_panel.js")), documents=documents)
            self.assertTrue(result["rejected"])
            self.assertIn(path, result["notes"][0])
            self.assertIn("Open an FSMP XML", result["notes"][0])
            self.assertIn("different name", result["notes"][1])
            self.assertIn("matches a declared filename", result["notes"][2])
            self.assertIn("unverified", result["notes"][2])
            self.assertIn("without a source filename", result["notes"][3])
            self.assertIn("no explicit", result["absent"])
            self.assertIn("could not be checked", result["unknown"])
            self.assertEqual(result["exported"], source)
            with self.assertRaises(ValueError):
                parse_document("fsmp", source, source_name="../Motion.xml")
            bench.physics_replace(documents[1])
            before = bench.physics_state()
            with self.assertRaises(ValueError):
                bench.physics_replace(dict(documents[1], sourceName="D:/Motion.xml"))
            self.assertEqual(before, bench.physics_state())
            self.assertEqual(bench.physics_export(), source)

    def test_public_cbpc_preview_draws_rest_geometry_and_preserves_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            source = "[A]\n0,0,0,1 | 0,0,0,3\n[Missing]\n0,0,0,2\n"
            document = parse_document("cbpc", source)
            bench.physics_replace(document)
            colliders = bench.collider_edit_state()
            radius = document["records"][0]["geometry"]["low"][0][3]
            bench.physics_set(radius, 2)
            bench.physics_weight(50)
            envelopes = bench.physics_envelopes()
            sphere, unresolved = envelopes["records"]
            self.assertEqual(sphere["status"], "resolved")
            self.assertEqual(sphere["local_endpoints"], [[0, 0, 0, 2.5]])
            self.assertEqual(sphere["world_endpoints"], [[10, 0, 0, 5]])
            self.assertEqual({line["kind"] for line in envelopes["lines"]}, {"contact_sphere"})
            self.assertEqual(unresolved["status"], "unresolved_node")
            self.assertIsNone(unresolved["world_endpoints"])
            self.assertEqual(bench.physics_export(), source.replace("0,0,0,1", "0,0,0,2"))
            self.assertEqual(bench.collider_edit_state(), colliders)
            evidence = bench.physics_evidence()
            self.assertEqual(evidence["offlineChecks"]["cbpcSpatialFit"], "authored_rest_preview")
            self.assertEqual(evidence["runtimeChecks"]["handContact"], "unverified")
            trace = Path(temporary) / "callbacks.json"
            trace.write_text('{"callbackFrame":42,"observedNs":100,"poseFrame":42}', encoding="utf-8")
            linked = bench.physics_evidence(runtime_evidence=trace, runtime_stage="mixed", runtime_animation="running")
            self.assertEqual(linked["runtimeObservation"]["scope"], "external_reference")
            self.assertEqual(linked["runtimeChecks"]["cbpcEventPoseAlignment"], "unverified")
            self.assertEqual(linked["runtimeChecks"], evidence["runtimeChecks"])
            self.assertEqual(linked["physics"], evidence["physics"])
            result = run_browser(self, temporary, WebPage(bench).payload(), r"""
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\n;input.EditorPanel=EditorPanel;');
const bench=new BenchMirror(DATA),before=JSON.stringify(bench.collider_edit_state());
const recipe=bench.workspace_recipe(),restored=new BenchMirror(DATA);restored.workspace_replay(recipe.actions);
const element=()=>({value:'',dataset:{},children:[],appendChild(child){this.children.push(child);},
  setAttribute(key,value){this[key]=value;},addEventListener(){}});
document.createElement=element;document.createElementNS=element;
restored.workspace_mode('physics');restored.workspace_tab('ranges');
const panel=Object.create(input.EditorPanel.prototype);
panel.bench=restored;panel.app={invoke(method,...args){return restored[method](...args);}};
panel.root={insertBefore(){},querySelector(){return null;}};
panel.projection=()=>({});panel.project=(point)=>point;panel.overlay=element();
panel.makePhysics();panel.refreshPhysics();panel.drawOverlay();
const controlShown=!panel.contactControls.hidden;
const pathCount=panel.overlay.children.length,projected=panel.overlay.children[0]?.d;
const envelope=restored.physics_envelopes();
restored.physics_weight(100);panel.refreshPhysics();
const changed=restored.physics_envelopes().records[0].world_endpoints;
restored.physics_weight(50);
console.log(JSON.stringify({records:envelope.records,lineCount:envelope.lines.length, pathCount, projected,
  controlShown,changed,text:restored.physics_export(),collidersUnchanged:before===JSON.stringify(restored.collider_edit_state())}));
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result["records"], envelopes["records"])
            self.assertEqual(result["lineCount"], len(envelopes["lines"]))
            self.assertEqual(result["pathCount"], 2)  # One wire and one centre marker batch.
            self.assertTrue(result["projected"].startswith("M10 5L"))
            self.assertTrue(result["controlShown"])
            self.assertEqual(result["changed"], [[10, 0, 0, 6]])
            self.assertEqual(result["text"], bench.physics_export())
            self.assertTrue(result["collidersUnchanged"])

    def test_ranges_ignore_configuration_group_that_has_no_constraint(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\\n;input.EditorPanel=EditorPanel;');
const element=()=>({value:'',dataset:{},children:[],appendChild(child){this.children.push(child);},
  setAttribute(key,value){this[key]=value;},addEventListener(){}});
document.createElement=element;document.createElementNS=element;
let tab='configuration';
const envelopes={records:[{id:'constraint',group:'joint',declared_linear_equilibrium:[0.1,0,0]}],lines:[{record:'constraint',kind:'linear_axis',a:[0,0,0],b:[1,0,0]}]};
const panel={displayKind:'fsmp',configUpload:element(),openConfig:element(),saveConfig:element(),
  preview(){return this.bench.physics_envelopes();},drawLayer:input.EditorPanel.prototype.drawLayer,
  bench:{view:{colliders:false},physics_layers:()=>({fsmp:true}),physics_kind:()=>'fsmp',physics_state(){return {document:{kind:'fsmp'},fields:[],previewWeight:0,groups:[]};},
    workspace_state(){return {mode:'physics',tab};},physics_export(){return 'source';},physics_envelopes(){return envelopes;}},
  app:{invoke(){}},contactWeight:element(),contactControls:element(),physicsNote:element(),fsmpBindingNote:element(),kind:element(),groups:element(),filter:element(),
  fields:element(),source:element(),rangeNotes:element(),rangeValues:element(),overlay:element(),
  projection(){return {};},project(point){return point;}};
panel.groups.value='bone';input.EditorPanel.prototype.drawOverlay.call(panel);
const configurationPaths=panel.overlay.children.length;
panel.overlay.children=[];tab='ranges';input.EditorPanel.prototype.refreshPhysics.call(panel);
input.EditorPanel.prototype.drawOverlay.call(panel);
console.log(JSON.stringify({configurationPaths,rangesPaths:panel.overlay.children.length,records:JSON.parse(panel.rangeValues.textContent),equilibriumNote:panel.rangeNotes.textContent===T.edLinearEquilibrium}));
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result, {"configurationPaths": 0, "rangesPaths": 1,
                                      "records": [{"id": "constraint", "group": "joint",
                                                   "declared_linear_equilibrium": [0.1, 0, 0]}],
                                      "equilibriumNote": True})

    def test_static_physics_scope_is_shared_by_configuration_and_ranges(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\\n;input.EditorPanel=EditorPanel;');
const element=()=>({children:[],appendChild(child){this.children.push(child);},addEventListener(){},
  setAttribute(key,value){this[key]=value;}});
document.createElement=element;
const panel=Object.create(input.EditorPanel.prototype),sections=[];
panel.root={insertBefore(node){sections.push(node);},querySelector(){return null;}};
panel.makePhysics();
const all=sections.flatMap(function flatten(node){return [node,...node.children.flatMap(flatten)];});
const notices=all.filter(node=>node.textContent===T.edNominal);
console.log(JSON.stringify(notices.map(node=>({mode:node['data-mode'],tab:node['data-tab']||null}))));
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result, [{"mode": "physics", "tab": None}])

    def test_actual_panel_respects_field_roles_and_rebuilds_after_source_replacement(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\\n;input.EditorPanel=EditorPanel;');
const element=()=>({value:'',dataset:{},children:[],appendChild(child){this.children.push(child);},
  setAttribute(key,value){this[key]=value;},addEventListener(){}});
document.createElement=element;
let fields=[{id:'f0',group:'g0',label:'tag',value:12,editable:false},
  {id:'f1',group:'g0',label:'radius',value:3,minimum:0}];
const panel={displayKind:'fsmp',configUpload:element(),openConfig:element(),saveConfig:element(),
  preview(){return this.bench.physics_envelopes();},drawLayer:input.EditorPanel.prototype.drawLayer,
  bench:{view:{colliders:false},physics_layers:()=>({fsmp:true}),physics_kind:()=>'fsmp',physics_state(){return {document:{kind:'fsmp'},fields,previewWeight:0,groups:[{id:'g0',label:'TailBone'}]};},
    physics_export(){return 'source';},physics_envelopes(){return {records:[],warnings:[]};}},
  app:{invoke(){}},contactWeight:element(),contactControls:element(),physicsNote:element(),fsmpBindingNote:element(),kind:element(),groups:element(),filter:element(),
  fields:element(),source:element(),rangeNotes:element(),rangeValues:element()};
panel.filter.value='tailbone';
const refresh=()=>input.EditorPanel.prototype.refreshPhysics.call(panel);
refresh();const original=panel.physicsInputs.get('f0'),radius=panel.physicsInputs.get('f1');
const first={count:panel.physicsInputs.size,disabled:original.disabled,min:radius.min};
fields=fields.map(({minimum,editable,...field})=>field);refresh();
const replacement=panel.physicsInputs.get('f0');
console.log(JSON.stringify({first,replaced:replacement!==original,disabled:replacement.disabled,
  minPresent:panel.physicsInputs.get('f1').min!==undefined}));
""", panelScript=str(common.script("editor_panel.js")))
            self.assertEqual(result, {"first": {"count": 2, "disabled": True, "min": "0"},
                                      "replaced": True, "disabled": False, "minPresent": False})

    def test_weight_is_preview_only_and_invalid_replay_preserves_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            source = "[A]\n0,0,0,1 | 10,0,0,3\n"
            bench.physics_replace(parse_document("cbpc", source))
            bench.physics_weight(50)
            before = bench.physics_state()
            self.assertEqual(before["previewWeight"], 50)
            self.assertEqual(bench.physics_export(), source)
            for bad in (-1, 101, True, None, float("nan"), float("inf")):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    bench.workspace_replay([action("physics_weight", 75), action("physics_weight", bad)])
                self.assertEqual(bench.physics_state(), before)

    def test_browser_weight_recipe_roundtrip_and_failed_batch_rollback(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            payload = WebPage(bench).payload()
            result = run_browser(self, temporary, payload, """
const bench=new BenchMirror(DATA);bench.physics_weight(60);bench.workspace_mode('physics');
const recipe=bench.workspace_recipe(),restored=new BenchMirror(DATA);restored.workspace_replay(recipe.actions);
let failed=false;try{restored.workspace_replay([{method:'physics_weight',args:[90]},{method:'physics_weight',args:[101]}]);}catch(_){failed=true;}
console.log(JSON.stringify({recipe,weight:restored.physics_state().previewWeight,failed}));
""")
            self.assertTrue(result["failed"])
            self.assertEqual(result["weight"], 60)
            bench.workspace_replay(result["recipe"]["actions"])
            self.assertEqual(bench.physics_state()["previewWeight"], 60)
            self.assertEqual(bench.workspace_state()["mode"], "physics")

    def test_neutral_weight_recipe_replaces_nonzero_preview_weight(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
const source=new BenchMirror(DATA),target=new BenchMirror(DATA);target.physics_weight(90);
target.workspace_replay(source.workspace_recipe().actions);
console.log(JSON.stringify({weight:target.physics_state().previewWeight}));
""")
            self.assertEqual(result["weight"], 0)


if __name__ == "__main__":
    unittest.main()
