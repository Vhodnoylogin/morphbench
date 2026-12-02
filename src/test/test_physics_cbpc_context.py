import json
import shutil
import subprocess
import unittest

import common
from morphbench.physics_workspace import PhysicsWorkspace
from presenters.physics_document import parse_document


EAR = "NPC EarR [EarR]Bone01"
FRAME = [[1, 0, 0, 12], [0, 1, 0, 20], [0, 0, 1, 30], [0, 0, 0, 1]]
CAPSULE = f"[{EAR}]\r\n1,2,3,4 & 5,6,7,4\r\n"
ROLE = f"[AffectedNodes]\r\n{EAR}(@)\r\n"


def project(text):
    document = parse_document("cbpc", text)
    owner = PhysicsWorkspace(document)
    projected = owner.envelopes({EAR: FRAME}, weight=50)
    return document, owner, projected


class TestCBPCContext(unittest.TestCase):
    def test_scoped_role_declarations_gate_world_placement(self):
        cases = (
            (CAPSULE, "source_snippet", True),
            ("\ufeff" + ROLE + CAPSULE, "declared", True),
            ("[AffectedNodes]\r\n" + CAPSULE, "undeclared_node", False),
            (ROLE.lower() + CAPSULE, "undeclared_node", False),
            (ROLE + f"[PlayerNodes]\r\n{EAR}\r\n" + CAPSULE, "ambiguous_role", False),
            (CAPSULE + ROLE, "late_role_declaration", False),
            (ROLE + CAPSULE + "[Options]\r\nConditions=IsRace(Wolf)\r\n", "actor_specific_config", False),
        )
        for source, reason, shown in cases:
            with self.subTest(reason=reason):
                _, owner, result = project(source)
                shape, = (row for row in result["records"] if row["type"] == "contact")
                self.assertEqual(shape["contact_context"], reason)
                self.assertEqual(shape["status"], "resolved" if shown else "withheld_configured_context")
                self.assertEqual(bool(result["lines"]), shown)
                self.assertEqual(shape["local_endpoints"], [[1, 2, 3, 4], [5, 6, 7, 4]])
                self.assertEqual(shape["world_endpoints"], [[13, 22, 33, 4], [17, 26, 37, 4]] if shown else None)
                self.assertEqual(owner.export_text(), source)

    def test_scale_context_carries_until_explicit_reset_and_coordinates_remain_editable(self):
        source = (ROLE + CAPSULE.replace(f"[{EAR}]", f"[{EAR}]:.5", 1) + CAPSULE
                  + CAPSULE.replace(f"[{EAR}]", f"[{EAR}]:1", 1))
        document, owner, result = project(source)
        shapes = [row for row in result["records"] if row["type"] == "contact"]
        self.assertEqual([row["contact_context"] for row in shapes], ["nondefault_scale_weight"] * 2 + ["declared"])
        self.assertEqual({line["record"] for line in result["lines"]}, {shapes[-1]["id"]})
        radius = shapes[0]["geometry"]["low"][0][3]
        field = next(row for row in document["fields"] if row["id"] == radius)
        owner.set(radius, 8)
        self.assertEqual(owner.export_text(), source[:field["start"]] + "8" + source[field["end"]:])

    def test_overflowing_scale_never_becomes_default_when_carried(self):
        for scale in ("1e309", "1e100", "-1e309"):
            with self.subTest(scale=scale):
                source = (ROLE + CAPSULE.replace(f"[{EAR}]", f"[{EAR}]:{scale}", 1) + CAPSULE
                          + CAPSULE.replace(f"[{EAR}]", f"[{EAR}]:1", 1))
                _, owner, result = project(source)
                shapes = [row for row in result["records"] if row["type"] == "contact"]
                self.assertEqual([row["status"] for row in shapes], ["withheld_configured_context"] * 2 + ["resolved"])
                self.assertEqual(owner.export_text(), source)

    def test_later_shape_with_nondefault_scale_holds_earlier_shapes_on_same_node(self):
        source = ROLE + CAPSULE + CAPSULE.replace(f"[{EAR}]", f"[{EAR}]:.5", 1)
        document, owner, result = project(source)
        saved_contexts = [row["contact_context"] for row in document["records"] if row["type"] == "contact"]
        self.assertEqual(saved_contexts, ["declared", "nondefault_scale_weight"])
        shapes = [row for row in result["records"] if row["type"] == "contact"]
        self.assertEqual([row["contact_context"] for row in shapes], ["nondefault_scale_weight"] * 2)
        self.assertEqual([row["status"] for row in shapes], ["withheld_configured_context"] * 2)
        self.assertFalse(result["lines"])
        self.assertEqual(owner.export_text(), source)

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_standalone_browser_matches_the_core_for_held_geometry(self):
        source = ROLE + CAPSULE + CAPSULE.replace(f"[{EAR}]", f"[{EAR}]:.5", 1)
        document, owner, expected = project(source)
        script = r"""
const input=require('fs').readFileSync(0,'utf8');
const vm=require('vm'),source=require('fs').readFileSync(process.argv[1],'utf8');
const result=vm.runInNewContext(source+'\n;const {doc,texts,frames}=JSON.parse(input);' +
  'const owner=new PhysicsWorkspaceMirror(doc,texts);' +
  'JSON.stringify([owner.envelopes(frames,{weight:50}),owner.export_text()]);',{input});
console.log(result);
"""
        locale = common.ROOT / "locale" / "en" / "physics_workspace.json"
        run = subprocess.run(["node", "-e", script, str(common.ROOT / "web/js/physics_workspace.js")],
                             input=json.dumps({"doc": document, "frames": {EAR: FRAME},
                                               "texts": json.loads(locale.read_bytes())}),
                             text=True, encoding="utf-8", capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout), [expected, owner.export_text()])


if __name__ == "__main__":
    unittest.main()
