"""Build the pinned native dependency; generated sources, binaries and logs stay in --out.

The source archive is a separate developer asset, separate from the user application. It contains
both complete native source inputs, licences, this recipe and its dependency metadata.
The output identity is recorded separately and checked again by the Windows archive builder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def checkout(folder, repository, commit, sparse=()):
    if folder.exists():
        actual = subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"], text=True).strip()
        if actual != commit:
            raise ValueError("Existing checkout is not the pinned commit: " + str(folder))
        run("git", "-C", str(folder), "diff", "--quiet", "HEAD", "--")
        return
    run("git", "init", str(folder))
    run("git", "-C", str(folder), "remote", "add", "origin", repository + ".git")
    if sparse:
        run("git", "-C", str(folder), "sparse-checkout", "init", "--no-cone")
        run("git", "-C", str(folder), "sparse-checkout", "set", "--no-cone", "--stdin",
            input="\n".join(sparse) + "\n", text=True)
    run("git", "-C", str(folder), "fetch", "--depth=1", "--filter=blob:none", "origin", commit)
    run("git", "-C", str(folder), "checkout", "--detach", "FETCH_HEAD")


def static_project(root):
    project = root / "PyNifly/NiflyDLL/NiflyDLL.vcxproj"
    ns = {"m": "http://schemas.microsoft.com/developer/msbuild/2003"}
    ET.register_namespace("", ns["m"])
    tree = ET.parse(project)
    group, = (item for item in tree.findall("m:ItemDefinitionGroup", ns)
              if item.get("Condition") == "'$(Configuration)|$(Platform)'=='Release|x64'")
    prefix = "{" + ns["m"] + "}"
    compile = group.find("m:ClCompile", ns)
    ET.SubElement(compile, prefix + "RuntimeLibrary").text = "MultiThreaded"
    ET.SubElement(compile, prefix + "DebugInformationFormat").text = "None"
    compile.find("m:AdditionalOptions", ns).text = (
        f'/bigobj /Brepro /experimental:deterministic /MP4 "/pathmap:{root}=Nifly" %(AdditionalOptions)')
    link = group.find("m:Link", ns)
    link.find("m:GenerateDebugInformation", ns).text = "false"
    ET.SubElement(link, prefix + "AdditionalOptions").text = "/Brepro %(AdditionalOptions)"
    generated = project.with_name("NiflyDLL.static.vcxproj")
    tree.write(generated, encoding="utf-8", xml_declaration=True)
    return generated


WRAPPER = ("NiflyDLL", "LICENSE", "io_scene_nifly/pyn", "io_scene_nifly/tri")
LIBRARY = ("src", "include", "external", "LICENSE", "CMakeLists.txt", "cmake")


def tracked_sources(folder, commit, paths):
    # git archive can fetch every omitted binary of a partial clone. Request only
    # the pinned blobs we actually ship, independent of local line-ending filters.
    git = ["git", "-C", str(folder)]
    entries = subprocess.check_output([*git, "ls-tree", "-r", commit, "--", *paths], text=True)
    blobs = {}
    for line in entries.splitlines():
        spec, name = line.split("\t", 1)
        if name.startswith("NiflyDLL/out/"):
            continue
        mode, kind, sha = spec.split()
        if mode not in ("100644", "100755") or kind != "blob" or Path(name).suffix.lower() in (
                ".exe", ".dll", ".obj", ".lib", ".pdb", ".nif"):
            raise ValueError("Unexpected source archive input: " + name)
        blobs[name] = sha
    data = subprocess.check_output([*git, "cat-file", "--batch"],
                                   input="".join(sha + "\n" for sha in blobs.values()).encode())
    offset = 0
    for name, sha in blobs.items():
        start = data.index(b"\n", offset) + 1
        actual, kind, size = data[offset:start].decode().split()
        end = start + int(size)
        if actual != sha or kind != "blob" or data[end:end+1] != b"\n":
            raise ValueError("Invalid git blob: " + name)
        yield folder.name + "/" + name, data[start:end]
        offset = end + 1


def source_archive(root, pin, metadata):
    files = dict(tracked_sources(root / "PyNifly", pin["wrapperCommit"], WRAPPER))
    files.update(tracked_sources(root / "Nifly", pin["libraryCommit"], LIBRARY))
    files["build-nifly.py"] = Path(__file__).read_text(encoding="utf-8").encode()
    files["dependencies.json"] = metadata.read_text(encoding="utf-8-sig").encode()
    pins = {"wrapperCommit": pin["wrapperCommit"], "libraryCommit": pin["libraryCommit"],
            "files": {name: digest(data) for name, data in files.items()}}
    files["SOURCE-PINS.json"] = json.dumps(pins, indent=2).encode()
    files["README.txt"] = ("Run: python build-nifly.py --out .\n"
        f"Requires Windows, Visual Studio C++ tools {pin['compilerToolsVersion']} "
        f"and Windows SDK {pin['windowsTargetPlatformVersion']}.\n"
        "Both pinned source trees and their licences are included. Output DLL, objects and logs remain here.\n").encode()
    path = root / "morphbench-nifly-corresponding-source.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, default=Path(__file__).with_name("dependencies.json"))
    parser.add_argument("--msbuild", type=Path)
    parser.add_argument("--sources-only", action="store_true")
    args = parser.parse_args()
    pin = next(dep["nativeBuild"] for dep in json.loads(args.metadata.read_text(encoding="utf-8-sig"))["dependencies"]
               if dep["name"] == "PyNifly")
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=True)
    source_pins = root / "SOURCE-PINS.json"
    if source_pins.is_file():
        manifest = json.loads(source_pins.read_text())
        if any(manifest[key] != pin[key] for key in ("wrapperCommit", "libraryCommit")):
            raise ValueError("Source archive pins do not match dependency metadata")
        for name, checksum in manifest["files"].items():
            if digest((root / name).read_bytes()) != checksum:
                raise ValueError("Changed source archive input: " + name)
    else:
        checkout(root / "PyNifly", pin["wrapperRepository"], pin["wrapperCommit"],
                 ["/" + path for path in WRAPPER] + ["!/NiflyDLL/out/"])
        checkout(root / "Nifly", pin["libraryRepository"], pin["libraryCommit"],
                 ["/" + path for path in LIBRARY])
        archive = source_archive(root, pin, args.metadata)
        print("Corresponding source:", archive, digest(archive.read_bytes()))
    if args.sources_only:
        return
    project = static_project(root)
    msbuild = args.msbuild
    if msbuild is None:
        vswhere = Path("C:/Program Files (x86)/Microsoft Visual Studio/Installer/vswhere.exe")
        installation = subprocess.check_output([str(vswhere), "-latest", "-products", "*",
            "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"], text=True).strip()
        msbuild = Path(installation) / "MSBuild/Current/Bin/MSBuild.exe"
    run(str(msbuild), str(project), "/p:WindowsTargetPlatformVersion=" + pin["windowsTargetPlatformVersion"], "/m:4", "/t:Rebuild", "/p:Configuration=Release", "/p:Platform=x64",
        "/p:PreferredToolArchitecture=x64", "/p:WholeProgramOptimization=true",
        "/p:PlatformToolset=" + pin["msbuildPlatformAdapter"], "/p:VCToolsVersion=" + pin["compilerToolsVersion"],
        "/p:UseOfMfc=false", "/p:PostBuildEventUseInBuild=false", "/p:OutDir=" + str(root / "output-static") + "/",
        "/p:IntDir=" + str(root / "obj-static") + "/", "/v:minimal",
        "/flp:logfile=" + str(root / "build-static.log") + ";verbosity=normal")
    candidate = root / "output-static/NiflyDLL.static.dll"
    shutil.copyfile(candidate, root / "NiflyDLL.dll")
    result = dict(pin, actualDllSha256=digest(candidate.read_bytes()), dll=str(root / "NiflyDLL.dll"))
    (root / "build-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("DLL:", candidate, result["actualDllSha256"])


if __name__ == "__main__":
    main()
