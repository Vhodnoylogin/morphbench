"""Application-only releases and lossless offline installation/recovery contracts."""
import contextlib
import io
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common
import mb_distribution as dist
import release
import runtime_archives


def snapshot(root):
    return {path.relative_to(root).as_posix(): dist.file_digest(path)
            for path in root.rglob("*") if path.is_file() and path.name != dist.LOCK}


class TestApplicationUpdates(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.folder = Path(self.box.name)
        self.root = self.folder / "installation"
        self.root.mkdir()
        self.runtime = {"schemaVersion": 1, "kind": "runtime", "name": "morphbench",
                        "id": "runtime-1-win64", "platform": "win-amd64", "python": "3.12.8"}
        files = {"morphbench.exe": b"MZ launcher", "python/python.exe": b"MZ python",
                 "vendor/numpy/__init__.py": b"# numpy", "vendor/PIL/__init__.py": b"# pillow",
                 "vendor/io_scene_nifly/NiflyDLL.dll": b"MZ nifly",
                 "vendor/io_scene_nifly/pyn/pynifly.py": b"# wrapper",
                 "vendor/io_scene_nifly/tri/trifile.py": b"# tri",
                 "vendor/io_scene_nifly/tri/tripfile.py": b"# trip"}
        for name, data in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.runtime["files"] = {name: dist.digest(data) for name, data in files.items()}
        self.runtime["contentHash"] = dist.digest(dist.canonical(self.runtime))
        (self.root / dist.RUNTIME_MANIFEST).write_bytes(dist.canonical(self.runtime))
        self.first, self.first_manifest = self.package("0.8.0", {"morphbench/obsolete.py": b"# old"})

    def package(self, version, extra=None, *, runtime=None, schema=1, hosts=None):
        files = {"mb.py": b"# entry " + version.encode(), "update.py": b"# updater",
                 "mb_distribution.py": b"# bootstrap", "morphbench/__init__.py": b"# init",
                 "morphbench/api.py": b"# facade", "morphbench/config.py": b"# config",
                 "LICENSE": b"GPL-3.0"}
        files.update(extra or {})
        manifest = {"schemaVersion": schema, "kind": "application", "name": "morphbench",
                    "version": version, "requiresRuntime": runtime or {
                        key: self.runtime[key] for key in ("id", "contentHash")},
                    "files": {name: dist.digest(data) for name, data in files.items()}}
        if hosts is not None:
            manifest["launcherHostProtocols"] = hosts
        archive = self.folder / ("application-" + version + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as stream:
            for name, data in files.items():
                stream.writestr("application/" + name, data)
            stream.writestr("application/" + dist.APP_MANIFEST, dist.canonical(manifest))
        return archive, manifest

    def assert_code(self, code, callback):
        with self.assertRaises(dist.PackageError) as caught:
            callback()
        self.assertEqual(caught.exception.code, code)

    def users(self):
        files = {"morphbench.json": b'{"catalogRoot":"custom","addonDirectory":"addons"}',
                 "morphbench.launcher.json": b'{"root":"custom launcher root"}',
                 "morphbench.log": b"previous journal\n",
                 "addons/state.json": b'{"version":2,"enabled":["example"]}',
                 "addons/generations/abc/addon.json": b'{"id":"example","apiVersion":1}',
                 "addons/generations/abc/index.html": b"<!doctype html><p>my addon</p>",
                 "addons/session.json": b'{"family":"HIMBO"}',
                 "my-export/session.json": b'{"sliders":{"test":0.5}}',
                 "docs/my-notes.md": b"user notes are not inventoried",
                 "custom-addons/cache.bin": bytes(range(256))}
        for name, data in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return {name: dist.digest(data) for name, data in files.items()}

    def test_two_complete_updates_preserve_runtime_settings_addons_and_unknown_user_files(self):
        users = self.users()
        native = {name: dist.file_digest(self.root / name) for name in self.runtime["files"]}
        self.assertTrue(dist.update(self.root, self.first)["ok"])
        second, manifest = self.package("0.8.1", {"morphbench/new.py": b"# replacement"})
        third, _ = self.package("0.8.2", {"morphbench/new.py": b"# next"})
        before = snapshot(self.root)
        self.assertTrue(dist.update(self.root, second, check=True)["checked"])
        self.assertEqual(snapshot(self.root), before)
        result = dist.update(self.root, second)
        self.assertEqual(result["removed"], ["morphbench/obsolete.py"])
        self.assertFalse((self.root / "morphbench/obsolete.py").exists())
        dist.update(self.root, third)
        self.assertEqual({name: dist.file_digest(self.root / name) for name in users}, users)
        self.assertEqual({name: dist.file_digest(self.root / name) for name in native}, native)
        self.assertFalse((self.root / dist.TRANSACTION).exists())

    def test_flat_modules_migrate_to_namespaced_python_and_javascript(self):
        legacy = {"morphbench/morphs.py": b"# old", "presenters/cbpc.py": b"# old",
                  "web/js/physics_workspace.js": b"// old"}
        nested = {"morphbench/morphs/__init__.py": b"# new",
                  "morphbench/physics/cbpc/__init__.py": b"# new",
                  "morphbench/physics/physics_workspace.js": b"// new"}
        before, _ = self.package("0.10.0", legacy)
        after, _ = self.package("0.10.1", nested)
        dist.update(self.root, before)
        saved = snapshot(self.root)
        self.assertEqual(dist.update(self.root, after, check=True)["removed"], sorted(legacy))
        self.assertEqual(snapshot(self.root), saved)
        dist.update(self.root, after)
        for name in legacy:
            self.assertFalse((self.root / name).exists())
        for name, data in nested.items():
            self.assertEqual((self.root / name).read_bytes(), data)
        self.assertEqual(dist.update(self.root, after)["removed"], [])

    def test_new_paths_do_not_overwrite_user_files(self):
        dist.update(self.root, self.first)
        (self.root / "morphbench/mine.py").write_bytes(b"# keep this")
        second, _ = self.package("0.8.1", {"morphbench/mine.py": b"# new package"})
        before = snapshot(self.root)
        self.assert_code("userCollision", lambda: dist.update(self.root, second))
        self.assertEqual(snapshot(self.root), before)

    def test_local_edits_and_damaged_runtime_refuse_without_modifying_installation(self):
        dist.update(self.root, self.first)
        second, _ = self.package("0.8.1")
        for name in ("morphbench/api.py", "vendor/io_scene_nifly/NiflyDLL.dll"):
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(b"changed by a user")
            before = snapshot(self.root)
            self.assert_code("changedFile", lambda: dist.update(self.root, second))
            self.assertEqual(snapshot(self.root), before)
            path.write_bytes(original)

    def test_runtime_version_or_hash_mismatch_refuses_before_touching_user_settings(self):
        self.users()
        second, _ = self.package("0.8.1", runtime={"id": "runtime-2-win64", "contentHash": "a" * 64})
        before = snapshot(self.root)
        self.assert_code("runtimeMismatch", lambda: dist.update(self.root, second))
        self.assertEqual(snapshot(self.root), before)

    def advertise_runtime(self, identity="runtime-2-win64"):
        self.runtime.update(id=identity, applicationApi=1, pythonAbi="cp312-win_amd64")
        self.runtime.pop("contentHash")
        self.runtime["contentHash"] = dist.digest(dist.canonical(self.runtime))
        (self.root / dist.RUNTIME_MANIFEST).write_bytes(dist.canonical(self.runtime))

    def test_new_abi_requires_an_explicit_opt_in_and_a_matching_interpreter(self):
        self.advertise_runtime("runtime-3-win64")
        cp312, cp315 = "cp312-win_amd64", "cp315-win_amd64"
        _, old = self.package("0.13.0", schema=2, runtime={"apiVersion": 1, "pythonAbi": cp312})
        app = dict(old, version="0.14.0", additionalPythonAbis=[cp315])
        dist.validate_manifest(app, "application")
        self.assertEqual(dist.runtime_for(self.root, app)["id"], "runtime-3-win64")
        for other in (cp315, [cp315, cp315], [cp312], ["cp313-win_amd64"], [None], [{}]):
            bad = dict(app, additionalPythonAbis=other)
            self.assert_code("manifest", lambda: dist.validate_manifest(bad, "application"))
        invalid = dict(self.first_manifest, additionalPythonAbis=[cp315])
        self.assert_code("manifest", lambda: dist.validate_manifest(invalid, "application"))
        for version, abi in (("3.15.3", cp312), ("3.12.8", cp315), ("3.15", cp315),
                             ("3.15.3", None), ("3.15.3", cp315)):
            runtime = dict(self.runtime, id="runtime-4-win64", python=version, pythonAbi=abi)
            del runtime["contentHash"]
            runtime["contentHash"] = dist.digest(dist.canonical(runtime))
            (self.root / dist.RUNTIME_MANIFEST).write_bytes(dist.canonical(runtime))
            if version != "3.15.3" or abi != cp315:
                self.assert_code("manifest", lambda: dist.runtime_for(self.root, app))
        self.assert_code("runtimeMismatch", lambda: dist.runtime_for(self.root, old))
        self.assertEqual(dist.runtime_for(self.root, app)["id"], "runtime-4-win64")

    def test_contract_application_survives_future_runtime_identity_and_inventory_changes(self):
        dist.update(self.root, self.first)
        users = self.users()
        self.advertise_runtime()
        contract = {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"}
        archive, manifest = self.package("0.8.6", runtime=contract, schema=2)
        dist.update(self.root, archive)
        # A separately installed compatible Runtime changes both ID and bytes. The
        # same Application snapshot remains usable without a new Runtime hash pin.
        (self.root / "morphbench.exe").write_bytes(b"MZ future launcher")
        self.runtime["files"]["morphbench.exe"] = dist.digest(b"MZ future launcher")
        self.advertise_runtime("runtime-3-win64")
        self.assertEqual(dist.runtime_for(self.root, manifest)["id"], "runtime-3-win64")
        self.assertTrue(dist.update(self.root, archive)["ok"])
        self.assertEqual({name: dist.file_digest(self.root / name) for name in users}, users)
        # Compatibility never waives inventory integrity.
        (self.root / "vendor/io_scene_nifly/NiflyDLL.dll").write_bytes(b"damaged")
        before = snapshot(self.root)
        self.assert_code("changedFile", lambda: dist.update(self.root, archive))
        self.assertEqual(snapshot(self.root), before)

    def test_legacy_application_keeps_exact_binding_even_for_an_advertised_runtime(self):
        self.advertise_runtime()
        self.assert_code("runtimeMismatch", lambda: dist.runtime_for(self.root, self.first_manifest))

    def test_native_host_capability_refuses_old_app_before_updating_any_files(self):
        dist.update(self.root, self.first)
        self.advertise_runtime("runtime-3-win64")
        self.runtime["launcherHostProtocol"] = 1
        self.advertise_runtime("runtime-3-win64")
        contract = {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"}
        old, _ = self.package("0.8.6", runtime=contract, schema=2)
        before = snapshot(self.root)
        self.assert_code("runtimeMismatch", lambda: dist.update(self.root, old))
        self.assertEqual(snapshot(self.root), before)
        new, manifest = self.package("0.8.7-dev.1", runtime=contract, schema=2, hosts=[1])
        self.assertTrue(dist.update(self.root, new)["ok"])
        self.assertEqual(dist.runtime_for(self.root, manifest)["launcherHostProtocol"], 1)
        for hosts in (True, [True], [0], [1, 1], ["1"]):
            bad, _ = self.package("0.8.7-dev.2", runtime=contract, schema=2, hosts=hosts)
            self.assert_code("manifest", lambda: dist.read_application(bad))

    def test_missing_runtime_contract_is_not_an_unlimited_legacy_exception(self):
        archive, _ = self.package("0.8.6", runtime={"apiVersion": 1,
                                                   "pythonAbi": "cp312-win_amd64"}, schema=2)
        before = snapshot(self.root)
        # The synthetic runtime-1 has a different inventory from the released v1.
        self.assert_code("runtimeMismatch", lambda: dist.update(self.root, archive))
        self.assertEqual(snapshot(self.root), before)
        identity, checksum = dist.LEGACY_RUNTIME
        self.assertEqual(dist.runtime_contract({"id": identity, "contentHash": checksum}),
                         {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"})
        for value in ({"id": "runtime-9-win64", "contentHash": checksum},
                      {"id": identity, "contentHash": "a" * 64}):
            self.assertIsNone(dist.runtime_contract(value))

    def test_new_standalone_updater_can_migrate_a_schema_one_application(self):
        dist.update(self.root, self.first)
        users = self.users()
        self.advertise_runtime()
        archive, _ = self.package("0.8.6", runtime={"apiVersion": 1,
                                                   "pythonAbi": "cp312-win_amd64"}, schema=2)
        # The installed old updater cannot parse schema 2. The user can invoke the
        # freshly extracted updater with an explicit target instead of merging files.
        extracted = self.folder / "new-updater"
        extracted.mkdir()
        for name in ("update.py", "mb_distribution.py"):
            shutil.copyfile(common.ROOT / name, extracted / name)
        result = subprocess.run([sys.executable, "-B", str(extracted / "update.py"),
                                 "--target", str(self.root), "--package", str(archive), "--json"],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertTrue(json.loads(result.stdout)["ok"])
        self.assertFalse((self.root / "morphbench/obsolete.py").exists())
        self.assertEqual(dist.read_json(self.root / dist.APP_MANIFEST)["schemaVersion"], 2)
        self.assertEqual({name: dist.file_digest(self.root / name) for name in users}, users)

    def test_manifest_contracts_reject_unknown_partial_boolean_and_mixed_schemas(self):
        contract = {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"}
        for index, bad in enumerate(({}, {"apiVersion": True, "pythonAbi": "cp312-win_amd64"},
                                     {"apiVersion": 2, "pythonAbi": "cp312-win_amd64"},
                                     {"apiVersion": 1, "pythonAbi": "cp313-win_amd64"},
                                     {**contract, "contentHash": "a" * 64},
                                     {"id": "runtime-2-win64", "contentHash": "a" * 64})):
            with self.subTest(application=bad):
                archive, _ = self.package("9." + str(index), runtime=bad, schema=2)
                self.assert_code("manifest", lambda: dist.read_application(archive))
        for fields in ({"applicationApi": 1}, {"pythonAbi": "cp312-win_amd64"},
                       {"applicationApi": True, "pythonAbi": "cp312-win_amd64"},
                       {"applicationApi": 2, "pythonAbi": "cp312-win_amd64"},
                       {"applicationApi": 1, "pythonAbi": "cp313-win_amd64"}):
            with self.subTest(runtime=fields):
                runtime = {key: value for key, value in self.runtime.items() if key != "contentHash"}
                runtime.update(fields)
                runtime["contentHash"] = dist.digest(dist.canonical(runtime))
                self.assert_code("manifest", lambda: dist.validate_manifest(runtime, "runtime"))
        wrong_schema = dict(self.first_manifest, schemaVersion=True)
        self.assert_code("manifest", lambda: dist.validate_manifest(wrong_schema, "application"))

    def test_application_archive_forbids_native_binaries_user_state_and_renamed_binaries(self):
        names = ("morphbench.exe", "morphbench/core.pyd", "web/js/native.dll", "python/code.py",
                 "vendor/numpy/__init__.py", "morphbench.json", "morphbench.launcher.json",
                 "addons/state.json", "tests/check.py", "morphbench/__pycache__/code.pyc",
                 "launcher/build.cmd", "docs/test.zip", "morphbench/physics/user/file.py",
                 "morphbench/physics/havok/payload.dll", "morphbench/plugins/state.json")
        for index, name in enumerate(names):
            with self.subTest(path=name):
                archive, _ = self.package("9." + str(index), {name: b"forbidden"})
                self.assert_code("applicationFile", lambda: dist.read_application(archive))
        for index, magic in enumerate((b"MZ", b"\x7fELF", b"PK\x03\x04", b"7z\xbc\xaf\x27\x1c")):
            with self.subTest(magic=magic):
                archive, _ = self.package("8." + str(index), {"morphbench/renamed.py": magic + b"bad"})
                self.assert_code("applicationFile", lambda: dist.read_application(archive))
        coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 0, 0) + b".text\0\0\0" + bytes(32) + b"\xc3"
        archive, _ = self.package("8.9", {"morphbench/object.py": coff})
        self.assert_code("applicationFile", lambda: dist.read_application(archive))
        self.assert_code("applicationFile", lambda: dist.check_application_file("docs/binary.md", b"a\0b"))

    def test_zip_paths_duplicates_links_and_unlisted_files_are_rejected(self):
        for index, name in enumerate(("application/../escape.py", "application/morphbench/API.py",
                                     "application/extra.txt", "application/docs/CON.md")):
            archive = self.folder / ("bad" + str(index) + ".zip")
            shutil.copyfile(self.first, archive)
            with zipfile.ZipFile(archive, "a") as stream:
                stream.writestr(name, b"bad")
            with self.assertRaises(dist.PackageError):
                dist.read_application(archive)
        archive = self.folder / "link.zip"
        shutil.copyfile(self.first, archive)
        with zipfile.ZipFile(archive, "a") as stream:
            entry = zipfile.ZipInfo("application/docs/link.md")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            stream.writestr(entry, "../../../outside")
        self.assert_code("archive", lambda: dist.read_application(archive))

    def test_shared_readers_coexist_but_exclude_the_updater(self):
        with dist.installation_lock(self.root, exclusive=False):
            with dist.installation_lock(self.root, exclusive=False):
                self.assert_code("busy", lambda: dist.update(self.root, self.first))
        self.assertTrue(dist.update(self.root, self.first)["ok"])

    def test_shared_process_lease_blocks_cross_process_update(self):
        code = ("import sys;sys.path.insert(0,sys.argv[1]);from pathlib import Path;"
                "from mb_distribution import installation_lock;"
                "lease=installation_lock(Path(sys.argv[2]),exclusive=False);lease.__enter__();"
                "print('ready',flush=True);input()")
        child = subprocess.Popen([sys.executable, "-B", "-c", code, str(common.ROOT), str(self.root)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            self.assert_code("busy", lambda: dist.update(self.root, self.first))
        finally:
            child.communicate("\n", timeout=10)
        self.assertEqual(child.returncode, 0)

    def test_file_operation_failure_rolls_back_earlier_replacements(self):
        dist.update(self.root, self.first)
        self.users()
        second, _ = self.package("0.8.1", {"morphbench/new.py": b"# new"})
        before = snapshot(self.root)
        write = dist._write
        failed = False
        def fail_once(path, data):
            nonlocal failed
            if path == self.root / "morphbench/api.py" and not failed:
                failed = True
                raise OSError("test interrupted replacement")
            return write(path, data)
        with mock.patch.object(dist, "_write", side_effect=fail_once):
            with self.assertRaises(OSError):
                dist.update(self.root, second)
        self.assertTrue(failed)
        self.assertEqual(snapshot(self.root), before)

    def crash(self, archive, after_commit=False, *, timeout=20):
        code = """
import os, sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import mb_distribution as module
root=Path(sys.argv[2]); original=module._write
def crash(path,data):
    original(path,data)
    if (path == root/'mb.py' and sys.argv[4]=='0') or (path == root/module.TRANSACTION/'journal.json' and b'committed' in data and sys.argv[4]=='1'):
        os._exit(77)
module._write=crash
module.update(root,Path(sys.argv[3]))
"""
        result = subprocess.run([sys.executable, "-B", "-c", code, str(common.ROOT), str(self.root),
                                 str(archive), "1" if after_commit else "0"], capture_output=True, timeout=timeout)
        self.assertEqual(result.returncode, 77, result.stderr.decode(errors="replace"))

    def test_hard_crash_blocks_startup_and_explicit_recovery_restores_old_snapshot_and_user_state(self):
        dist.update(self.root, self.first)
        self.users()
        before = snapshot(self.root)
        second, _ = self.package("0.8.1", {"morphbench/new.py": b"# new"})
        self.crash(second)
        self.assert_code("recoveryRequired", lambda: dist.startup(self.root))
        self.assertEqual(dist.recover(self.root), {"recovered": True, "action": "rollback"})
        self.assertEqual(snapshot(self.root), before)

    def test_hard_crash_after_commit_keeps_new_application_and_cleans_recovery(self):
        dist.update(self.root, self.first)
        users = self.users()
        second, manifest = self.package("0.8.1")
        self.crash(second, after_commit=True)
        self.assertEqual(dist.recover(self.root), {"recovered": True, "action": "cleanup"})
        self.assertEqual(dist.read_json(self.root / dist.APP_MANIFEST), manifest)
        self.assertEqual({name: dist.file_digest(self.root / name) for name in users}, users)

    def test_corrupt_backup_refuses_recovery_without_destroying_remaining_evidence(self):
        dist.update(self.root, self.first)
        second, _ = self.package("0.8.1")
        self.crash(second)
        (self.root / dist.TRANSACTION / "before/mb.py").write_bytes(b"damaged backup")
        before = snapshot(self.root)
        self.assert_code("recoveryInvalid", lambda: dist.recover(self.root))
        self.assertEqual(snapshot(self.root), before)

    def test_crash_during_committed_or_rolled_back_backup_cleanup_remains_recoverable(self):
        code = """
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1]); import mb_distribution as module
root=Path(sys.argv[2]); rollback=sys.argv[4]=='1'
original_unlink=os.unlink; original_write=module._write; failed=False
def unlink(path,*args,**kwargs):
    result=original_unlink(path,*args,**kwargs)
    if 'before' in str(path): os._exit(79)
    return result
def write(path,data):
    global failed
    if rollback and not failed and path==root/'morphbench/api.py':
        failed=True; raise OSError('trigger rollback')
    return original_write(path,data)
os.unlink=unlink; module._write=write
module.update(root,Path(sys.argv[3]))
"""
        dist.update(self.root, self.first)
        self.users()
        second, manifest = self.package("0.8.1")
        for rollback in (False, True):
            with self.subTest(rollback=rollback):
                before = snapshot(self.root)
                process = subprocess.run([sys.executable, "-B", "-c", code, str(common.ROOT),
                    str(self.root), str(second), "1" if rollback else "0"], capture_output=True, timeout=20)
                self.assertEqual(process.returncode, 79, process.stderr.decode(errors="replace"))
                state = dist.read_json(self.root / dist.TRANSACTION / "journal.json")["state"]
                self.assertEqual(state, "rolledBack" if rollback else "committed")
                dist.recover(self.root)
                if rollback:
                    self.assertEqual(snapshot(self.root), before)
                else:
                    self.assertEqual(dist.read_json(self.root / dist.APP_MANIFEST), manifest)
                # Reinstall the first snapshot to exercise both transitions identically.
                dist.update(self.root, self.first)

    def test_recovery_supports_union_larger_than_either_legal_package(self):
        old_extra = {"morphbench/old_%d.py" % index: b"# old" for index in range(1100)}
        new_extra = {"morphbench/new_%d.py" % index: b"# new" for index in range(1100)}
        first, _ = self.package("1.0", old_extra)
        second, _ = self.package("2.0", new_extra)
        dist.update(self.root, first)
        before = snapshot(self.root)
        self.crash(second, timeout=120)
        self.assertGreater(len(dist.read_json(self.root / dist.TRANSACTION / "journal.json",
                                             dist.MAX_JOURNAL)["before"]), dist.MAX_FILES)
        self.assertEqual(dist.recover(self.root)["action"], "rollback")
        self.assertEqual(snapshot(self.root), before)

    def test_recovery_cannot_name_user_state_or_runtime(self):
        dist.update(self.root, self.first)
        self.users()
        second, _ = self.package("0.8.1")
        self.crash(second)
        journal_path = self.root / dist.TRANSACTION / "journal.json"
        journal = dist.read_json(journal_path)
        journal["before"]["morphbench.json"] = None
        journal_path.write_bytes(dist.canonical(journal))
        before = snapshot(self.root)
        self.assert_code("recoveryInvalid", lambda: dist.recover(self.root))
        self.assertEqual(snapshot(self.root), before)

    def test_developer_checkout_needs_no_runtime_or_native_dependencies_for_preflight(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(dist.startup(Path(folder)))

    def test_release_entry_refuses_bad_runtime_before_core_import_or_settings_creation(self):
        archive, _ = self.package("0.8.1", {
            "mb.py": (common.ROOT / "mb.py").read_bytes(),
            "mb_distribution.py": (common.ROOT / "mb_distribution.py").read_bytes(),
            "morphbench/__init__.py": b"raise AssertionError('core must not be imported')"})
        dist.update(self.root, archive)
        result = subprocess.run([sys.executable, "-B", str(self.root / "mb.py"), "env", "--json"],
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 2)
        self.assertIn("interpreterMismatch", result.stderr)
        self.assertNotIn("core must not be imported", result.stderr)
        self.assertFalse((self.root / "morphbench.json").exists())
        (self.root / "vendor/io_scene_nifly/NiflyDLL.dll").write_bytes(b"damaged")
        result = subprocess.run([sys.executable, "-B", str(self.root / "mb.py"), "env", "--json"],
                                capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 2)
        self.assertIn("changedFile", result.stderr)
        self.assertNotIn("core must not be imported", result.stderr)
        self.assertFalse((self.root / "morphbench.json").exists())


class TestSplitRelease(unittest.TestCase):
    def setUp(self):
        TestApplicationUpdates.setUp(self)
        TestApplicationUpdates.advertise_runtime(self, "runtime-1-win64")
        # Synthetic dependencies belong to an isolated flat source fixture. They
        # must not inherit the real checkout's published Runtime lock.
        source = self.folder / "flat-build-source"
        source.mkdir()
        shutil.copyfile(common.BUILD / "dependencies.json", source / "dependencies.json")
        patcher = mock.patch.object(release, "HERE", source)
        patcher.start()
        self.addCleanup(patcher.stop)

    package = TestApplicationUpdates.package

    def test_legacy_full_seed_cannot_bypass_the_source_runtime_pin(self):
        source = self.folder / "checkout/development/src/main/application"
        source.mkdir(parents=True)
        (source.parents[3] / "development/tools/release-build").mkdir(parents=True)
        (source.parents[3] / "development/tools/release-build/runtime-lock.json").write_text(json.dumps({
            key: self.runtime[key] for key in ("id", "contentHash", "python")}))
        (self.root / dist.RUNTIME_MANIFEST).unlink()
        (self.root / "launcher").mkdir()
        for name in ("LICENSE", "THIRD-PARTY.md", "dependencies.json"):
            (self.root / name).write_text("fixture source metadata")
        (self.root / "manifest.json").write_text('{"python":"3.12.8"}')
        (self.root / "morphbench.exe").write_bytes(b"MZ changed native fixture")
        output = self.folder / "new-output"
        with mock.patch.object(release, "HERE", source), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                release.main(["--package", "runtime", "--layout", "flat", "--runtime-from",
                              str(self.root), "--out", str(output)])
        self.assertEqual(caught.exception.code, 2)
        self.assertFalse(output.exists())

    def test_application_builder_needs_no_launcher_python_vendor_or_native_import(self):
        source = self.folder / "source"
        source.mkdir()
        for name in ("mb.py", "update.py", "mb_distribution.py", "morphbench/__init__.py",
                     "morphbench/api.py", "morphbench/config.py", "LICENSE"):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"# application source")
        (source / "morphbench/evil.pyd").write_bytes(b"MZ not selected")
        output = self.folder / "build"
        class Output(io.StringIO):
            def reconfigure(self, **kwargs):
                pass
        with mock.patch.object(release, "HERE", source), contextlib.redirect_stdout(Output()):
            self.assertEqual(release.main(["--package", "application", "--layout", "flat", "--version", "0.8.0",
                "--source-commit", "a" * 40,
                "--runtime", str(self.root / dist.RUNTIME_MANIFEST), "--out", str(output)]), 0)
        manifest, contents = dist.read_application(output / "morphbench-application-0.8.0.zip")
        self.assertTrue(all(dist.app_path(name) for name in contents))
        self.assertEqual(manifest["schemaVersion"], 2)
        self.assertEqual(manifest["requiresRuntime"], {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"})
        self.assertIn("SOURCE.md", contents)
        self.assertTrue(dist.update(self.root, output / "morphbench-application-0.8.0.zip")["ok"])

    def test_new_runtime_is_explicit_minimal_and_never_mutates_the_frozen_identity(self):
        (self.root / dist.RUNTIME_MANIFEST).unlink()
        (self.root / "LICENSE").write_bytes(b"GPL fixture")
        (self.root / "THIRD-PARTY.md").write_text("old inherited notice")
        (self.root / "dependencies.json").write_text('{"dependencies":[]}')
        (self.root / "manifest.json").write_text('{"python":"3.12.8"}')
        extras = {"launcher/morphbench.cs": b"source", "launcher/build.cmd": b"build",
                  "vendor/numpy/f2py/src/fortranobject.h": b"header",
                  "vendor/numpy/_core/_multiarray_tests.cp312-win_amd64.pyd": b"test binary",
                  "vendor/numpy/tests/check.py": b"tests", "vendor/numpy/__init__.pyi": b"stub",
                  "vendor/io_scene_nifly/pyn/pynifly.md": b"developer guide",
                  "python/python312/ctypes/macholib/fetch_macholib.bat": b"fetch script"}
        retained = {"python/python312/json/__init__.pyc": b"runtime bytecode",
                    "vendor/numpy-1.dist-info/licenses/src/include/LICENSE.txt": b"licence"}
        for name, data in {**extras, **retained}.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        output = self.folder / "new-runtime"
        for name in ("launcher/mb.py", "locale/en/launcher.json", "locale/ru/launcher.json"):
            target = release.HERE / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((common.SHIM if name == "launcher/mb.py" else common.ROOT / name).read_bytes())
        args = ["--package", "runtime", "--new-runtime", "--runtime-from", str(self.root),
                "--source-commit", "a" * 40, "--out", str(output)]
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                release.main(args)  # A changed v1 can never be deliberately recreated.
            self.assertFalse(output.exists())
        class Output(io.StringIO):
            def reconfigure(self, **kwargs):
                pass
        dll = self.runtime["files"]["vendor/io_scene_nifly/NiflyDLL.dll"]
        deps = json.loads((release.HERE / "dependencies.json").read_text())
        next(dep["nativeBuild"] for dep in deps["dependencies"] if dep["name"] == "PyNifly")["dllSha256"] = dll
        next(dep for dep in deps["dependencies"] if dep["name"] == "Python")["version"] = "3.12.8"
        deps["launcherHost"].update(version=2, sha256=self.runtime["files"]["morphbench.exe"])
        deps["payloadSha256"] = runtime_archives.payload_hashes({
            **{name: (self.root / name).read_bytes() for name in self.runtime["files"]}, **retained})
        (release.HERE / "dependencies.json").write_text(json.dumps(deps))
        # Keep the same manifest and labels. Neither replacing a module nor adding one is allowed.
        for path in ("vendor/numpy/__init__.py", "python/extra.py", "morphbench.exe"):
            target = self.root / path
            before = target.read_bytes() if target.exists() else None
            target.write_bytes(b"foreign file")
            with self.subTest(path=path), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                release.main([*args, "--runtime-version", "2"])
            self.assertFalse(output.exists())
            if before is None:
                target.unlink()
            else:
                target.write_bytes(before)
        with contextlib.redirect_stdout(Output()):
            self.assertEqual(release.main([*args, "--runtime-version", "2"]), 0)
        with zipfile.ZipFile(output / "morphbench-runtime-2-win64.zip") as package:
            prefix = "root/Morphbench/launcher/"
            manifest = dist.validate_manifest(json.loads(package.read(prefix + dist.RUNTIME_MANIFEST)), "runtime")
            self.assertEqual(dist.runtime_contract(manifest), {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"})
            self.assertTrue(set(extras).isdisjoint(manifest["files"]))
            self.assertTrue(set(retained).issubset(manifest["files"]))
            for name, checksum in manifest["files"].items():
                self.assertEqual(dist.digest(package.read(prefix + name)), checksum)
            notice = package.read(prefix + "RUNTIME-THIRD-PARTY.md").decode("utf-8")
            self.assertIn("RUNTIME-LICENSE", notice)
            self.assertIn("/tree/" + "a" * 40, notice)
            self.assertNotIn("old inherited notice", notice)

    def test_flat_application_carries_the_query_shim_without_a_native_payload(self):
        source = self.folder / "flat-source"
        for name in ("mb.py", "update.py", "mb_distribution.py", "mb_paths.py",
                     "morphbench/__init__.py", "morphbench/api.py", "morphbench/config.py",
                     "launcher/mb.py"):
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((common.SHIM if name == "launcher/mb.py" else common.ROOT / name).read_bytes())
        (source / "LICENSE").write_bytes(b"GPL fixture")
        (source / "launcher/morphbench.cs").write_text("developer source")
        (source / "morphbench.exe").write_bytes(b"MZ do not include")
        (source / "docs").mkdir()
        (source / "docs/building.md").write_text("build this developer product")
        output = self.folder / "flat-app"
        class Output(io.StringIO):
            def reconfigure(self, **kwargs):
                pass
        with mock.patch.object(release, "HERE", source), contextlib.redirect_stdout(Output()):
            release.main(["--package", "application", "--layout", "flat", "--version", "0.8.6",
                          "--runtime", str(self.root / dist.RUNTIME_MANIFEST), "--source-commit", "a" * 40,
                          "--out", str(output)])
        manifest, contents = dist.read_application(output / "morphbench-application-0.8.6.zip")
        self.assertEqual(contents["launcher/mb.py"], (common.SHIM).read_bytes())
        self.assertNotIn("docs/building.md", contents)
        self.assertNotIn("launcher/morphbench.cs", contents)
        self.assertNotIn("morphbench.exe", contents)
        self.assertNotIn(b"From the sources", contents["README.md"])
        self.assertIn(("/tree/" + "a" * 40).encode(), contents["SOURCE.md"])
        self.assertEqual(manifest["schemaVersion"], 2)
        dist.update(self.root, output / "morphbench-application-0.8.6.zip")
        result = subprocess.run([sys.executable, "-B", str(self.root / "launcher/mb.py"),
                                 "--launcher-context", "--protocol", "1"],
                                env=dict(os.environ, MORPHBENCH_APP=str(self.root)),
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["appHome"], str(self.root))

    def test_runtime_reuse_copies_exact_bytes_and_does_not_archive_uninventoried_stage_files(self):
        output = self.folder / "runtime-output"
        class Output(io.StringIO):
            def reconfigure(self, **kwargs):
                pass
        args = ["--package", "runtime", "--layout", "flat", "--runtime-from", str(self.root), "--out", str(output)]
        with contextlib.redirect_stdout(Output()):
            self.assertEqual(release.main(args), 0)
            stage = output / "morphbench-runtime-1-win64"
            (stage / "morphbench.json").write_bytes(b"private machine configuration")
            self.assertEqual(release.main(args), 0)
        with zipfile.ZipFile(output / "morphbench-runtime-1-win64.zip") as archive:
            contents = {entry.filename.split("/", 1)[1]: archive.read(entry)
                        for entry in archive.infolist() if not entry.is_dir()}
        self.assertEqual(set(contents), set(self.runtime["files"]) | {dist.RUNTIME_MANIFEST})
        self.assertEqual(dist.digest(contents["morphbench.exe"]), self.runtime["files"]["morphbench.exe"])
        self.assertNotIn("morphbench.json", contents)

    def test_reused_runtime_label_with_changed_bytes_preserves_previous_archive(self):
        output = self.folder / "runtime-output"
        class Output(io.StringIO):
            def reconfigure(self, **kwargs):
                pass
        args = ["--package", "runtime", "--layout", "flat", "--runtime-from", str(self.root), "--out", str(output)]
        with contextlib.redirect_stdout(Output()), contextlib.redirect_stderr(io.StringIO()):
            release.main(args)
            archive = output / "morphbench-runtime-1-win64.zip"
            previous = dist.file_digest(archive)
            (self.root / "morphbench.exe").write_bytes(b"MZ different launcher")
            self.runtime["files"]["morphbench.exe"] = dist.file_digest(self.root / "morphbench.exe")
            self.runtime.pop("contentHash")
            self.runtime["contentHash"] = dist.digest(dist.canonical(self.runtime))
            (self.root / dist.RUNTIME_MANIFEST).write_bytes(dist.canonical(self.runtime))
            with self.assertRaises(SystemExit) as caught:
                release.main(args)
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(dist.file_digest(archive), previous)


if __name__ == "__main__":
    common.main()
