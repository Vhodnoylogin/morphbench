# -*- coding: utf-8 -*-
"""Assemble and verify Application, Launcher and combined Morphbench archives.

Only creating a new native seed needs external inputs. The split, combined and
GitHub builders consume local files and never import vendor packages.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[3] / "development/src/main/application"
sys.path[:0] = [str(HERE), str(Path(__file__).resolve().parent)]
import mb_distribution as distribution  # noqa: E402

from runtime_archives import (runtime_extra, trim_runtime_contents, vendor_packages,
                              vendor_python, verify_payload, write_files)

CATALOGUE_HOME = HERE
_VAR = re.compile(r"%([^%]+)%")


def repository(home: Path) -> Path:
    """Recognize a source checkout without changing installed/flat fixture paths."""
    return home.parents[3] if home.parts[-4:] == ("development", "src", "main", "application") else home


# Source locations keyed by the stable names used in packages and flat fixtures.
SOURCE_PATHS = {
    "LICENSE": "LICENSE",
    "morphbench.exe": "target/launcher/morphbench.exe",
    "launcher/morphbench.ico": "target/launcher/morphbench.ico",
    "launcher/mb.py": "development/src/main/launcher/mb.py",
    "dependencies.json": "development/tools/release-build/dependencies.json",
    "runtime-lock.json": "development/tools/release-build/runtime-lock.json",
    "release.py": "development/tools/release-build/release.py",
    "runtime_archives.py": "development/tools/release-build/runtime_archives.py",
}
PAYLOAD_NAMES = {path: name for name, path in SOURCE_PATHS.items()}


def input_path(home: Path, name: str) -> Path:
    root = repository(home)
    if root != home and (name.startswith("docs/") or name.startswith(("README.", "CHANGELOG."))):
        return root / "development/docs/application" / name
    if root != home and name in SOURCE_PATHS:
        return root / SOURCE_PATHS[name]
    return home / name


def payload_path(path: Path, home: Path) -> str:
    """Map maintained sources/build inputs to the unchanged release namespace."""
    if path.is_relative_to(home):
        return path.relative_to(home).as_posix()
    docs = repository(home) / "development/docs/application"
    if path.is_relative_to(docs):
        return path.relative_to(docs).as_posix()
    return PAYLOAD_NAMES[path.relative_to(repository(home)).as_posix()]


def default_output(home: Path) -> Path:
    return repository(home) / "target/packages"


def check_runtime_pin(home: Path, runtime: dict) -> None:
    """Published Runtime is a pinned build dependency, not machine discovery."""
    lock = input_path(home, "runtime-lock.json")
    if repository(home) != home and lock.is_file():
        pin = json.loads(lock.read_text(encoding="utf-8"))
        if any(runtime.get(key) != pin[key] for key in ("id", "contentHash", "python")):
            raise distribution.PackageError("immutableRuntime", path=str(lock))


# ---- texts -------------------------------------------------------------------------------
# The catalogue in `morphbench/common/i18n.py` is deliberately not used here. Importing it means
# importing the workbench, and this script has to run on a machine where the workbench
# cannot start at all - no numpy, no PyNifly, nothing installed yet. So the texts are read
# with the standard library alone, from the same locale folder and the same kind of flat
# JSON file every other section uses; only one file is read, `release.json`.
#
# The language comes from MORPHBENCH_LANG. Guessing the language of the machine is the
# catalogue's job and costs far more code than this script is worth - whoever builds a
# release can say which language they want. Reading happens at import, which is before
# argparse puts its help together out of these texts.
def _texts() -> dict[str, str]:
    out: dict[str, str] = {}
    for language in ("en", os.environ.get("MORPHBENCH_LANG", "").strip().lower()):
        if not language:
            continue
        path = HERE / "locale" / language / "release.json"
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue            # a broken translation must not stop a build
        out.update({k: str(v) for k, v in data.items() if not k.startswith("#")})
    return out


TEXTS = _texts()


def t(key: str, **values) -> str:
    """The text for a key with named values put in; an unknown key is shown as itself."""
    text = TEXTS.get(key, key)
    return text % values if values else text


#: What belongs to the release. A list of what goes in, not of what stays out: anything not
#: named here will not reach the archive, however much of it lies next to us in the working copy.
CONTENT = [
    "mb.py",
    "mb_distribution.py",
    "mb_paths.py",
    "update.py",
    "morphbench.exe",
    "LICENSE",
    "README.md",
    "README.ru.md",
    "CHANGELOG.md",
    "CHANGELOG.ru.md",
    "dependencies.json",
    "morphbench/*.py",
    *(f"morphbench/{folder}/*.{suffix}" for folder in distribution.MODULE_DIRS for suffix in ("py", "js")),
    "presenters/*.py",
    "locale/*/*.json",
    "web/*.html",
    "web/*.css",
    "web/js/*.js",
    "web/addon-sdk.js",
    "docs/*.md",
    "launcher/mb.py",
]
#: What we leave out even when it matched a pattern above.
SKIP = ("__pycache__", ".pyc", "morphbench.json", "morphbench.log")
# The builder reads these catalogues from source, but release.py itself does not ship.
BUILD_CATALOGUE = "release.json"
# Guidance for repository contributors/agents is not part of the end-user package,
# even if a later instruction file lands under a broadly included documentation path.
SOURCE_ONLY_INSTRUCTIONS = frozenset(("agents.md", "claude.md", "skill.md"))
SOURCE_ONLY_DOCUMENTS = frozenset(("building.md", "building.ru.md",
                                    "launcher-protocol.md", "launcher-protocol.ru.md"))


def load_manifest(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8-sig")).get("dependencies", [])


def expand(pattern: str, home: Path) -> str:
    text = _VAR.sub(lambda m: os.environ.get(m.group(1), m.group(0)), pattern)
    if text.startswith("./") or text.startswith(".\\"):
        text = str(home / text[2:])
    return text


def own_files(home: Path) -> list[Path]:
    """The workbench's own files, by the CONTENT list, in order of name."""
    out = []
    for pattern in CONTENT:
        for found in sorted(glob.glob(str(input_path(home, pattern)))):
            p = Path(found)
            if (p.is_file() and p.name.lower() not in SOURCE_ONLY_INSTRUCTIONS | SOURCE_ONLY_DOCUMENTS
                    and not any(s in str(p) for s in SKIP)
                    and not (p.parent.parent == home / "locale"
                             and p.name == BUILD_CATALOGUE)):
                out.append(p)
    return out


