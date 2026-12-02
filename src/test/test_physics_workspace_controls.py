"""Contact preview weight is explicit, replayable and atomic across Python/browser."""
import tempfile
import unittest

import common
from presenters.physics_document import parse_document
from presenters.web import WebPage
from test_workspace_integration import action, make_bench, run_browser


class TestPhysicsWeight(unittest.TestCase):
    def test_apply_unedited_source_preserves_endings_but_applies_real_source_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\\n;input.EditorPanel=EditorPanel;');
const original='\\ufeff<system>\\r\\n<!-- keep -->\\r<bone/>\\n</system>\\r\\n';
const applied=[],panel={rawDirty:false,kind:{value:'fsmp'},source:{value:original.replace(/\\r\\n?/g,'\\n')},
  bench:{physics_export(){return original;},physics_state(){return {document:{kind:'fsmp',sourceName:'Motion.xml'}};}},
  async _importDocument(kind,text,sourceName){return {kind,text,sourceName};},
  app:{invoke(method,doc){applied.push([doc.text,doc.sourceName]);}},fail(error){throw error;}};
(async()=>{
  await input.EditorPanel.prototype.applySource.call(panel);
  panel.rawDirty=true;panel.source.value='<system><bone name="changed"/></system>';
  await input.EditorPanel.prototype.applySource.call(panel);
  console.log(JSON.stringify({applied,rawDirty:panel.rawDirty}));
})();
""", panelScript=str(common.ROOT / "web/js/editor_panel.js"))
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
""", panelScript=str(common.ROOT / "web/js/editor_panel.js"), documents=documents)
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
""", panelScript=str(common.ROOT / "web/js/editor_panel.js"))
            self.assertEqual(result["records"], envelopes["records"])
            self.assertEqual(result["lineCount"], len(envelopes["lines"]))
            self.assertEqual(result["pathCount"], 1)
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
const panel={bench:{physics_state(){return {document:{kind:'fsmp'},fields:[],previewWeight:0,groups:[]};},
    workspace_state(){return {mode:'physics',tab};},physics_export(){return 'source';},physics_envelopes(){return envelopes;}},
  app:{invoke(){}},contactWeight:element(),contactControls:element(),physicsNote:element(),fsmpBindingNote:element(),kind:element(),groups:element(),filter:element(),
  fields:element(),source:element(),rangeNotes:element(),rangeValues:element(),overlay:element(),
  projection(){return {};},project(point){return point;}};
panel.groups.value='bone';input.EditorPanel.prototype.drawOverlay.call(panel);
const configurationPaths=panel.overlay.children.length;
panel.overlay.children=[];tab='ranges';input.EditorPanel.prototype.refreshPhysics.call(panel);
input.EditorPanel.prototype.drawOverlay.call(panel);
console.log(JSON.stringify({configurationPaths,rangesPaths:panel.overlay.children.length,records:JSON.parse(panel.rangeValues.textContent),equilibriumNote:panel.rangeNotes.textContent===T.edLinearEquilibrium}));
""", panelScript=str(common.ROOT / "web/js/editor_panel.js"))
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
""", panelScript=str(common.ROOT / "web/js/editor_panel.js"))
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
const panel={bench:{physics_state(){return {document:{kind:'fsmp'},fields,previewWeight:0,groups:[{id:'g0',label:'TailBone'}]};},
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
""", panelScript=str(common.ROOT / "web/js/editor_panel.js"))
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
