"""Source moves preserve the public package namespace and pinned Runtime contract."""
import json
import hashlib
import importlib
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest

import common
import release
import mb_distribution as distribution
from game import controls
from game.scenario import PLUGIN, plan
from morphbench.physics.document import parse_document
from morphbench.physics.workspace import PhysicsWorkspace


class TestSourceLayout(unittest.TestCase):
    def test_compatibility_aliases_reference_the_same_modules(self):
        for old, new in {
            "morphbench.model": "common.model", "morphbench.colliders": "physics.havok",
            "morphbench.analysis": "morphs.analysis", "morphbench.addons": "plugins",
            "morphbench.ragdoll": "physics.havok.ragdoll", "morphbench.chains": "physics.common.chains",
            "morphbench.physics.chains": "physics.common.chains",
            "presenters.cbpc": "physics.cbpc", "presenters.smp": "physics.fsmp",
            "presenters.ppb": "physics.havok.ppb", "presenters.serve": "gui.serve",
        }.items():
            with self.subTest(module=old):
                self.assertIs(importlib.import_module(old), importlib.import_module("morphbench." + new))
        from morphbench.physics import cbpc, fsmp
        self.assertIs(cbpc.selected, fsmp.selected)
        self.assertEqual(cbpc.selected([dict(fit=False), dict(fit=True)]), [dict(fit=True)])

    def test_each_reader_can_parse_edit_and_project_without_importing_its_peers(self):
        program = """
import sys
sys.path.insert(0, sys.argv[1])
from morphbench.physics.document import parse_document
from morphbench.physics.workspace import PhysicsWorkspace
engines = {"cbpc", "fsmp", "havok"}
def loaded():
    return {k for k in engines if "morphbench.physics." + k in sys.modules}
assert not loaded(), loaded()
engine, kind = sys.argv[2:]
text = sys.stdin.buffer.read().decode("utf-8")
document = parse_document(kind, text)
if kind == "ppb":
    from morphbench.physics.havok.ppb import PpbDocument as PhysicsWorkspace
owner = PhysicsWorkspace(document)
assert owner.export_text() == text
field = next(x for x in document["fields"] if x.get("editable", True))
owner.set(field["id"], field["value"])
owner.envelopes()
assert loaded() == {engine}, loaded()
"""
        for name, kind, text in (("cbpc", "cbpc", controls.cbpc(True)), ("fsmp", "fsmp", controls.fsmp(True)),
                                 ("havok", "ppb", "capHandR 3.0\n")):
            with self.subTest(engine=name):
                result = subprocess.run([sys.executable, "-I", "-B", "-c", program, str(common.ROOT), name, kind],
                                        input=text.encode(), capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    @unittest.skipUnless(shutil.which("node"), "Node runs browser modules")
    def test_browser_readers_run_without_other_projection_scripts(self):
        for name, kind, text in (("contact.js", "cbpc", controls.cbpc(True)),
                                 ("limits.js", "fsmp", controls.fsmp(True)),
                                 ("capsules.js", "ppb", "capHandR 3.0\n")):
            with self.subTest(script=name):
                source = "\n".join(common.script(f).read_text(encoding="utf-8")
                                   for f in ("core.js", "geometry.js", "physics_workspace.js", name))
                script = "class BenchMirror {}\n" + source + """
const input=JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const Owner=input.kind==="ppb"?PpbDocumentMirror:PhysicsWorkspaceMirror;
const editor=new Owner(input);
if(editor.export_text()!==input.text)throw Error("changed source");
const view=editor.envelopes();
if(view.records.length!==input.records.length)throw Error("lost projection");
"""
                doc = parse_document(kind, text)
                with tempfile.TemporaryDirectory() as folder:
                    file = Path(folder) / "single-engine.cjs"
                    file.write_text(script, encoding="utf-8")
                    run = subprocess.run(["node", str(file)], input=json.dumps(doc), text=True,
                                         encoding="utf-8", capture_output=True, timeout=20)
                self.assertEqual(run.returncode, 0, run.stderr)

    def test_moved_workspace_symbols_keep_their_identity(self):
        from morphbench.common import frames
        from morphbench.physics.havok import ppb
        from morphbench.plugins import session
        from morphbench.physics_workspace import PpbDocument, ppb_value, node_matrix
        from morphbench.workspace import AddonSessionMixin
        self.assertIs(PpbDocument, ppb.PpbDocument)
        self.assertIs(ppb_value, ppb.ppb_value)
        self.assertIs(node_matrix, frames.node_matrix)
        self.assertIs(AddonSessionMixin, session.AddonSessionMixin)

    def test_module_paths_are_packaged_and_public_script_names_are_stable(self):
        files = set(release.application_files(common.ROOT))
        sources = {p for p in (common.ROOT / "morphbench").rglob("*") if p.suffix in (".py", ".js")}
        self.assertFalse(sources - files)
        assets = common.PageAssets()
        self.assertEqual({assets.path(name) for name in assets.SCRIPTS}, {p for p in sources if p.suffix == ".js"})
        for name in assets.SCRIPTS:
            self.assertEqual(name, "js/" + Path(name).name)
            self.assertEqual(assets.blob(name)[0], assets.path(name).read_bytes())
        for invalid in ("morphbench/unknown/a.py", "morphbench/gui/native.pyd", "morphbench/gui/sub/a.js",
                        "morphbench/physics/test/foo.py", "morphbench/physics/havok/mb.ps1"):
            self.assertFalse(distribution.flat_app_path(invalid))
        for name in ("../morphbench/gui/app.js", "js/../../morphbench/config.py", "js/serve.py"):
            with self.assertRaises(FileNotFoundError):
                assets.blob(name)

    def test_game_contact_controls_are_separate_roundtrips(self):
        for mode, make in (("fsmp", controls.fsmp), ("cbpc", controls.cbpc)):
            self.assertNotEqual(make(True), make(False))
            for enabled in (False, True):
                text = make(enabled)
                owner = PhysicsWorkspace(parse_document(mode, text))
                self.assertEqual(owner.export_text(), text)
        for edition in ("se", "vr"):
            player = plan(edition, player_only=True)["steps"]
            self.assertFalse(any(s["args"].get("function") in ("PushActorAway", "MoveTo") for s in player))
            probes = [s["args"] for s in player if s["tool"] == "test-extension"]
            self.assertTrue(all(s["request"]["targetFormId"] == 20 for s in probes))
            for engine in ("autotest.cbpc", "autotest.fsmp"):
                self.assertGreaterEqual(sum(s["extension"] == engine for s in probes), 3)

    def test_game_fixture_is_pinned_and_never_part_of_an_application(self):
        path = common.HERE / "game/fixtures/human-collider-witness" / PLUGIN
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "a114f3b23ba80cbacc81191dd104e60f27b3637c58a964e7bd3441ee65e26ed7")
        self.assertFalse(distribution.app_path(PLUGIN))
        self.assertFalse(distribution.app_path("app/" + PLUGIN))
        for edition in ("se", "vr"):
            scene = plan(edition)
            timed = plan(edition, pose_window=True)
            for step in timed["steps"]:
                if step["args"].get("extension") == "autotest.havok":
                    self.assertEqual(step["args"]["version"], "1.1.0")
                    step["args"]["version"] = "1.0.0"
            self.assertEqual(timed, scene)
            steps = scene["steps"]
            self.assertEqual(scene.get("startMode"), "new-game" if edition == "vr" else None)
            self.assertFalse(any(s["tool"] == "console" for s in steps))
            calls = [s for s in steps if s["args"].get("function") == "MoveTo"]
            self.assertEqual(len(calls), 2 if edition == "vr" else 0)
            lookups = [s for s in steps if s["args"].get("function") == "GetFormFromFile"]
            self.assertEqual([s["args"]["args"] for s in lookups], [[0x900, PLUGIN], [0x901, PLUGIN]])
            for call in calls:
                self.assertLess(steps.index(lookups[-1]), steps.index(call))
                self.assertFalse(call.get("poll", False))
                self.assertTrue(all(type(v) is float for v in call["args"]["args"][1:4]))
            ready = next(i for i, s in enumerate(steps) if s["name"] == "Both hand rigs loaded")
            for i, s in enumerate(steps):
                if s["args"].get("function") == "PushActorAway" or s["tool"] == "platform":
                    self.assertGreater(i, ready)

    def test_source_paths_map_to_installed_paths_without_repository_prefix(self):
        selected = {release.payload_path(path, common.ROOT): path
                    for path in release.application_files(common.ROOT)}
        for name in ("LICENSE", "mb.py", "update.py", "morphbench/api.py",
                     "web/addon-sdk.js", "locale/en/page.json", "docs/addons.md"):
            self.assertIn(name, selected)
        self.assertEqual(selected["LICENSE"], common.REPOSITORY / "LICENSE")
        self.assertTrue(all(distribution.flat_app_path(name) for name in selected))
        self.assertFalse(any(name.startswith(("src/", "tests/", "fixtures/", "examples/"))
                             for name in selected))

    def test_app_build_inputs_do_not_include_native_launchers(self):
        self.assertFalse({"morphbench.exe", "launcher/morphbench.ico"} & release.SOURCE_PATHS.keys())
        self.assertEqual(release.input_path(common.ROOT, "launcher/mb.py"), common.SHIM)
        self.assertFalse(any(path.suffix.lower() in distribution.NATIVE_SUFFIXES
                             for path in release.own_files(common.ROOT)))
        self.assertEqual(release.default_output(common.ROOT), common.REPOSITORY / "target/packages")

    def test_runtime_pin_refuses_a_different_dependency_before_staging(self):
        pin = json.loads((common.BUILD / "runtime-lock.json").read_text())
        release.check_runtime_pin(common.ROOT, pin)
        for key in ("id", "contentHash", "python"):
            changed = dict(pin, **{key: "different"})
            with self.subTest(key=key), self.assertRaises(distribution.PackageError):
                release.check_runtime_pin(common.ROOT, changed)

    def test_flat_build_fixture_keeps_its_existing_path_contract(self):
        home = Path("flat-source-fixture")
        self.assertEqual(release.repository(home), home)
        self.assertEqual(release.payload_path(home / "morphbench/api.py", home), "morphbench/api.py")
        self.assertEqual(release.input_path(home, "morphbench.exe"), home / "morphbench.exe")

    def test_root_build_help_runs_from_an_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run([sys.executable, "-B", str(common.BUILD / "release.py"),
                                     "--help"], cwd=temporary, capture_output=True, text=True,
                                    timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--package", result.stdout)


if __name__ == "__main__":
    unittest.main()