def source_commit(home: Path, named: str | None = None) -> str:
    """Use an explicit release source identity, or the checkout's committed HEAD."""
    if named is None:
        result = subprocess.run(["git", "-C", str(repository(home)), "rev-parse", "HEAD"],
                                capture_output=True, text=True, timeout=15)
        named = result.stdout.strip() if result.returncode == 0 else ""
    if not re.fullmatch("[0-9a-f]{40}", named):
        raise distribution.PackageError("manifest", sourceCommit=named)
    if repository(home) != home:
        result = subprocess.run(["git", "--no-replace-objects", "-C", str(repository(home)),
                                 "rev-parse", "--verify", named + "^{commit}"],
                                capture_output=True, text=True, timeout=15)
        if result.returncode != 0 or result.stdout.strip() != named:
            raise distribution.PackageError("manifest", sourceCommit=named)
    return named


def verify_application_source(home: Path, commit: str, files: list[Path]) -> None:
    """Reject package inputs that differ from the declared Git tree."""
    root = repository(home)
    if root == home:  # Legacy flat builder and its standalone fixtures.
        return
    git = ["git", "--no-replace-objects", "-C", str(root)]
    paths = ["development/docs/application", "development/src/main/application", "development/src/main/launcher", "development/tools/release-build", "LICENSE"]
    tree = subprocess.run([*git, "ls-tree", "-r", "-z", commit, "--", *paths],
                          capture_output=True, timeout=15)
    tracked = {}
    for entry in tree.stdout.decode("utf-8").split("\0"):
        if entry:
            fields, path = entry.split("\t", 1)
            mode, kind, oid = fields.split()
            if mode in ("100644", "100755") and kind == "blob":
                tracked[path] = oid
    diff = subprocess.run([*git, "diff", "--quiet", "--no-ext-diff", "--no-textconv",
                           commit, "--", *paths], capture_output=True, timeout=15)
    inputs = sorted({path.relative_to(root).as_posix() for path in files})
    if tree.returncode or diff.returncode or not set(inputs).issubset(tracked):
        raise distribution.PackageError("sourceMismatch", sourceCommit=commit)
    # Check selected bytes even if Git's index is set to assume a path unchanged.
    # Use checkout filters so ordinary Windows line ending conversion is accepted.
    hashes = subprocess.run([*git, "hash-object", "--stdin-paths"],
                            input="".join(path + "\n" for path in inputs).encode("utf-8"),
                            capture_output=True, timeout=15)
    if hashes.returncode or hashes.stdout.decode("ascii").splitlines() != [tracked[path] for path in inputs]:
        raise distribution.PackageError("sourceMismatch", sourceCommit=commit)


def user_documents(version: str, commit: str, layout: str) -> dict[str, bytes]:
    """Package use instructions separately from the contributor-facing source README."""
    source = "https://github.com/Vhodnoylogin/morphbench/tree/" + commit
    building = "https://github.com/Vhodnoylogin/morphbench/blob/" + commit + "/development/docs/application/docs/building.md"
    documents = {"SOURCE.md": (t("release.sourceNotice", source=source, building=building)
                                + "\n").encode("utf-8")}
    for language, name in (("en", "README.md"), ("ru", "README.ru.md")):
        catalog = json.loads((CATALOGUE_HOME / "locale" / language / "release.json").read_text(
            encoding="utf-8-sig"))
        key = "release.packageReadme" if layout == "structured" else "release.packageReadmeFlat"
        documents[name] = (catalog[key] % {
            "version": version, "entry": "../launcher/morphbench.exe" if layout == "structured"
            else "morphbench.exe"} + "\n").encode("utf-8")
    return documents


def user_document_links(contents: dict[str, bytes], commit: str) -> dict[str, bytes]:
    """Keep links to repository-only guides usable without shipping build material."""
    base = "https://github.com/Vhodnoylogin/morphbench/blob/" + commit + "/development/docs/application/docs/"
    return {name: (re.sub(r"\((building(?:\.ru)?\.md|launcher-protocol(?:\.ru)?\.md)\)",
                         lambda match: "(" + base + match[1] + ")", data.decode("utf-8"))
                   .encode("utf-8") if name.endswith(".md") else data)
            for name, data in contents.items()}


