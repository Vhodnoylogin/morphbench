"""Workspace modes own their overlays; switching never leaks capsule visibility."""
import copy
import tempfile
import unittest
import common
from presenters.web import WebPage
from presenters.serve import WebServer, Query
from morphbench.journal import Journal
from presenters.physics_document import parse_document
from test_ppb_document import block
from test_physics_workspace import XML, CBPC
from test_workspace_integration import action, make_bench, run_browser


class TestWorkspaceModes(unittest.TestCase):
    def test_parallel_document_edits_and_replacement_are_isolated(self):
        with tempfile.TemporaryDirectory() as folder:
            bench = make_bench(common.config(folder))
            mass = bench.physics_replace(parse_document("fsmp", XML))["fields"][0]["id"]
            radius = bench.ppb_replace(parse_document("ppb", block()))["capsules"][0]["geometry"]["radius"]
            bench.physics_set(mass, 3)
            changes = bench.edit_session(editors=True)
            other = bench.edit_session(editors=True).candidate
            changes.candidate.physics_set(mass, 4)
            changes.candidate.ppb_set(radius, 7)
            for original in (bench, other):
                self.assertEqual(original.physics_state()["edits"], {mass: 3})
                self.assertEqual(original.ppb_export(), block())
            other.physics_replace(parse_document("cbpc", CBPC))
            other.ppb_replace(parse_document("ppb", block("Head")))
            changes.commit()
            self.assertEqual(bench.physics_state()["edits"], {mass: 4})
            self.assertIn("capForeR 7", bench.ppb_export())
            self.assertEqual(other.physics_export(), CBPC)
            self.assertEqual(other.ppb_export(), block("Head"))

    def test_session_edit_has_one_owner_and_failed_replay_leaks_no_editable_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            document = parse_document("ppb", block())
            group = document["capsules"][0]["id"]
            bench.ppb_replace(document)
            bench.ppb_link(group, "A", 0)
            bench.workspace_mode("physics")
            bench.workspace_tab("ranges")
            old_view, old_rig = bench.view, bench.rig
            before = copy.deepcopy((bench.workspace_state(), bench._workspace_tabs,
                                    bench.collider_edit_state(), bench.ppb_state(),
                                    bench.ppb_export(), bench.view_state(precise=True), bench._placements.mode))
            actions = [action("workspace_mode", "colliders"), action("workspace_tab", "display"),
                       action("collider_set", "A", 0, {"radius": 8}),
                       action("respect_file_visibility", True, True), action("workspace_tab", "invalid")]
            with self.assertRaises(ValueError):
                bench.workspace_replay(actions)
            self.assertEqual((bench.workspace_state(), bench._workspace_tabs, bench.collider_edit_state(),
                              bench.ppb_state(), bench.ppb_export(), bench.view_state(precise=True),
                              bench._placements.mode), before)
            self.assertIs(bench.rig, old_rig)
            self.assertIs(bench.view, old_view)
            edit = bench.edit_session(editors=True)
            candidate = edit.candidate
            self.assertIs(candidate.model, bench.model)
            self.assertIsNot(candidate.view, bench.view)
            self.assertIsNot(candidate.rig, bench.rig)
            self.assertIs(candidate.view.cfg, bench.cfg)
            self.assertIs(candidate._placements.cfg, bench.cfg)
            candidate.workspace_mode("colliders")
            candidate.collider_set("A", 0, {"radius": 7})
            self.assertEqual(bench.ppb_export(), before[4])
            edit.commit()
            self.assertIn("capForeR 7", bench.ppb_export())
            self.assertEqual(bench.workspace_state()["mode"], "colliders")
            self.assertIs(bench.view.cfg, bench.cfg)
            self.assertIs(bench._placements.cfg, bench.cfg)
            committed_view = bench.view_state(precise=True)
            with self.assertRaises(AttributeError):
                candidate.look(90, 0)
            self.assertEqual(bench.view_state(precise=True), committed_view)
            self.assertIsNone(edit.candidate)
            bench.cfg.set("views", {"custom": [12, 34]})
            bench.preset("custom")
            self.assertEqual(bench.view_state(precise=True)["yaw"], 12)
            self.assertEqual(bench.view_state(precise=True)["pitch"], 34)
            with self.assertRaises(ValueError):
                edit.commit()

    def test_document_only_recipe_uses_pure_identity_validation_without_a_rig(self):
        from morphbench.workspace import recipe_actions
        recipe = {"format": "morphbench-workspace", "version": 1,
                  "actions": [action("workspace_mode", "physics")]}
        self.assertEqual(recipe_actions(recipe, None), recipe["actions"])
        with self.assertRaises(ValueError):
            recipe_actions(recipe, None, require_source=True)
        geometry = dict(recipe, actions=[action("collider_reset")], source={"sha256": "stale"})
        with self.assertRaises(ValueError):
            recipe_actions(geometry, None)

    def test_release_navigation_keeps_experimental_script_apis(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = common.MorphBench(common.config(temporary))
            modes = bench.workspace_modes()
            self.assertEqual(modes, ["morphs", "colliders", "physics"])
            modes.append("slots")
            self.assertEqual(WebPage(bench).payload()["workspaceModes"], ["morphs", "colliders", "physics"])
            # Withholding a tab must not remove the numerical owners or old scripts.
            self.assertEqual(bench.workspace_mode("physics")["mode"], "physics")
            self.assertEqual(bench.workspace_mode("slots")["mode"], "slots")

    def test_old_experimental_links_open_morphs_without_the_old_tab(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = common.MorphBench(common.config(temporary))
            server = WebServer(bench, port=0, journal=Journal())
            self.addCleanup(server.stop)
            for query in ("mode=slots&tab=author",):
                html, status = server.page(Query(query))
                self.assertEqual(status, 200)
                self.assertIn('"workspaceModes":["morphs","colliders","physics"]', html)
                self.assertEqual(bench.workspace_state()["mode"], "morphs")
                self.assertEqual(bench.workspace_state()["tab"], "sliders")
                self.assertFalse(bench.view.colliders)
                self.assertEqual(bench._placements.mode, "mesh")
            _, status = server.page(Query("mode=physics&tab=ranges"))
            self.assertEqual(status, 200)
            self.assertEqual(bench.workspace_state()["mode"], "physics")
            self.assertEqual(bench.workspace_state()["tab"], "ranges")
            _, status = server.page(Query("mode=colliders&tab=ppb"))
            self.assertEqual(status, 200)
            self.assertEqual(bench.workspace_state(), {"mode": "colliders", "tab": "edit", "tabs": ["edit", "display"]})

    def test_old_ppb_recipe_opens_common_editor_and_preserves_linked_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = make_bench(common.config(temporary))
            document = parse_document("ppb", "# retained source\r\n" + block())
            group = document["capsules"][0]["id"]
            payload = WebPage(bench).payload()
            actions = [action("workspace_mode", "colliders"), action("workspace_tab", "ppb"),
                       action("ppb_replace", document), action("ppb_link", group, "A", 0),
                       action("collider_set", "A", 0, {"radius": 8})]
            bench.workspace_replay(actions)
            result = run_browser(self, temporary, payload, """
const bench=new BenchMirror(DATA);bench.workspace_replay(input.actions);
const recipe=bench.workspace_recipe(),restored=new BenchMirror(DATA);restored.workspace_replay(recipe.actions);
const legacyPayload=JSON.parse(JSON.stringify(DATA));legacyPayload.workspace={mode:'colliders',tab:'ppb',tabs:['edit','ppb','display']};
const old=DATA.workspace;DATA.workspace=legacyPayload.workspace;
const legacy=new BenchMirror(DATA),legacyState=legacy.workspace_state();DATA.workspace=old;
console.log(JSON.stringify({state:bench.workspace_state(),text:bench.ppb_export(),caps:bench.collider_edit_state(),
 binding:bench.ppb_state().binding,recipe,restoredState:restored.workspace_state(),restoredText:restored.ppb_export(),
 restoredCaps:restored.collider_edit_state(),legacyState}));
""", actions=actions)
            expected = {"mode": "colliders", "tab": "edit", "tabs": ["edit", "display"]}
            self.assertEqual(bench.workspace_state(), expected)
            self.assertEqual(result["state"], expected)
            self.assertEqual(result["legacyState"], expected)
            self.assertEqual(result["restoredState"], expected)
            self.assertEqual(result["text"], bench.ppb_export())
            self.assertIn("# retained source\r\n", result["text"])
            self.assertIn("capForeR 8\r\n", result["text"])
            self.assertEqual(result["binding"], bench.ppb_state()["binding"])
            self.assertEqual(result["restoredText"], result["text"])
            self.assertEqual(result["restoredCaps"], result["caps"])
            self.assertEqual(result["recipe"]["actions"][-1], action("workspace_tab", "edit"))

    def test_browser_navigation_offers_physics_and_skips_only_hidden_slots(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = common.MorphBench(common.config(temporary))
            result = run_browser(self, temporary, WebPage(bench).payload(), """
eval(require('fs').readFileSync(input.appScript,'utf8')+'\\n;input.App=App;');
eval(require('fs').readFileSync(input.panelScript,'utf8')+'\\n;input.WorkspaceUI=WorkspaceUI;');
const bench=new BenchMirror(DATA),modes=bench.workspace_modes();modes.push('slots');
const app={bench,panel:{error:{textContent:''},refresh(){}},draw(){},refreshColliders(){},
  updateWorkspaceUrl:input.App.prototype.updateWorkspaceUrl};
const invoke=(...args)=>input.App.prototype.invoke.call(app,...args);
invoke('workspace_mode','colliders');const active=bench.workspace_state().mode;
invoke('workspace_mode','physics');const physics=bench.workspace_state().mode,error=app.panel.error.textContent;
invoke('workspace_mode','slots');const slots=bench.workspace_state().mode;
invoke('workspace_replay',[{method:'workspace_mode',args:['physics']}]);const replay=bench.workspace_state().mode;
const called=[],focused=[],buttons=new Map(['morphs','colliders','physics','slots'].map((id)=>
  [id,{disabled:id==='slots',click(){called.push(['workspace_mode',id]);},focus(){focused.push(id);}}]));
document.activeElement=buttons.get('colliders');
input.WorkspaceUI.prototype.onNavigate.call({app:{invoke(...args){called.push(args);}}},
  {key:'ArrowRight',preventDefault(){}},buttons,'workspace_mode');
console.log(JSON.stringify({modes:bench.workspace_modes(),active,physics,slots,replay,error,called,focused}));
""", appScript=str(common.script("app.js")), panelScript=str(common.script("workspace_ui.js")))
            self.assertEqual(result["modes"], ["morphs", "colliders", "physics"])
            self.assertEqual([result[key] for key in ("active", "physics", "slots")], ["colliders", "physics", "physics"])
            self.assertEqual(result["replay"], "physics")
            self.assertFalse(result["error"])
            self.assertEqual(result["called"], [["workspace_mode", "physics"]])
            self.assertEqual(result["focused"], ["physics"])

    def test_switching_modes_separates_capsule_and_slots_layers(self):
        with tempfile.TemporaryDirectory() as temporary:
            bench = common.MorphBench(common.config(temporary))
            for mode in ("colliders", "morphs", "colliders", "physics", "colliders", "slots", "morphs"):
                state = bench.workspace_mode(mode)
                self.assertEqual(state["mode"], mode)
                self.assertEqual(bench.view.colliders, mode == "colliders")
                self.assertFalse(bench.view.bumper)
                self.assertEqual(bench._placements.mode, "slots" if mode == "slots" else "mesh")


class TestBrowserControlHandlers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.payload = WebPage(common.MorphBench(common.config(self.tmp.name))).payload()

    def run_js(self, code, **values):
        sources = "\n".join(common.script(name).read_text(encoding="utf-8")
                            for name in ("addons.js", "editor_panel.js", "workspace_ui.js", "sliders.js", "panel.js"))
        platform = r'''
class ControlElement {
  constructor(tag) {
    this.tag=tag;this.children=[];this.attrs={};this.events={};this.files=[];this.value="";this.disabled=false;
    this.classList={toggle(){}};this.namespaceURI="svg";
    if(tag==="template")this.content={firstChild:new ControlElement("svg")};
  }
  setAttribute(key,value){this.attrs[key]=String(value);if(key==="disabled")this.disabled=true;}
  getAttribute(key){return this.attrs[key];}
  addEventListener(name,callback){this.events[name]=callback;}
  appendChild(child){this.children.push(child);child.parent=this;return child;}
  click(){if(!this.disabled&&this.events.click)this.events.click();}
  focus(){document.activeElement=this;}
  querySelector(selector){return this.children.find(child=>"."+child.className===selector);}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(child=>child!==this);}
  set textContent(value){this.text=String(value);this.children=[];}
  get textContent(){return this.text||"";}
}
const nodes=new Map();
document.createElement=tag=>new ControlElement(tag);
document.createTextNode=text=>Object.assign(new ControlElement("text"),{textContent:text});
document.createElementNS=(namespace,tag)=>new ControlElement(tag);
document.getElementById=id=>{if(!nodes.has(id))nodes.set(id,new ControlElement("div"));return nodes.get(id);};
document.querySelectorAll=()=>[];document.body=new ControlElement("body");
'''
        return run_browser(self, self.tmp.name, self.payload, sources + platform
                           + "\n(async()=>{\n" + code
                           + "\n})().catch(error=>{console.error(error);process.exitCode=1;});", **values)

    def test_invalid_slider_page_size_uses_default_without_changing_user_settings(self):
        bench = common.bench(self.tmp.name, common.sample_model(), common.sample_morphs())
        for size in (None, True, -1, 0, 1.5, "all", [], 2**54):
            with self.subTest(size=size):
                bench.cfg.set("sliderPageSize", size)
                self.assertEqual(WebPage(bench).payload()["settings"]["sliderPageSize"], 64)
                self.assertEqual(bench.cfg["sliderPageSize"], size)

    def test_slider_search_paging_keyboard_and_hidden_values(self):
        bench = common.bench(self.tmp.name, common.sample_model(), common.sample_morphs(), sliderPageSize=2)
        self.payload = WebPage(bench).payload()
        result = self.run_js(r'''
const b=new BenchMirror(DATA), calls=[];
const picker=new MorphSliders({bench:b,invoke(method,...args){
  calls.push(method);
  try {return b[method](...args);} catch (_) {return undefined;}
}});
const names=()=>Array.from(picker.rows.keys());
const key=key=>picker.tools.events.keydown({key,target:picker.search,preventDefault(){}});
const search=text=>{picker.search.value=text;picker.search.events.input();};
const first=names();
picker.search.focus();key("PageDown");
const last=names(), end=picker.next.disabled && document.activeElement===picker.search;
key("PageUp");
const start=picker.prev.disabled;
b.set_slider("Wide",.25);
search("  dE   wi  ");
const found=names(), row=picker.rows.get("Wide"), value=row.num.value;
key("Enter");
const focus=document.activeElement===row.num;
row.num.validity={badInput:true};row.num.value="";row.num.events.change();
const restored=row.num.value;
picker.search.focus();search("unknown name");
const none=names();
key("Escape");
const cleared=names();
picker.next.focus();picker.next.click();
const usable=document.activeElement===picker.prev;
console.log(JSON.stringify({first,last,end,start,found,value,focus,restored,none,cleared,usable,calls,state:b.sliders()}));
''')
        self.assertEqual(result["first"], bench.morphs()[:2])
        self.assertEqual(result["last"], bench.morphs()[2:])
        self.assertEqual(result["found"], ["Wide"])
        self.assertEqual(float(result["value"]), .25)
        self.assertEqual(result["restored"], result["value"])
        self.assertEqual(result["none"], [])
        self.assertEqual(result["cleared"], result["first"])
        self.assertTrue(all(result[k] for k in ("end", "start", "focus", "usable")))
        self.assertEqual(result["calls"], ["set_slider"])
        self.assertEqual(result["state"], {"Wide": .25})

    def test_zip_controls_keep_endpoint_bytes_activation_and_retry_behavior(self):
        result = self.run_js(r'''
const host=Object.create(AddonHost.prototype),requests=[],outcomes=[];let phase,refreshes=0,expectedFile;
host.managerPanel=new ControlElement("div");host.entries=[];
host.json=async(path,options)=>{
  requests.push({path,method:options.method,type:options.headers["Content-Type"],same:options.body===expectedFile});
  if(phase==="uploadFailure")throw Error("ZIP rejected");
  return {id:"example"};
};
host.refresh=async()=>{refreshes++;if(phase==="refreshFailure")throw Error("Refresh rejected");};
host.showManager();const content=host.managerPanel.children[0],error=host.managerError;
const walk=node=>[node,...node.children.flatMap(walk)];
for(const control of walk(content).filter(node=>node.tag==="input"&&node.attrs.type==="file")) {
  await control.events.change();
  for(phase of ["success","uploadFailure","refreshFailure"]) {
    expectedFile={name:"package.zip"};control.files=[expectedFile];control.value="selected.zip";control.disabled=false;
    const completed=control.events.change(),pending=control.disabled;await completed;
    outcomes.push({phase,pending,disabled:control.disabled,value:control.value,error:error.textContent});
  }
}
console.log(JSON.stringify({requests,outcomes,refreshes}));
''')
        self.assertEqual([row for row in result["requests"] if row["type"] == "application/zip"], [
            {"path": "/api/addons/" + operation, "method": "POST", "type": "application/zip", "same": True}
            for operation in ("install", "update") for _ in range(3)])
        self.assertEqual([row for row in result["requests"] if row["type"] == "application/json"], [
            {"path": "/api/addons/enabled", "method": "POST", "type": "application/json", "same": False}] * 2)
        self.assertEqual(result["refreshes"], 4)
        for outcome in result["outcomes"]:
            self.assertTrue(outcome["pending"])
            if outcome["phase"] == "success":
                self.assertTrue(outcome["disabled"])
                self.assertEqual(outcome["value"], "selected.zip")
            else:
                self.assertFalse(outcome["disabled"])
                self.assertEqual(outcome["value"], "")
                self.assertEqual(outcome["error"], "ZIP rejected" if outcome["phase"] == "uploadFailure" else "Refresh rejected")

    def test_catalog_filter_navigation_preserves_both_checkbox_states(self):
        result = self.run_js(r'''
const panel=Object.create(Panel.prototype);
global.window={location:{href:""}};
panel.app={};panel.allBox={checked:false};
panel.bench={workspace_state(){return {mode:"morphs",tab:"sliders"};}};
const flags=[];
for (const [checked,params] of [[false,{}],[true,{}],[false,{all:"1"}]]) {
  panel.allBox.checked=checked;
  panel.go({root:"C:/Data",...params});
  flags.push(new URL(window.location.href,"http://localhost").searchParams.getAll("all"));
}
console.log(JSON.stringify(flags));
''')
        self.assertEqual(result, [["0"], ["1"], ["1"]])

    def test_model_selection_carries_only_an_explicit_skeleton(self):
        result = self.run_js(r'''
const panel=Object.create(Panel.prototype);
global.window={location:{href:""}};
panel.app={};
panel.bench={summary:{skeleton:"C:/Data/first/skeleton.nif"},
  server:{root:"C:/Data",catalog:[{name:"second/body.nif"}],skeletonOverride:null},
  workspace_state:()=>({mode:"colliders",tab:"edit"})};
panel.modelSelect={value:"second/body.nif"};
const read=()=>new URL(window.location.href,"http://localhost").searchParams.get("skeleton");
panel.onModel();const automatic=read();
panel.bench.server.skeletonOverride="C:/Data/manual.nif";
panel.onModel();const manual=read();
panel.go({skeleton:"C:/Data/new.nif"});const replacement=read();
console.log(JSON.stringify([automatic,manual,replacement]));
''')
        self.assertEqual(result, [None, "C:/Data/manual.nif", "C:/Data/new.nif"])

    def test_mesh_search_filters_without_navigation_and_opens_only_a_unique_result(self):
        result = self.run_js(r'''
const entries=[
 {name:'actors/a/body.nif',file:'body.nif',folder:'actors/a',nif:'C:/Data/actors/a/body.nif',kind:'TRIP'},
 {name:'actors/b/body.nif',file:'body.nif',folder:'actors/b',nif:'C:/Data/actors/b/body.nif',kind:'TRIP'},
 {name:'Звери/волк+тест&%.nif',file:'волк+тест&%.nif',folder:'Звери',nif:'C:/Data/Звери/волк+тест&%.nif',kind:null}];
global.window={location:{href:'http://localhost/?meshSearch=BODY'}};
const panel=Object.create(Panel.prototype);
panel.bench={names:{},summary:{nif:entries[0].nif},server:{root:'C:/Data',catalog:entries,withMorphs:false},
 workspace_state:()=>({mode:'colliders',tab:'edit'})};
panel.app={addons:{active:'inspector'}};panel.buildModel();
const snapshot=()=>({count:panel.modelCount.textContent,selected:panel.modelSelect.value,disabled:panel.modelSelect.disabled,
 names:panel.modelSelect.children.filter(node=>node.tag==='optgroup').flatMap(node=>node.children.map(option=>option.attrs.value))});
const enter=(isComposing=false)=>panel.modelSearch.events.keydown({key:'Enter',isComposing,preventDefault(){}});
const search=value=>{panel.modelSearch.value=value;panel.modelSearch.events.input();return snapshot();};
const initial=snapshot();enter();const ambiguous={focused:document.activeElement===panel.modelSelect,href:window.location.href};
const none=search('missing');enter();const afterNone=window.location.href;
const unique=search('ACTORS\\B  BODY');enter(true);const composing=window.location.href;enter();
const opened=new URL(window.location.href,'http://localhost');
const special=search('ЗВЕРИ волк+тест&%');enter();const encoded=new URL(window.location.href,'http://localhost');
window.location.href=encoded.href;panel.buildModel();const restored=panel.modelSearch.value;
const cleared=search('');
console.log(JSON.stringify({initial,ambiguous,none,afterNone,unique,composing,opened:Object.fromEntries(opened.searchParams),
 special,encoded:Object.fromEntries(encoded.searchParams),restored,cleared}));
''')
        initial_url = "http://localhost/?meshSearch=BODY"
        self.assertEqual(result["initial"]["names"], ["actors/a/body.nif", "actors/b/body.nif"])
        self.assertEqual(result["ambiguous"], {"focused": True, "href": initial_url})
        self.assertEqual(result["none"]["names"], [])
        self.assertEqual(result["none"]["selected"], "")
        self.assertTrue(result["none"]["disabled"])
        self.assertEqual(result["afterNone"], initial_url)
        self.assertEqual(result["composing"], initial_url)
        self.assertEqual(result["unique"]["names"], ["actors/b/body.nif"])
        self.assertEqual(result["opened"], {"name": "actors/b/body.nif", "root": "C:/Data", "mode": "colliders",
                                            "tab": "edit", "meshSearch": "ACTORS\\B  BODY", "addon": "inspector", "all": "1"})
        self.assertEqual(result["special"]["names"], ["Звери/волк+тест&%.nif"])
        self.assertEqual(result["encoded"]["name"], "Звери/волк+тест&%.nif")
        self.assertEqual(result["restored"], "ЗВЕРИ волк+тест&%")
        self.assertEqual(len(result["cleared"]["names"]), 3)
        self.assertFalse(result["cleared"]["disabled"])

    def test_document_import_controls_preserve_text_target_and_effect_order(self):
        texts = {"ppb": "\ufeff# source\r\n" + block(), "fsmp": XML, "cbpc": CBPC}
        documents = {kind: parse_document(kind, text) for kind, text in texts.items()}
        result = self.run_js(r'''
const bench=new BenchMirror(DATA),panel=Object.create(EditorPanel.prototype),requests=[],calls=[],refreshes=[];
bench.server={};Object.assign(panel,{bench,displayKind:"cbpc",drafts:new Map(),source:{value:input.texts.cbpc},
  ppbSettings:{open:false},ppbRawDirty:true,ppbFieldSignature:"old PPB",rawDirty:false,fieldSignature:"old physics",refreshPhysics(){},
  app:{panel:{error:{textContent:""}},invoke(method,...args){calls.push({method,args,raw:panel.rawDirty,ppbRaw:panel.ppbRawDirty});return bench[method](...args);}},
  refresh(){refreshes.push({raw:this.rawDirty,signature:this.fieldSignature});}});
global.fetch=async(path,options)=>{
  const body=JSON.parse(options.body);requests.push({path,method:options.method,type:options.headers["Content-Type"],...body});
  const document={...input.documents[body.kind]};
  if(body.sourceName!==undefined)document.sourceName=body.sourceName;
  return {ok:true,json:async()=>({document})};
};
const file=(name,text)=>{const bytes=new TextEncoder().encode(text);return {name,size:bytes.length,arrayBuffer:async()=>bytes.buffer};};
panel.ppbUpload={files:[file("PPB.txt",input.texts.ppb)]};await panel.importPPB();
const ppb={raw:panel.ppbRawDirty,signature:panel.ppbFieldSignature,open:panel.ppbSettings.open,text:bench.ppb_export()};
panel.configUpload={files:[file("settings.XML",input.texts.fsmp)]};await panel.importPhysics();
panel.fieldSignature="next";
panel.configUpload.files=[{name:"settings.txt",size:input.texts.cbpc.length,text:async()=>input.texts.cbpc}];await panel.importPhysics();
panel.rawDirty=true;await panel.applySource();
console.log(JSON.stringify({requests,calls,refreshes,ppb,physics:bench.physics_export(),error:panel.app.panel.error.textContent}));
''', texts=texts, documents=documents)
        expected_requests = []
        for kind, name in (("ppb", None), ("fsmp", "settings.XML"),
                           ("cbpc", "settings.txt"), ("cbpc", "settings.txt")):
            request = {"path": "/api/physics/import", "method": "POST", "type": "application/json",
                       "kind": kind, "text": texts[kind]}
            if name is not None:
                request["sourceName"] = name
            expected_requests.append(request)
        self.assertEqual(result["requests"], expected_requests)
        fsmp = dict(documents["fsmp"], sourceName="settings.XML")
        cbpc = dict(documents["cbpc"], sourceName="settings.txt")
        self.assertEqual(result["calls"], [
            {"method": "ppb_replace", "args": [documents["ppb"]], "raw": False, "ppbRaw": False},
            {"method": "physics_replace", "args": [fsmp], "raw": False, "ppbRaw": False},
            {"method": "workspace_mode", "args": ["physics","fsmp"], "raw": False, "ppbRaw": False},
            {"method": "physics_replace", "args": [cbpc], "raw": False, "ppbRaw": False},
            {"method": "workspace_mode", "args": ["physics","cbpc"], "raw": False, "ppbRaw": False},
            {"method": "physics_replace", "args": [cbpc], "raw": True, "ppbRaw": False}])
        self.assertEqual(result["refreshes"], [{"raw": False, "signature": ""}] * 2)
        self.assertEqual(result["ppb"], {"raw": False, "signature": "", "open": True, "text": texts["ppb"]})
        self.assertEqual(result["physics"], texts["cbpc"])
        self.assertEqual(result["error"], "")

    def test_document_import_rejections_keep_pending_source_and_skip_edits(self):
        result = self.run_js(r'''
const panel=Object.create(EditorPanel.prototype),calls=[],outcomes=[];let requests=0;
Object.assign(panel,{bench:{server:{},settings:{physicsMaxChars:100},physics_kind:()=>"cbpc",physics_state(){return {document:null};}},
  kind:{value:"cbpc"},source:{value:"raw"},
  app:{panel:{error:{textContent:""}},invoke(...args){calls.push(args);}},refresh(){calls.push("refresh");}});
global.fetch=async()=>{requests++;return {ok:false,json:async()=>({error:"Import rejected"})};};
const file={name:"source.txt",size:3,arrayBuffer:async()=>new TextEncoder().encode("raw").buffer};
panel.ppbUpload={files:[file]};panel.configUpload={files:[file]};
for(const server of [{},null])for(const method of ["importPPB","importPhysics","applySource"]) {
  panel.bench.server=server;panel.rawDirty=panel.ppbRawDirty=true;
  panel.fieldSignature=panel.ppbFieldSignature="pending";panel.ppbSettings={open:false};
  await panel[method]();outcomes.push({raw:panel.rawDirty,ppbRaw:panel.ppbRawDirty,signature:panel.fieldSignature,
    ppbSignature:panel.ppbFieldSignature,open:panel.ppbSettings.open,error:panel.app.panel.error.textContent===(server?"Import rejected":T.edServer)});
}
console.log(JSON.stringify({calls,requests,outcomes}));
''')
        self.assertEqual(result["calls"], [])
        self.assertEqual(result["requests"], 3)
        self.assertEqual(result["outcomes"], [{"raw": True, "ppbRaw": True, "signature": "pending",
                                             "ppbSignature": "pending", "open": False, "error": True}] * 6)

    def test_fsmp_preview_and_edit_survive_switching_to_an_unlinked_nif(self):
        source = "<system>\r\n<bone name='A'><mass>1</mass></bone>\r\n</system>\r\n"
        preview = parse_document("fsmp", source, source_name="Motion.xml")
        result = self.run_js(r'''
eval(require("fs").readFileSync(input.appScript,"utf8")+'\n;input.App=App;input.restore=restorePhysicsForModel;');
const current={id:"a".repeat(64),name:"BodyWorld.nif"}, next={id:"b".repeat(64),name:"BodyFirst.nif"};
const origin="http://localhost:9000", memory=new Map();
global.window={location:{href:origin+"/?name=BodyWorld.nif"},sessionStorage:{
 setItem(k,v){memory.set(k,v);},getItem(k){return memory.get(k)||null;},removeItem(k){memory.delete(k);}
}};
const modelPayload=(mesh,bindings)=>({...DATA,server:{},names:{...DATA.names,nif:mesh.name},
  summary:{nif:mesh.name},physics:{...DATA.physics,nifIdentity:mesh,nifFsmpBindings:bindings}});
const world=new BenchMirror(modelPayload(current,["SKSE/Plugins/Motion.xml"]));
world.workspace_mode("physics");
world.physics_replace(input.contact);world.physics_set("f0",4);world.physics_weight(75);
world.physics_visible("cbpc",false);
world.physics_replace(input.preview);
world.physics_set(input.field,2);
const makePanel=bench=>{
 const panel=Object.create(Panel.prototype);
 panel.bench=bench;panel.app={bench,panel:{error:{textContent:""}},
   preservePhysicsForModel:input.App.prototype.preservePhysicsForModel};
 return panel;
};
const panel=makePanel(world);
panel.go({name:"Body'First.nif",root:"D:/Data"});
const target=window.location.href;
window.location.href=new URL(target,origin).href;
const first=new BenchMirror(modelPayload(next,[]));first.ppb_replace(input.ppb);
const failed=input.restore(first), carried=first.physics_state();
const note=fsmpBindingNote(carried.nifFsmpBindings,carried.document,carried.nifIdentity);
const firstPanel=makePanel(first);firstPanel.go({name:"BodyWorld.nif",root:"D:/Data"});
window.location.href=new URL(window.location.href,origin).href;
const returned=new BenchMirror(modelPayload(current,["SKSE/Plugins/Motion.xml"]));
const failedReturn=input.restore(returned), back=returned.physics_state();
const backNote=fsmpBindingNote(back.nifFsmpBindings,back.document,back.nifIdentity);
const prior=window.location.href;
window.sessionStorage.setItem=()=>{throw Error("Quota");};
const returnPanel=makePanel(returned);returnPanel.go({name:"Third.nif",root:"D:/Data"});
console.log(JSON.stringify({failed,failedReturn,carriedOrigin:carried.document?.sourceMesh,
 current:carried.nifIdentity,note,backNote,text:returned.physics_export(),consumed:memory.size===0,
 contact:returned.physics_export("cbpc"),weight:back.previewWeight,visible:returned.physics_layers().cbpc,
 targetPPB:first.ppb_export(),originalPPB:returned.ppb_state().document,
 storageError:returnPanel.app.panel.error.textContent===T.edFsmpStoreError, stayed:prior===window.location.href}));
''', preview=preview, field=preview["fields"][0]["id"],
                             contact=parse_document("cbpc", "[A]\n0,0,0,1\n"), ppb=parse_document("ppb", block()),
                             appScript=str(common.script("app.js")))
        self.assertFalse(result["failed"])
        self.assertFalse(result["failedReturn"])
        self.assertEqual(result["contact"], "[A]\n4,0,0,1\n")
        self.assertEqual(result["weight"], 75)
        self.assertFalse(result["visible"])
        self.assertEqual(result["targetPPB"], block())
        self.assertIsNone(result["originalPPB"])
        self.assertEqual(result["carriedOrigin"], {"id": "a" * 64, "name": "BodyWorld.nif"})
        self.assertEqual(result["current"], {"id": "b" * 64, "name": "BodyFirst.nif"})
        self.assertIn("no explicit FSMP", result["note"])
        self.assertIn("different model (BodyWorld.nif)", result["note"])
        self.assertNotIn("different model", result["backNote"])
        self.assertEqual(result["text"], source.replace(">1<", ">2<"))
        self.assertTrue(result["consumed"] and result["storageError"] and result["stayed"])

    def test_workspace_navigation_renders_normalized_facade_tabs(self):
        result = self.run_js(r'''
DATA.workspace={mode:"colliders",tab:"ppb",tabs:["edit","ppb","display"]};
const bench=new BenchMirror(DATA),calls=[],ui=new WorkspaceUI({bench,invoke(...args){calls.push(args);return bench[args[0]](...args.slice(1));}});
const snapshot=()=>({tabs:[...ui.tabButtons.keys()],selected:[...ui.tabButtons].filter(([,button])=>button.attrs["aria-selected"]==="true").map(([name])=>name),label:document.getElementById("panel").attrs["aria-labelledby"]});
const legacy=snapshot();ui.tabButtons.get("cbpc").focus();
ui.tabNav.events.keydown({key:"ArrowRight",preventDefault(){}});ui.refresh();const display=snapshot();
bench.workspace_mode("morphs");ui.refresh();const morphs=snapshot();
console.log(JSON.stringify({legacy,display,morphs,calls,modes:[...ui.modeButtons.keys()],controls:[...ui.modeButtons.values()].map(button=>button.attrs['aria-controls']),disabled:[...ui.modeButtons].filter(([,button])=>button.disabled).map(([name])=>name)}));
''')
        self.assertEqual(result["legacy"], {"tabs": ["havok", "cbpc", "fsmp"], "selected": ["havok"], "label": "workspace-tab-havok"})
        self.assertEqual(result["display"], {"tabs": ["havok", "cbpc", "fsmp"], "selected": ["fsmp"], "label": "workspace-tab-fsmp"})
        self.assertEqual(result["morphs"], {"tabs": ["sliders", "display"], "selected": ["sliders"], "label": "workspace-tab-sliders"})
        self.assertEqual(result["calls"], [["workspace_mode", "physics", "fsmp"]])
        self.assertEqual(result["modes"], ["morphs", "physics"])
        self.assertEqual(result["controls"], ["panel"] * 2)
        self.assertEqual(result["disabled"], [])

    def test_dense_physics_overlay_frames_once_and_batches_segments(self):
        result = self.run_js(r'''
let framingCalls=0;
globalThis.window={devicePixelRatio:1};
const panel=Object.create(EditorPanel.prototype),lines=Array.from({length:33408},()=>({record:'r',kind:'contact_capsule',a:[1,2,3],b:[4,5,6]}));
panel.overlay=new ControlElement('svg');panel.svgNamespace='svg';panel.groups={value:''};
panel.app={scale:1,canvas:{getBoundingClientRect:()=>({width:800,height:600})}};
panel.preview=()=>({records:[{id:'r',group:'g'}],lines});
panel.bench={physics_layers:()=>({cbpc:true}),workspace_state:()=>({mode:'physics'}),framing:()=>{framingCalls++;return [[0,0,0],1];},
 view:{basis:()=>({right:[1,0,0],up:[0,1,0]})},physics_envelopes:()=>({records:[{id:'r',group:'g'}],lines})};
panel.drawOverlay();const paths=panel.overlay.children;
const first={framingCalls,paths:paths.length,segments:(paths[0].attrs.d.match(/M/g)||[]).length};
panel.bench.framing=()=>{throw Error('all hidden');};panel.drawOverlay();
console.log(JSON.stringify({first,empty:panel.overlay.children.length}));
''')
        self.assertEqual(result["first"], {"framingCalls": 1, "paths": 1, "segments": 33408})
        self.assertEqual(result["empty"], 0)

    def test_plugin_tabs_share_navigation_selection_and_keyboard_order(self):
        result = self.run_js(r'''
const bench=new BenchMirror(DATA),calls=[],addons={opened:false,active:null,entries:[{id:'inspector',name:'Inspector',description:'Inspect this pair'}]};
let ui;const app={bench,addons,invoke(method,...args){calls.push([method,...args]);addons.opened=false;return bench[method](...args);}};
ui=new WorkspaceUI(app);
const plugin=el('button',{id:'addon-tab-inspector',class:'mode-button addon-workspace-tab',on:{click(){addons.opened=true;addons.active='inspector';ui.refresh();}}});
ui.modeNav.appendChild(plugin);ui.setAddonTabs(new Map([['inspector',plugin]]));
const snapshot=()=>({selected:[...ui.modeButtons,...ui.addonButtons].filter(([,button])=>button.attrs['aria-selected']==='true').map(([id])=>id),
  focused:[...ui.modeButtons,...ui.addonButtons].find(([,button])=>button===document.activeElement)?.[0],
  tabsHidden:ui.tabNav.hidden,context:document.getElementById('viewport-mode').textContent,mode:bench.workspace_state().mode});
app.invoke('workspace_mode','colliders');ui.refresh();ui.modeButtons.get('physics').focus();
ui.modeNav.events.keydown({key:'ArrowRight',preventDefault(){}});const pluginState=snapshot();
ui.modeNav.events.keydown({key:'Home',preventDefault(){}});ui.refresh();const coreState=snapshot();
console.log(JSON.stringify({pluginState,coreState,roles:[...ui.modeButtons.values(),...ui.addonButtons.values()].map(button=>button.attrs.role),
  count:ui.modeNav.children.length,navRole:ui.modeNav.attrs.role,calls}));
''')
        self.assertEqual(result["pluginState"], {"selected": ["inspector"], "focused": "inspector",
                         "tabsHidden": True, "context": "Inspector", "mode": "colliders"})
        self.assertEqual(result["coreState"], {"selected": ["morphs"], "focused": "morphs",
                         "tabsHidden": False, "context": "Morphs", "mode": "morphs"})
        self.assertEqual(result["roles"], ["tab"] * 3)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["navRole"], "tablist")
        self.assertEqual(result["calls"], [["workspace_mode", "colliders"], ["workspace_mode", "morphs"]])



if __name__ == "__main__":
    common.main()
