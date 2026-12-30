"""Execute the production browser facade in Node against explicit DOM fixtures."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

import common
from morphbench.gui.assets import MODEL_SOURCES


MODEL = tuple(Path(path).name for path in MODEL_SOURCES)
WORKSPACE = (*MODEL, *common.PHYSICS_SCRIPTS, "addon_preview_host.js", "addon_exports.js")
DOCUMENT = "const document={getElementById:()=>({textContent:JSON.stringify(input.payload)})};"
SLOT_DOCUMENT = r"""class Element {
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.value="";this.checked=false;this._text="";this.events={};}
  setAttribute(key,value){this[key]=String(value);}
  addEventListener(name,callback){this.events[name]=callback;}
  appendChild(child){this.children.push(child);return child;}
  set textContent(value){this._text=String(value);this.children=[];}
  get textContent(){return this._text;}
  fire(name){if(this.events[name])this.events[name]();}
  click(){this.fire("click");}
  remove(){}
}
const document={getElementById:()=>({textContent:JSON.stringify(input.payload)}),activeElement:null,
  createElement:(tag)=>new Element(tag),createTextNode:(text)=>({textContent:text}),body:new Element("body")};
"""


def run_browser(test, temporary, payload, code, *, modules=WORKSPACE, dom=DOCUMENT, **values):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("Node executes the actual browser facade")
    sources = (common.script(name).read_text(encoding="utf-8") for name in modules)
    script = Path(temporary) / "browser-host.cjs"
    script.write_text("\n".join(("const input=JSON.parse(require('fs').readFileSync(0,'utf8'));",
                                 dom, *sources, code)), encoding="utf-8")
    process = subprocess.run([node, str(script)], input=json.dumps({"payload": payload, **values}),
                             text=True, encoding="utf-8", capture_output=True, timeout=20)
    test.assertEqual(process.returncode, 0, process.stderr)
    return json.loads(process.stdout)


def run_slots(test, payload, code, **values):
    return run_browser(test, test.tmp.name, payload, code, modules=(*MODEL, "slots_panel.js", "app.js"),
                       dom=SLOT_DOCUMENT, **values)