def find_folder(dep: dict, home: Path, named: str | None) -> Path | None:
    """The folder of a dependency on the builder's machine: either the one named by an
    argument, or one found by the search patterns and then identified by the files inside -
    so that a folder of the same name belonging to something else is not taken."""
    proof = [str(p) for p in dep.get("proof", [])]

    def fits(folder: Path) -> bool:
        return folder.is_dir() and all((folder / p).is_file() for p in proof)

    if named:
        folder = Path(named)
        if not fits(folder):
            raise SystemExit(t("release.notTheFolder", folder=folder,
                               files=", ".join(proof), name=dep.get("name")))
        return folder
    for pattern in [str(p) for p in dep.get("search", [])]:
        for candidate in sorted(glob.glob(expand(pattern, home)), reverse=True):
            if fits(Path(candidate)):
                return Path(candidate)
    return None


# ---- laying the dependencies in ------------------------------------------------------------
def vendor_folder(dep: dict, home: Path, stage: Path, named: str | None) -> str:
    folder = find_folder(dep, home, named)
    if folder is None:
        raise SystemExit(t("release.noFolder", name=dep["name"],
                           source=dep.get("source", "")))
    target = stage / str(dep.get("into") or ("vendor/" + dep["name"]))
    junk = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyi", "test", "tests", "docs", "*.md")
    # `keep` names what we actually use, and it is an allow-list for the same reason CONTENT
    # is: a later version of somebody else's add-on can grow a new folder, and a deny-list
    # would carry it in without anyone noticing. Absent `keep`, the whole folder travels.
    keep = [str(k) for k in dep.get("keep", [])]
    if keep:
        target.mkdir(parents=True, exist_ok=True)
        for name in keep:
            src = folder / name
            if not src.exists():
                raise SystemExit(t("release.noPart", part=name, name=dep["name"],
                                   folder=str(folder)))
            if src.is_dir():
                shutil.copytree(src, target / name, dirs_exist_ok=True, ignore=junk)
            else:
                dst = target / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        return "%s <- %s (%s)" % (target.relative_to(stage), folder, ", ".join(keep))
    shutil.copytree(folder, target, dirs_exist_ok=True, ignore=junk)
    return "%s <- %s" % (target.relative_to(stage), folder)


def third_party(deps: list[dict], stage: Path, version: str) -> None:
    """The list of third-party work inside the package: what it is, what it is for, under
    which licence and where its sources are. The GPL requires this to travel with the binary.

    Only the frame of the document is ours to translate; the entries are copied from
    `dependencies.json` exactly as written there, and that file is in English.
    """
    lines = ["# " + t("release.tpTitle", version=version), "",
             t("release.tpIntro"), ""]
    for dep in deps:
        inside = (t("release.tpInside", into=dep["into"]) if dep.get("bundle")
                  else t("release.tpOutside"))
        lines += ["## %s — %s" % (dep["name"], dep.get("license", t("release.tpNoLicense"))),
                  "", t("release.tpWhy", why=dep.get("why", "")), "", "%s" % inside,
                  t("release.tpSource", source=dep.get("source", t("release.tpNoSource"))), ""]
    lines += ["## " + t("release.tpOwnTitle"), "", t("release.tpOwnBody"), ""]
    (stage / "THIRD-PARTY.md").write_text("\n".join(lines), encoding="utf-8")


def application_files(home: Path) -> list[Path]:
    """The application namespace is shared with the installer, never a deny-list."""
    return [path for path in own_files(home)
            if (name := payload_path(path, home)) != "launcher/mb.py" and distribution.flat_app_path(name)]


def source_bytes(path: Path, *, launcher=False) -> bytes:
    """Package checkout text consistently, retaining the pinned launcher and license bytes."""
    data = path.read_bytes()
    if path.name != "LICENSE" and path.suffix not in (".py", ".json", ".md", ".css", ".html", ".js"):
        return data
    lines = data.replace(b"\r\n", b"\n")
    return lines.replace(b"\n", b"\r\n") if launcher or path.name == "LICENSE" else lines


def launcher_overlay() -> dict[str, Path]:
    """Both structured archives ship the same Application-owned host files."""
    return {"mb.py": input_path(HERE, "launcher/mb.py"),
            **{name: HERE / name for name in ("locale/en/launcher.json", "locale/ru/launcher.json")}}


