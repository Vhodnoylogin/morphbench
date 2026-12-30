"""Release preflight and the truth of package manifests, without downloads or pip."""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import common
import release


class Output(io.StringIO):
    def reconfigure(self, **kwargs):
        pass


class TestApplicationSource(unittest.TestCase):
    def test_text_inputs_ignore_checkout_endings_and_binary_inputs_remain_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("script.py", "launcher.json", "help.md", "terms.js", "page.html", "style.css", "LICENSE"):
                path = Path(tmp) / name
                for ending in (b"\n", b"\r\n"):
                    path.write_bytes(b"a" + ending + b"b")
                    self.assertEqual(release.source_bytes(path), b"a\r\nb" if name == "LICENSE" else b"a\nb")
                    self.assertEqual(release.source_bytes(path, launcher=True), b"a\r\nb")
            binary = Path(tmp) / "morphbench.exe"
            binary.write_bytes(b"MZ\r\n\x00\n")
            self.assertEqual(release.source_bytes(binary), binary.read_bytes())

    def test_package_inputs_must_correspond_to_the_named_git_tree(self):
        # The new repository needs no inherited connector Git configuration.
        with (tempfile.TemporaryDirectory() as folder,
              mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0"})):
            root = Path(folder).resolve()
            home = root / "development/src/main/application"
            home.mkdir(parents=True)

            def git(*args):
                result = subprocess.run(["git", *args], cwd=root, capture_output=True,
                                        text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout.strip()

            git("init", "-q")
            (root / ".gitignore").write_text("extra.py\n", encoding="utf-8")
            app = home / "mb.py"
            app.write_text("VERSION = 1\n", encoding="utf-8")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "First App")
            first = git("rev-parse", "HEAD")
            release.verify_application_source(home, first, [app])

            app.write_text("VERSION = 2\n", encoding="utf-8")
            with self.assertRaisesRegex(release.distribution.PackageError, "sourceMismatch"):
                release.verify_application_source(home, first, [app])
            git("update-index", "--assume-unchanged", "development/src/main/application/mb.py")
            with self.assertRaisesRegex(release.distribution.PackageError, "sourceMismatch"):
                release.verify_application_source(home, first, [app])
            git("update-index", "--no-assume-unchanged", "development/src/main/application/mb.py")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "Second App")
            second = git("rev-parse", "HEAD")
            with self.assertRaisesRegex(release.distribution.PackageError, "sourceMismatch"):
                release.verify_application_source(home, first, [app])
            release.verify_application_source(home, second, [app])

            extra = home / "extra.py"
            extra.write_text("untracked = True\n", encoding="utf-8")
            with self.assertRaisesRegex(release.distribution.PackageError, "sourceMismatch"):
                release.verify_application_source(home, second, [app, extra])
            release.verify_application_source(home, second, [app])


