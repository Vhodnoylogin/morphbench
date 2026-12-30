"""Build the Windows package for an installed Python, with no interpreter or EXE.

The only native payload is the pinned x64 NIF library. Read its Python files
from the same corresponding-source ZIP, never from a live Blender installation.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

import mb_distribution as dist

SOURCE_ASSET = "morphbench-pynifly-30.4.0-source.zip"
SOURCE_SHA256 = "912d436b15265015bcaf4a0579e825dad11f1138e9dba7c3148f476db46dd650"


def write_files(root, files):
    for name, data in files.items():
        path = root / dist.relative(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)


def checked_file(path, expected):
    data = path.read_bytes()
    if dist.digest(data) != expected:
        raise dist.PackageError("changedFile", path=str(path))
    return data


def libraries(build: Path, metadata: bytes, requirements: bytes):
    folder = dist.checked_root(build)
    source = dist.safe_path(folder, "morphbench-nifly-corresponding-source.zip")
    trusted = checked_file(source, SOURCE_SHA256)
    deps = json.loads(metadata)["dependencies"]
    nif, = [item for item in deps if item.get("bundle")]
    native = nif["nativeBuild"]
    files = {"NiflyDLL.dll": checked_file(dist.safe_path(folder, "NiflyDLL.dll"), native["dllSha256"]),
             "NATIVE-LICENSES.txt": native["notices"].encode("utf-8")}
    with zipfile.ZipFile(io.BytesIO(trusted)) as corpus:
        if corpus.read("dependencies.json") != metadata:
            raise dist.PackageError("changedFile", path="dependencies.json")
        prefix = "PyNifly/io_scene_nifly/"
        for entry in corpus.namelist():
            if entry.startswith(prefix) and entry.endswith(".py"):
                name = entry[len(prefix):]
                if name.split("/")[0] in nif["keep"] or name in nif["keep"]:
                    files[dist.relative(name)] = corpus.read(entry)
    if not set(nif["proof"]).issubset(files):
        raise dist.PackageError("manifest")
    return {"requirements.txt": requirements, **{"vendor/io_scene_nifly/" + k: v for k, v in files.items()}}


def windows_package(out, manifest, files, build, requirements, *, check=False, dry_run=False):
    """Only accept a 7z regenerated from the exact application and its pinned library."""
    if not manifest.get("systemPython"):
        raise dist.PackageError("manifest")
    payload = {**files, **libraries(build, files["app/dependencies.json"], requirements)}
    if any(name.endswith((".pyd", ".exe", ".pyc")) or name.startswith("launcher/python/") for name in payload):
        raise dist.PackageError("archive")
    name = f'morphbench-{manifest["version"]}-win64.7z'
    if dry_run:
        for path in sorted(payload):
            print("root/Morphbench/" + path)
        return
    out.mkdir(parents=True, exist_ok=True)
    target = dist.safe_path(dist.checked_root(out), name)
    with tempfile.TemporaryDirectory(prefix=".morphbench-pack-", dir=out) as temporary:
        root = Path(temporary)
        stage = root / "root/Morphbench"
        write_files(stage, payload)
        (stage / "plugins").mkdir()
        archive = root / name
        try:
            subprocess.run(["7z", "a", "-t7z", "-mx=9", "-mtc=off", "-mta=off", "-mtm=off",
                            "-bso0", name, "root"], cwd=root, check=True)
            subprocess.run(["7z", "x", "-overify", "-bso0", name], cwd=root, check=True)
        except subprocess.CalledProcessError as error:
            raise dist.PackageError("archive", path=name) from error
        extracted = root / "verify"
        if ({p.relative_to(extracted).as_posix(): p.read_bytes()
             for p in extracted.rglob("*") if p.is_file()} !=
                {"root/Morphbench/" + key: value for key, value in payload.items()}
                or not (extracted / "root/Morphbench/plugins").is_dir()):
            raise dist.PackageError("archive", path=name)
        if check or target.exists():
            checked_file(target, dist.file_digest(archive))
        else:
            os.replace(archive, target)
    return target