def _publish_split(stage: Path, out: Path, name: str, manifest: dict, stage_only: bool,
                   layout="flat") -> None:
    marker = (distribution.RUNTIME_MANIFEST if manifest["kind"] == "runtime"
              else distribution.APP_MANIFEST)
    distribution.validate_manifest(manifest, manifest["kind"])
    (stage / marker).write_bytes(distribution.canonical(manifest))
    target = out / name
    if (target.is_symlink() or target.resolve().parent != out
            or HERE.resolve().is_relative_to(target)):
        raise distribution.PackageError("unsafePath", path=str(target))
    if target.exists():
        distribution.checked_root(target)
    # A runtime label must never silently acquire different bytes in the same output.
    if target.exists() and manifest["kind"] == "runtime":
        existing = distribution.read_json(target / marker)
        if existing != manifest:
            raise distribution.PackageError("immutableRuntime", path=str(target))
        distribution.verify_files(target, manifest)
    elif target.exists():
        shutil.rmtree(target)
    if not target.exists():
        os.replace(stage, target)
    overlay = {}
    if layout == "structured" and manifest["kind"] == "runtime":
        # The unchanged EXE requires mb.py beside itself BEFORE Python can locate
        # App elsewhere. This explicit App-owned overlay is repeated in both ZIPs
        # byte-for-byte; it is not part of the immutable native Runtime inventory.
        overlay = {path: source_bytes(source, launcher=True) for path, source in launcher_overlay().items()}
        for path, data in overlay.items():
            destination = distribution.safe_path(target, path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
    if not stage_only:
        # Use the inventory even when reusing an existing Runtime stage. A local log,
        # cache or user file added beside it must never leak into the archive.
        archive = str(out / (name + ".zip"))
        is_application = manifest["kind"] == "application"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
            prefix = ("root/Morphbench/" + ("launcher/" if manifest["kind"] == "runtime" else "")
                      if layout == "structured" else name + "/")
            for path in sorted([*manifest["files"], marker, *overlay]):
                source = distribution.safe_path(target, path)
                member = zipfile.ZipInfo(prefix + path)
                member.create_system = 3
                member.external_attr = 0o100644 << 16
                package.writestr(member, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
            if layout == "structured" and is_application:
                # User/plugin-owned, intentionally absent from the App inventory.
                plugins = zipfile.ZipInfo("root/Morphbench/plugins/")
                plugins.create_system = 3
                plugins.external_attr = (0o40755 << 16) | 0x10
                package.writestr(plugins, b"")
        if is_application:
            distribution.read_application(Path(archive))  # Inspect the actual finished ZIP too.
        else:
            with zipfile.ZipFile(archive) as package:
                expected = {prefix + path: checksum for path, checksum in manifest["files"].items()}
                expected[prefix + marker] = distribution.digest(distribution.canonical(manifest))
                expected.update({prefix + path: distribution.digest(data) for path, data in overlay.items()})
                if (len(package.namelist()) != len(expected) or set(package.namelist()) != set(expected)
                        or any(distribution.digest(package.read(path)) != checksum
                               for path, checksum in expected.items())):
                    raise distribution.PackageError("archive")
        print(t("release.archive", path=archive, size=Path(archive).stat().st_size / 1048576.0))
    print(t("release.staged", path=target))


def split_release(args, parser) -> int:
    """No compiler, pip, network or native import in either split packaging operation.

    Runtime is seeded from an audited complete distribution, or copied from an
    already pinned Runtime. Future application builds need only its manifest.
    """
    if args.no_vendor or args.no_python or args.pynifly:
        parser.error(t("release.splitFlags"))
    if args.new_runtime and args.package != "runtime":
        parser.error(t("release.splitFlags"))
    out = (Path(args.out) if args.out else default_output(HERE)).resolve()
    layout = getattr(args, "layout", "flat")
    if args.package == "application":
        if not args.runtime:
            parser.error(t("release.needRuntime"))
        runtime = distribution.validate_manifest(distribution.read_json(Path(args.runtime)), "runtime")
        check_runtime_pin(HERE, runtime)
        files = application_files(HERE)
        if args.list:
            for path in files:
                print(payload_path(path, HERE))
            return 0
        commit = source_commit(HERE, args.source_commit)
        overlay = {"launcher/" + name: source for name, source in launcher_overlay().items()
                   if layout == "structured" or (name == "mb.py" and source.is_file())}
        metadata = [input_path(HERE, name) for name in ("release.py", "runtime_archives.py", "runtime-lock.json")]
        metadata.extend(CATALOGUE_HOME / "locale" / lang / "release.json" for lang in ("en", "ru"))
        verify_application_source(HERE, commit, [*files, *overlay.values(), *metadata])
        contents = {payload_path(path, HERE): source_bytes(path) for path in files}
        contents.update(user_documents(args.version, commit, layout))
        contents = user_document_links(contents, commit)
        if layout == "structured":
            contents = {"app/" + name: data for name, data in contents.items()}
        contents.update({name: source_bytes(path, launcher=True) for name, path in overlay.items()})
        for name, data in contents.items():
            distribution.check_application_file(name, data)
        if len(contents) > distribution.MAX_FILES or sum(map(len, contents.values())) > distribution.MAX_TOTAL:
            raise distribution.PackageError("archive")
        contract = distribution.runtime_contract(runtime)
        if contract is None:
            raise distribution.PackageError("runtimeMismatch")
        manifest = {"schemaVersion": 2, "kind": "application", "name": "morphbench",
                    "version": args.version, "license": "GPL-3.0",
                    "launcherHostProtocols": [distribution.LAUNCHER_HOST_PROTOCOL],
                    "sourceCommit": commit, "requiresRuntime": contract,
                    "files": {name: distribution.digest(data) for name, data in contents.items()}}
        # Keep the installer contract readable by existing updaters. Old applications
        # never opt into a newer Python ABI merely because the runtime is installed.
        if contract["pythonAbi"] != distribution.PYTHON_ABI:
            manifest["additionalPythonAbis"] = [contract["pythonAbi"]]
            manifest["requiresRuntime"] = dict(contract, pythonAbi=distribution.PYTHON_ABI)
        if layout == "structured":
            manifest["layout"] = distribution.STRUCTURED
        distribution.validate_manifest(manifest, "application")
        name = "morphbench-application-" + args.version
    else:
        if not args.runtime_from:
            parser.error(t("release.needRuntimeSeed"))
        seed = distribution.checked_root(Path(args.runtime_from))
        marker = seed / distribution.RUNTIME_MANIFEST
        if marker.exists():
            if args.new_runtime:
                raise distribution.PackageError("immutableRuntime", path=str(marker))
            manifest = distribution.validate_manifest(distribution.read_json(marker), "runtime")
            if manifest["id"] != "runtime-" + args.runtime_version + "-win64":
                raise distribution.PackageError("immutableRuntime", path=str(seed))
            distribution.verify_files(seed, manifest)
            contents = {name: distribution.safe_path(seed, name).read_bytes() for name in manifest["files"]}
        else:
            identity = "runtime-" + args.runtime_version + "-win64"
            if args.new_runtime:
                pin_path = input_path(HERE, "runtime-lock.json")
                lock = distribution.read_json(pin_path) if pin_path.is_file() else {}
                if identity in (distribution.LEGACY_RUNTIME[0], lock.get("id"), *lock.get("priorIds", ())):
                    raise distribution.PackageError("immutableRuntime", path=identity)
            # Consume only named runtime partitions of the complete audited release.
            names = ["morphbench.exe"]
            for folder in (("python", "vendor") if args.new_runtime else ("python", "vendor", "launcher")):
                tree = distribution.safe_path(seed, folder)
                if not tree.is_dir():
                    raise distribution.PackageError("runtimeMissing", path=folder)
                for path in sorted(tree.rglob("*")):
                    if distribution._linked(path):
                        raise distribution.PackageError("unsafePath", path=str(path))
                    if path.is_file():
                        relative = path.relative_to(seed).as_posix()
                        if args.new_runtime and runtime_extra(relative):
                            continue
                        if (any(part in ("tests", "test", "__pycache__") for part in path.relative_to(tree).parts)
                                or path.suffix == ".pyi"
                                or (folder != "python" and path.suffix == ".pyc")
                                or (args.new_runtime and path.suffix.lower() in (".zip", ".7z"))):
                            raise distribution.PackageError("runtimeJunk", path=relative)
                        names.append(relative)
            contents = {name: distribution.safe_path(seed, name).read_bytes() for name in names}
            contents["RUNTIME-LICENSE"] = distribution.safe_path(seed, "LICENSE").read_bytes()
            if not args.new_runtime:
                contents["RUNTIME-THIRD-PARTY.md"] = distribution.safe_path(seed, "THIRD-PARTY.md").read_bytes()
                contents["runtime-dependencies.json"] = distribution.safe_path(seed, "dependencies.json").read_bytes()
            # Existing full archives state the actual interpreter, avoiding a guessed ABI.
            seed_manifest = distribution.read_json(distribution.safe_path(seed, "manifest.json"))
            manifest = {"schemaVersion": 1, "kind": "runtime", "name": "morphbench",
                        "id": identity, "platform": "win-amd64",
                        "python": seed_manifest.get("python"), "license": "GPL-3.0"}
            if args.new_runtime:
                commit = source_commit(HERE, args.source_commit)
                tools = Path(__file__).parent
                verify_application_source(HERE, commit, [
                    *(tools / name for name in ("release.py", "runtime_archives.py", "dependencies.json",
                                               "build-nifly.py", "build.cmd", "make-icon.py")),
                    *(HERE.parent / "launcher" / name for name in ("morphbench.cs", "morphbench.manifest")),
                    *(HERE / "locale" / lang / "release.json" for lang in ("en", "ru")),
                    *launcher_overlay().values(), input_path(HERE, "LICENSE")])
                contents = trim_runtime_contents(contents)
                deps = json.loads(input_path(HERE, "dependencies.json").read_text(encoding="utf-8-sig"))
                if str(deps["launcherHost"]["version"]) != args.runtime_version:
                    raise distribution.PackageError("runtimeMismatch", path=identity)
                packages = verify_payload(contents, deps, manifest["python"])
                abi = distribution.python_abi(manifest["python"])
                wrapper = packages["PyNifly"]
                native = wrapper["nativeBuild"]
                contents["vendor/io_scene_nifly/NATIVE-LICENSES.txt"] = native["notices"].encode("utf-8")
                deps["release"] = {"sourceCommit": commit, "runtimeId": identity,
                    "applicationApi": distribution.APPLICATION_API, "pythonAbi": abi,
                    "launcherHostProtocol": distribution.LAUNCHER_HOST_PROTOCOL}
                contents["runtime-dependencies.json"] = distribution.canonical(deps)
                source = "https://github.com/Vhodnoylogin/morphbench/tree/" + commit
                building = "https://github.com/Vhodnoylogin/morphbench/blob/" + commit + "/development/docs/application/docs/building.md"
                contents["RUNTIME-THIRD-PARTY.md"] = (t("release.runtimeNotice", source=source,
                    building=building, python=manifest["python"], abi=abi, host=args.runtime_version,
                    wrapper=wrapper["version"], numpy=packages["numpy"]["version"],
                    pillow=packages["pillow"]["version"],
                    pythonTag=manifest["python"].replace(".", ""),
                    wrapperSource=native["wrapperRepository"] + "/tree/" + native["wrapperCommit"],
                    librarySource=native["libraryRepository"] + "/tree/" + native["libraryCommit"],
                    recipeSource="https://github.com/Vhodnoylogin/morphbench/blob/" + commit + "/" + native["recipe"])
                    + "\n").encode("utf-8")
                manifest.update(sourceCommit=commit, applicationApi=distribution.APPLICATION_API,
                                pythonAbi=abi,
                                launcherHostProtocol=distribution.LAUNCHER_HOST_PROTOCOL)
            manifest["files"] = {name: distribution.digest(data) for name, data in contents.items()}
            manifest["contentHash"] = distribution.digest(distribution.canonical(manifest))
            distribution.validate_manifest(manifest, "runtime")
        if not args.new_runtime:
            check_runtime_pin(HERE, manifest)
        name = "morphbench-" + manifest["id"]
        if args.list:
            for path in sorted(contents):
                print(path)
            return 0
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".morphbench-package-", dir=out) as temporary:
        stage = Path(temporary) / name
        stage.mkdir()
        write_files(stage, contents)
        _publish_split(stage, out, name, manifest, args.stage_only, layout)
    return 0


def github_assets(out: Path, version: str, application: Path, launcher: Path, *, dry_run: bool) -> int:
    """Stage the original split ZIPs alongside the tested 7z and corresponding source."""
    pin = json.loads(input_path(HERE, "runtime-lock.json").read_text(encoding="utf-8"))
    launcher_id = pin["id"].removeprefix("runtime-")
    full = distribution.safe_path(out, f"morphbench-{version}-win64.7z")
    source = distribution.safe_path(out, "morphbench-nifly-corresponding-source.zip")
    app = distribution.safe_path(out, f"morphbench-application-{version}.zip")
    native = distribution.safe_path(out, f"morphbench-launcher-v{launcher_id}.zip")
    sums = distribution.safe_path(out, "SHA256SUMS.txt")
    # The runtime inventory excludes the app-owned shim. Check the whole ZIP
    # so a repack with a different shim cannot replace the published launcher.
    if distribution.file_digest(launcher) != pin["archiveSha256"]:
        raise distribution.PackageError("immutableRuntime", path=str(launcher))
    if distribution.file_digest(source) != pin["correspondingNativeSource"]["sha256"]:
        raise distribution.PackageError("changedFile", path=str(source))
    with full.open("rb") as stream:
        if stream.read(6) != b"7z\xbc\xaf'\x1c":
            raise distribution.PackageError("archive", path=str(full))
    archives = {full: distribution.file_digest(full), app: distribution.file_digest(application),
                native: pin["archiveSha256"], source: pin["correspondingNativeSource"]["sha256"]}
    checksums = "".join(f"{sha}  {path.name}\n" for path, sha in archives.items()).encode("ascii")
    # Check all destinations before adding anything. Never overwrite an older release.
    copies = {app: application, native: launcher}
    for path in (*copies, sums):
        expected = distribution.digest(checksums) if path == sums else archives[path]
        if path.exists() and distribution.file_digest(path) != expected:
            raise distribution.PackageError("changedFile", path=str(path))
    if not dry_run:
        for dest, src in copies.items():
            if not dest.exists():
                with src.open("rb") as reader, dest.open("xb") as writer:
                    shutil.copyfileobj(reader, writer)
                if distribution.file_digest(dest) != archives[dest]:
                    raise distribution.PackageError("changedFile", path=str(dest))
        if not sums.exists():
            with sums.open("xb") as stream:
                stream.write(checksums)
    for path in (*archives, sums):
        print(path)
    return 0


def combined_release(args, parser) -> int:
    """Combine qualified structured packages; neither payload is rebuilt or imported."""
    if (not args.runtime_from or not args.application_from or args.layout != "structured"
            or args.no_vendor or args.no_python or args.pynifly or args.new_runtime
            or args.runtime or args.stage_only or args.source_commit or args.runtime_version != "1"):
        parser.error(t("release.combinedFlags"))
    application = Path(args.application_from)
    app, app_files = distribution.read_application(application)
    if distribution.application_layout(app) != distribution.STRUCTURED:
        raise distribution.PackageError("archive")
    if args.version not in ("0.0.0", app["version"]):
        parser.error(t("release.badVersion", version=args.version))
    prefix = "root/Morphbench/"
    try:
        with zipfile.ZipFile(application) as package:
            app_files[distribution.APP_MANIFEST] = package.read(prefix + distribution.APP_MANIFEST)
    except (KeyError, zipfile.BadZipFile) as error:
        raise distribution.PackageError("archive") from error
    runtime_archive = Path(args.runtime_from)
    if runtime_archive.stat().st_size > distribution.MAX_ARCHIVE:
        raise distribution.PackageError("archive")
    contents, seen, total = {}, set(), 0
    try:
        with zipfile.ZipFile(runtime_archive) as package:
            if len(package.infolist()) > distribution.MAX_FILES + 256:
                raise distribution.PackageError("archive")
            for entry in package.infolist():
                name = distribution.relative(entry.filename.rstrip("/"))
                # Native DLLs can exceed the App text-file limit; keep the total
                # uncompressed archive budget, checked before reading each member.
                if (name.casefold() in seen or stat.S_ISLNK(entry.external_attr >> 16)
                        or entry.flag_bits & 1 or entry.file_size > distribution.MAX_TOTAL
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise distribution.PackageError("archive", path=name)
                seen.add(name.casefold())
                if entry.is_dir():
                    if name not in ("root", "root/Morphbench", "root/Morphbench/launcher") and not name.startswith(prefix + "launcher/"):
                        raise distribution.PackageError("archive", path=name)
                    continue
                if not name.startswith(prefix + "launcher/"):
                    raise distribution.PackageError("archive", path=name)
                total += entry.file_size
                if total > distribution.MAX_TOTAL:
                    raise distribution.PackageError("archive")
                contents[name[len(prefix + "launcher/"):]] = package.read(entry)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise distribution.PackageError("archive") from error
    marker = distribution.RUNTIME_MANIFEST
    if marker not in contents:
        raise distribution.PackageError("manifest")
    runtime = distribution.validate_manifest(distribution._json(contents[marker]), "runtime")
    check_runtime_pin(HERE, runtime)
    distribution.require_compatible(app, runtime)
    overlays = set(launcher_overlay())
    if set(contents) - runtime["files"].keys() - {marker} - overlays:
        raise distribution.PackageError("manifest")
    for name, checksum in runtime["files"].items():
        if name not in contents or distribution.digest(contents[name]) != checksum:
            raise distribution.PackageError("changedFile", path=name)
    for name in overlays & contents.keys():
        distribution.check_application_file("launcher/" + name, contents[name])
        if "launcher/" + name not in app_files:
            raise distribution.PackageError("manifest", path=name)
    contents = {"launcher/" + name: data for name, data in contents.items()}
    # Only the three explicitly App-owned shim/translation files may overlap.
    if (contents.keys() & app_files.keys()) - {"launcher/" + name for name in overlays}:
        raise distribution.PackageError("manifest")
    contents.update(app_files)
    names = {name.casefold() for name in contents}
    if (len(contents) > distribution.MAX_FILES or sum(map(len, contents.values())) > distribution.MAX_TOTAL
            or len(names) != len(contents) or any("/".join(name.split("/")[:index]) in names
            for name in names for index in range(1, len(name.split("/"))))):
        raise distribution.PackageError("manifest")
    out = (Path(args.out) if args.out else default_output(HERE)).resolve()
    if args.package == "github":
        return github_assets(out, app["version"], application, runtime_archive, dry_run=args.list)
    if args.list:
        for name in sorted(contents):
            print(prefix + name)
        return 0
    out.mkdir(parents=True, exist_ok=True)
    target = out / ("morphbench-" + app["version"] + "-win64.zip")
    if target.is_symlink() or target in (application.resolve(), runtime_archive.resolve()):
        raise distribution.PackageError("unsafePath", path=str(target))
    with tempfile.TemporaryDirectory(prefix=".morphbench-combine-", dir=out) as temporary:
        archive = Path(temporary) / target.name
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
            for name, data in sorted(contents.items()):
                package.writestr(zipfile.ZipInfo(prefix + name), data, compress_type=zipfile.ZIP_DEFLATED)
            package.writestr(zipfile.ZipInfo("root/Morphbench/plugins/"), b"")
        with zipfile.ZipFile(archive) as package:
            if (len(package.infolist()) != len(contents) + 1 or any(
                    package.read(prefix + name) != data for name, data in contents.items())):
                raise distribution.PackageError("archive")
        os.replace(archive, target)
    print(t("release.archive", path=target, size=target.stat().st_size / 1048576.0))
    return 0


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="release.py", description=t("release.usage"),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", default="0.0.0", help=t("release.optVersion"))
    ap.add_argument("--out", default=None, help=t("release.optOut"))
    ap.add_argument("--pynifly", default=None, help=t("release.optPynifly"))
    ap.add_argument("--dependencies-from", type=Path, help=t("release.optDependencyCache"))
    ap.add_argument("--python-version", help=t("release.optPythonVersion"))
    ap.add_argument("--no-python", action="store_true", help=t("release.optNoPython"))
    ap.add_argument("--no-vendor", action="store_true", help=t("release.optNoVendor"))
    ap.add_argument("--stage-only", action="store_true", help=t("release.optStageOnly"))
    ap.add_argument("--list", action="store_true", help=t("release.optList"))
    ap.add_argument("--package", choices=("full", "runtime", "application", "combined", "github"), default="full",
                    help=t("release.optPackage"))
    ap.add_argument("--runtime-from", help=t("release.optRuntimeFrom"))
    ap.add_argument("--application-from", help=t("release.optApplicationFrom"))
    ap.add_argument("--runtime", help=t("release.optRuntimeManifest"))
    ap.add_argument("--runtime-version", default="1", help=t("release.optRuntimeVersion"))
    ap.add_argument("--new-runtime", action="store_true", help=t("release.optNewRuntime"))
    ap.add_argument("--source-commit", help=t("release.optSourceCommit"))
    ap.add_argument("--layout", choices=("structured", "flat"), default=None,
                    help=t("release.optLayout"))
    args = ap.parse_args(argv)
    args.layout = args.layout or ("flat" if args.package == "full" else "structured")
    if args.package == "full" and args.layout != "flat":
        ap.error(t("release.fullLayout"))

    # Versions are labels, never paths. Validate before any staging folder is removed.
    if not re.fullmatch(r"[0-9][A-Za-z0-9._-]*", args.version):
        ap.error(t("release.badVersion", version=args.version))
    if args.python_version is not None and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.python_version):
        ap.error(t("release.badVersion", version=args.python_version))
    if not re.fullmatch(r"[0-9][A-Za-z0-9._-]*", args.runtime_version):
        ap.error(t("release.badVersion", version=args.runtime_version))
    if args.package != "full":
        if args.dependencies_from:
            ap.error(t("release.splitFlags"))
        try:
            if args.package in ("combined", "github"):
                return combined_release(args, ap)
            if args.application_from:
                ap.error(t("release.combinedFlags"))
            return split_release(args, ap)
        except (distribution.PackageError, OSError) as error:
            ap.error(distribution.message(error, HERE) if isinstance(error, distribution.PackageError)
                     else str(error))
    if args.runtime or args.runtime_from or args.runtime_version != "1" or args.new_runtime or args.application_from:
        ap.error(t("release.splitFlags"))

    home = HERE
    deps = load_manifest(input_path(home, "dependencies.json"))
    files = own_files(home)
    if args.list:
        for f in files:
            print("  %s" % payload_path(f, home))
        print("\n" + t("release.ownCount", count=len(files)))
        for dep in deps:
            print("  %-10s %s" % (dep["name"], t("release.listInside", into=dep.get("into"))
                                  if dep.get("bundle") else t("release.listOutside")))
        return 0

    try:
        commit = source_commit(home, args.source_commit)
    except distribution.PackageError as error:
        ap.error(distribution.message(error, home))

    runtime = [d for d in deps if d.get("bundle") and d.get("kind") == "runtime"]
    bundles_python = bool(runtime and not args.no_vendor and not args.no_python)
    if bundles_python:
        args.python_version = args.python_version or runtime[0]["version"]
        if args.python_version != runtime[0]["version"]:
            ap.error(t("release.runtimeMismatch", version=args.python_version))
    # A missing launcher used to silently produce an archive that could not be started.
    if not input_path(home, "morphbench.exe").is_file():
        ap.error(t("release.noLauncher"))
    # Discover the required external folder before discarding a previous stage.
    if not args.no_vendor:
        for dep in deps:
            if dep.get("bundle") and dep.get("kind") == "folder":
                folder = find_folder(dep, home, args.pynifly)
                if folder is None:
                    ap.error(t("release.noFolder", name=dep["name"], source=dep.get("source", "")))
                for name in dep.get("keep", []):
                    if not (folder / name).exists():
                        ap.error(t("release.noPart", part=name, name=dep["name"], folder=folder))

    out = Path(args.out) if args.out else default_output(home)
    out = out.resolve()
    stage = out / ("morphbench-%s" % args.version)
    if (stage.is_symlink() or stage.resolve().parent != out
            or home.resolve().is_relative_to(stage.resolve())):
        ap.error(t("release.badStage", path=stage))
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    for f in files:
        target = stage / payload_path(f, home)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source_bytes(f, launcher=target.parent.name == "launcher"))
    for name, data in user_documents(args.version, commit, "flat").items():
        (stage / name).write_bytes(data)
    for path in stage.rglob("*.md"):
        name = path.relative_to(stage).as_posix()
        path.write_bytes(user_document_links({name: path.read_bytes()}, commit)[name])
    print(t("release.copied", count=len(files)))

    laid = []
    if not args.no_vendor:
        packages = [d for d in deps if d.get("bundle") and d.get("kind") == "python-package"]
        laid += vendor_packages(packages, stage, args.dependencies_from)
        for dep in deps:
            if dep.get("bundle") and dep.get("kind") == "folder":
                laid.append(vendor_folder(dep, home, stage, args.pynifly))
        if bundles_python:
            laid.append(vendor_python(runtime[0], stage, args.python_version, args.dependencies_from))
    for line in laid:
        print("  %s" % line)

    actual_deps = [dict(d, bundle=bool(d.get("bundle") and not args.no_vendor
                                      and (d.get("kind") != "runtime" or bundles_python)))
                   for d in deps]
    third_party(actual_deps, stage, args.version)
    (stage / "manifest.json").write_text(json.dumps(
        {"name": "morphbench", "version": args.version, "license": "GPL-3.0", "sourceCommit": commit,
         "python": args.python_version if bundles_python else None,
         "bundled": [d["name"] for d in actual_deps if d.get("bundle")]},
        ensure_ascii=False, indent=2), encoding="utf-8")

    if args.stage_only:
        print(t("release.staged", path=stage))
        return 0
    archive = shutil.make_archive(str(out / ("morphbench-%s" % args.version)), "zip",
                                  root_dir=str(out), base_dir=stage.name)
    size = Path(archive).stat().st_size
    print(t("release.archive", path=archive, size=size / 1048576.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