class TestRelease(unittest.TestCase):
    def test_repository_only_document_links_use_the_exact_source_commit(self):
        contents = {"docs/page.md": b"[build](building.md) [ru](building.ru.md) [use](quickstart.md)",
                    "web/main.js": b"untouched"}
        result = release.user_document_links(contents, "a" * 40)
        self.assertEqual(result["web/main.js"], contents["web/main.js"])
        self.assertIn(("/blob/" + "a" * 40 + "/development/docs/application/docs/building.md").encode(), result["docs/page.md"])
        self.assertIn(b"/development/docs/application/docs/building.ru.md)", result["docs/page.md"])
        self.assertIn(b"[use](quickstart.md)", result["docs/page.md"])
        self.assertEqual(contents["docs/page.md"].count(b"https://"), 0)

    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.home = Path(self.box.name) / "source"
        self.home.mkdir()
        self.out = Path(self.box.name) / "output"
        for name in ("mb.py", "mb_distribution.py", "mb_paths.py", "update.py", "morphbench/__init__.py",
                     "morphbench/api.py", "morphbench/config.py", "LICENSE", "launcher/mb.py",
                     "locale/en/launcher.json", "locale/ru/launcher.json"):
            path = self.home / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"# fixture")
        (self.home / "dependencies.json").write_bytes((common.BUILD / "dependencies.json").read_bytes())
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(release, "HERE", self.home).start()

    def run_release(self, *args):
        with contextlib.redirect_stdout(Output()), contextlib.redirect_stderr(io.StringIO()):
            return release.main(["--version", "0.7.0", "--out", str(self.out),
                                 "--source-commit", "a" * 40, *args])

    def test_default_build_accepts_system_python_without_any_runtime_input(self):
        self.assertEqual(self.run_release(), 0)
        archive = self.out / "morphbench-application-0.7.0.zip"
        manifest, contents = release.distribution.read_application(archive)
        self.assertTrue(manifest["systemPython"])
        self.assertEqual(manifest["requiresRuntime"], {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"})
        self.assertEqual(set(contents), set(manifest["files"]))
        self.assertNotIn("launcher/python/python.exe", contents)

    def test_stray_interpreter_and_programs_never_enter_the_application(self):
        for name in ("morphbench.exe", "python/python.exe", "app/NewTool.exe",
                     "launcher/python/python.exe", "launcher/runtime-manifest.json"):
            path = self.home / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"MZ")
        self.run_release()
        archive = self.out / "morphbench-application-0.7.0.zip"
        with zipfile.ZipFile(archive) as package:
            self.assertFalse(any(n.endswith((".exe", ".dll", ".pyc", "runtime-manifest.json"))
                                 for n in package.namelist()))

    def test_bad_version_never_discards_previous_stage(self):
        stage = self.out / "morphbench-0.7.0"
        stage.mkdir(parents=True)
        marker = stage / "keep.txt"
        marker.write_text("previous build")
        for label in ("../escape", "0.7.0/../../source", "C:/elsewhere"):
            with self.assertRaises(SystemExit) as caught:
                self.run_release("--version", label)
            self.assertEqual(caught.exception.code, 2)
        self.assertEqual(marker.read_text(), "previous build")

    def test_launcher_sources_and_standalone_icon_do_not_ship(self):
        icon = self.home / "launcher" / "morphbench.ico"
        icon.parent.mkdir(exist_ok=True)
        icon.write_bytes(b"icon")
        for name in ("morphbench.cs", "build.cmd", "morphbench.manifest", "make-icon.py"):
            (icon.parent / name).write_text("developer build input")
        selected = release.own_files(self.home)
        self.assertEqual([path.name for path in selected if path.parent == icon.parent], ["mb.py"])

    def test_builder_catalogues_stay_in_source_only(self):
        language = self.home / "locale" / "en"
        language.mkdir(parents=True, exist_ok=True)
        builder = language / "release.json"
        builder.write_text('{"release.key": "builder text"}')
        runtime = language / "page.json"
        runtime.write_text('{"page.key": "runtime text"}')
        self.assertEqual(release._texts(), {"release.key": "builder text"})
        self.assertNotIn(builder, release.own_files(self.home))
        self.assertIn(runtime, release.own_files(self.home))

    def test_developer_instructions_stay_in_repository_not_release(self):
        docs = self.home / "docs"
        docs.mkdir()
        guide = docs / "quickstart.md"
        guide.write_text("user instructions")
        instructions = [self.home / "CLAUDE.md", self.home / "AGENTS.md", self.home / "SKILL.md",
                        docs / "CLAUDE.md", docs / "agents.md", docs / "SKILL.md",
                        docs / "building.md", docs / "building.ru.md",
                        docs / "launcher-protocol.md", docs / "launcher-protocol.ru.md"]
        for path in instructions:
            path.write_text("repository developer instructions")
        selected = set(release.own_files(self.home))
        self.assertIn(guide, selected)
        self.assertTrue(selected.isdisjoint(instructions))
        self.assertTrue(all(path.is_file() for path in instructions))


class TestCombinedRelease(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.folder = Path(self.box.name)
        self.out = self.folder / "output"
        self.app_zip, self.runtime_zip = self.folder / "app.zip", self.folder / "runtime.zip"
        self.native = {name: b"native " + name.encode() for name in (
            "morphbench.exe", "python/python.exe", "vendor/numpy/__init__.py", "vendor/PIL/__init__.py",
            "vendor/io_scene_nifly/NiflyDLL.dll", "vendor/io_scene_nifly/pyn/pynifly.py",
            "vendor/io_scene_nifly/tri/trifile.py", "vendor/io_scene_nifly/tri/tripfile.py")}
        self.runtime = {"schemaVersion": 1, "kind": "runtime", "name": "morphbench",
                        "id": "runtime-3-win64", "platform": "win-amd64", "python": "3.12.8",
                        "applicationApi": 1, "pythonAbi": "cp312-win_amd64", "launcherHostProtocol": 1,
                        "files": {name: release.distribution.digest(data) for name, data in self.native.items()}}
        self.runtime["contentHash"] = release.distribution.digest(release.distribution.canonical(self.runtime))
        self.application = {"app/" + name: b"# application " + name.encode() for name in (
            "mb.py", "mb_paths.py", "mb_distribution.py", "update.py", "morphbench/__init__.py",
            "morphbench/api.py", "morphbench/config.py", "LICENSE")}
        self.application.update({"launcher/mb.py": b"# current shim",
                                 "launcher/locale/en/launcher.json": b"{}",
                                 "launcher/locale/ru/launcher.json": b"{}"})
        self.app = {"schemaVersion": 2, "kind": "application", "name": "morphbench", "version": "0.8.7",
                    "layout": release.distribution.STRUCTURED, "launcherHostProtocols": [1],
                    "requiresRuntime": {"apiVersion": 1, "pythonAbi": "cp312-win_amd64"},
                    "files": {name: release.distribution.digest(data) for name, data in self.application.items()}}
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(release, "HERE", self.folder).start()
        self.write_packages()

    def write_packages(self, extra=()):
        self.runtime_bytes = json.dumps(self.runtime, indent=3).encode()
        self.app_bytes = json.dumps(self.app, indent=3).encode()
        with zipfile.ZipFile(self.runtime_zip, "w") as package:
            for name, data in {**self.native, "runtime-manifest.json": self.runtime_bytes,
                               "mb.py": b"# older App-owned shim"}.items():
                package.writestr("root/Morphbench/launcher/" + name, data)
            for name, data in extra:
                package.writestr(name, data)
        with zipfile.ZipFile(self.app_zip, "w") as package:
            for name, data in {**self.application, "application-manifest.json": self.app_bytes}.items():
                package.writestr("root/Morphbench/" + name, data)
            package.writestr("root/Morphbench/plugins/", b"")

    def run_release(self, *args, package="combined"):
        with contextlib.redirect_stdout(Output()) as output, contextlib.redirect_stderr(io.StringIO()):
            result = release.main(["--package", package, "--application-from", str(self.app_zip),
                                   "--runtime-from", str(self.runtime_zip), "--out", str(self.out), *args])
        self.paths = output.getvalue().splitlines()
        return result

    def prepare_github(self):
        self.out.mkdir()
        self.full = self.out / "morphbench-0.8.7-win64.7z"
        self.full.write_bytes(b"7z\xbc\xaf'\x1c" + b"tested archive")
        self.source = self.out / "morphbench-nifly-corresponding-source.zip"
        self.source.write_bytes(b"corresponding source")
        self.launcher = self.out / "morphbench-launcher-v3-win64.zip"
        self.sums = self.out / "SHA256SUMS.txt"
        pin = {"id": self.runtime["id"], "archiveSha256": hashlib.sha256(self.runtime_zip.read_bytes()).hexdigest(),
               "correspondingNativeSource": {"sha256": hashlib.sha256(self.source.read_bytes()).hexdigest()}}
        (self.folder / "runtime-lock.json").write_text(json.dumps(pin), encoding="utf-8")

    def test_github_includes_original_launcher_and_only_four_archives_in_sums(self):
        self.prepare_github()
        (self.out / "private.zip").write_bytes(b"unrelated")
        self.assertEqual(self.run_release("--list", package="github"), 0)
        preview = self.paths
        self.assertEqual(len(preview), 5)
        self.assertEqual(set(self.out.iterdir()), {self.full, self.source, self.out / "private.zip"})
        self.assertEqual(self.run_release(package="github"), 0)
        self.assertEqual(self.paths, preview)
        app = self.out / "morphbench-application-0.8.7.zip"
        outputs = [self.full, app, self.launcher, self.source]
        self.assertEqual(list(map(Path, self.paths)), [*outputs, self.sums])
        self.assertEqual(self.launcher.read_bytes(), self.runtime_zip.read_bytes())
        self.assertEqual(app.read_bytes(), self.app_zip.read_bytes())
        expected = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in outputs)
        self.assertEqual(self.sums.read_bytes(), expected.encode("ascii"))
        self.assertEqual(self.run_release(package="github"), 0)

    def test_github_rejects_repacked_launcher_even_with_the_same_payload(self):
        self.prepare_github()
        with zipfile.ZipFile(self.runtime_zip, "a") as package:
            package.comment = b"rebuilt"
        self.assertEqual(self.run_release(), 0)  # All inventory entries still match.
        with self.assertRaises(SystemExit):
            self.run_release(package="github")
        self.assertFalse(self.launcher.exists())
        self.assertFalse(self.sums.exists())

    def test_github_checks_inputs_and_conflicts_before_writing(self):
        self.prepare_github()
        for file in (self.full, self.source, self.launcher, self.sums):
            with self.subTest(file=file.name):
                original = file.read_bytes() if file.exists() else None
                file.write_bytes(b"keep")
                before = {f: f.read_bytes() for f in self.out.iterdir()}
                with self.assertRaises(SystemExit):
                    self.run_release(package="github")
                self.assertEqual({f: f.read_bytes() for f in self.out.iterdir()}, before)
                if original is None:
                    file.unlink()
                else:
                    file.write_bytes(original)

    def test_combines_exact_payloads_and_raw_manifests_with_application_owned_overlay(self):
        self.assertEqual(self.run_release(), 0)
        with zipfile.ZipFile(self.out / "morphbench-0.8.7-win64.zip") as package:
            contents = {name: package.read(name) for name in package.namelist()}
        expected = {"root/Morphbench/launcher/" + name: data for name, data in self.native.items()}
        expected.update({"root/Morphbench/" + name: data for name, data in self.application.items()})
        expected.update({"root/Morphbench/launcher/runtime-manifest.json": self.runtime_bytes,
                         "root/Morphbench/application-manifest.json": self.app_bytes,
                         "root/Morphbench/plugins/": b""})
        self.assertEqual(contents, expected)

    def test_mismatched_host_refuses_without_overwriting_previous_archive(self):
        self.run_release()
        archive = self.out / "morphbench-0.8.7-win64.zip"
        before = archive.read_bytes()
        self.app["launcherHostProtocols"] = [2]
        self.write_packages()
        with self.assertRaises(SystemExit):
            self.run_release()
        self.assertEqual(archive.read_bytes(), before)

    def test_native_library_larger_than_application_file_limit_keeps_exact_bytes(self):
        name = "vendor/numpy.libs/openblas.dll"
        self.native[name] = b"MZ" + b"x" * release.distribution.MAX_FILE
        self.runtime["files"][name] = release.distribution.digest(self.native[name])
        self.runtime.pop("contentHash")
        self.runtime["contentHash"] = release.distribution.digest(release.distribution.canonical(self.runtime))
        self.write_packages()
        self.assertEqual(self.run_release(), 0)
        with zipfile.ZipFile(self.out / "morphbench-0.8.7-win64.zip") as package:
            self.assertEqual(package.read("root/Morphbench/launcher/" + name), self.native[name])

    def test_runtime_or_application_hash_tampering_refuses_before_output(self):
        for files, name in ((self.native, "morphbench.exe"), (self.application, "app/mb.py")):
            original = files[name]
            files[name] = b"changed"
            self.write_packages()
            with self.assertRaises(SystemExit):
                self.run_release()
            self.assertFalse(self.out.exists())
            files[name] = original

    def test_runtime_extra_traversal_duplicate_and_case_alias_entries_refuse(self):
        for name in ("root/Morphbench/launcher/tests/example.py", "root/Morphbench/../escape.txt",
                     "root/Morphbench/launcher/MORPHBENCH.EXE", "root/Morphbench/launcher/runtime-manifest.json"):
            with self.subTest(name=name), mock.patch("warnings.warn"):
                self.write_packages([(name, b"unaccounted")])
                with self.assertRaises(SystemExit):
                    self.run_release()
                self.assertFalse(self.out.exists())

    def test_flat_layout_or_wrong_version_and_unsupported_build_flags_refuse(self):
        for args in (("--layout", "flat"), ("--version", "0.8.8"), ("--no-python",), ("--stage-only",)):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.run_release(*args)
        self.assertFalse(self.out.exists())


class TestWindowsPackage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.wrapper = release.windows
        self.source = self.root / "morphbench-nifly-corresponding-source.zip"
        self.dll = self.root / "NiflyDLL.dll"
        self.dll.write_bytes(b"MZ library")
        catalog = json.loads((common.BUILD / "dependencies.json").read_text())
        native, = [d for d in catalog["dependencies"] if d.get("bundle")]
        self.assertEqual(native["name"], "PyNifly")
        native["nativeBuild"]["dllSha256"] = release.distribution.file_digest(self.dll)
        self.meta = json.dumps(catalog).encode()
        self.files = {"app/dependencies.json": self.meta, "app/mb.py": b"# script"}
        with zipfile.ZipFile(self.source, "w") as z:
            z.writestr("dependencies.json", self.meta)
            for name in ("pyn/pynifly.py", "pyn/parsers/common.py", "tri/trifile.py", "tri/import_tri.py",
                         "run.exe", "python/python.exe", "pyn/old.pyc", "tests/example.py", "tool.nif"):
                z.writestr("PyNifly/io_scene_nifly/" + name, name.encode())
        p = mock.patch.object(self.wrapper, "SOURCE_SHA256", release.distribution.file_digest(self.source))
        p.start()
        self.addCleanup(p.stop)

    def test_verified_native_wrapper_includes_parsers_and_licences_only(self):
        data = self.wrapper.libraries(self.root, self.meta, b"requirements")
        self.assertEqual(set(data), {"requirements.txt", *("vendor/io_scene_nifly/" + name for name in
            ("NiflyDLL.dll", "NATIVE-LICENSES.txt", "pyn/pynifly.py", "pyn/parsers/common.py", "tri/trifile.py"))})
        self.assertIn(b"GPL", data["vendor/io_scene_nifly/NATIVE-LICENSES.txt"])

    def test_missing_or_substituted_library_and_wrong_source_refuse_before_staging(self):
        out = self.root / "out"
        out.mkdir()
        saved = out / "morphbench-0.14.0-win64.7z"
        saved.write_bytes(b"previous")
        for path in (self.dll, self.source):
            original = path.read_bytes()
            for replacement in (None, b"wrong"):
                if replacement is None:
                    path.unlink()
                else:
                    path.write_bytes(replacement)
                with self.subTest(path=path, data=replacement), self.assertRaises(
                        (OSError, release.distribution.PackageError)):
                    self.wrapper.windows_package(out, {"version": "0.14.0", "systemPython": True},
                        self.files, self.root, b"requirements")
                self.assertEqual(saved.read_bytes(), b"previous")
                self.assertEqual(list(out.iterdir()), [saved])
            path.write_bytes(original)
        with self.assertRaisesRegex(release.distribution.PackageError, "changedFile"):
            self.wrapper.libraries(self.root, self.meta + b" ", b"")

    def test_system_package_refuses_launchers_and_legacy_manifests(self):
        app = {"version": "0.14.0", "systemPython": True}
        for path in ("launcher/morphbench.exe", "launcher/python/site.py", "app/a.pyd"):
            with self.assertRaisesRegex(release.distribution.PackageError, "archive"):
                self.wrapper.windows_package(self.root, app, dict(self.files, **{path: b"x"}), self.root, b"")
        with self.assertRaisesRegex(release.distribution.PackageError, "manifest"):
            self.wrapper.windows_package(self.root, {}, self.files, self.root, b"")


if __name__ == "__main__":
    common.main()
