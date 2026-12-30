"""Pin and unpack the three official Windows archives without installing into the build host."""
from __future__ import annotations

import csv
import io
import urllib.request
import zipfile
from pathlib import Path

import mb_distribution as dist


def runtime_extra(name: str) -> bool:
    """One filter for wheel extraction, old seed imports and fresh launcher builds."""
    parts = name.split("/")
    if any(part.endswith(".dist-info") for part in parts):
        return False
    return (any(part in ("test", "tests", "__pycache__") for part in parts)
            or name.startswith(("launcher/", "vendor/numpy/f2py/src/", "vendor/numpy/_core/include/",
                                "vendor/numpy/_core/lib/pkgconfig/", "vendor/numpy/_pyinstaller/"))
            or name.endswith(".pyi")
            or (not name.startswith("python/") and name.endswith(".pyc"))
            or (name.startswith("python/") and name.endswith("/ctypes/macholib/fetch_macholib.bat"))
            or (name.startswith("vendor/numpy/") and name.endswith(".lib"))
            or (name.startswith("vendor/numpy/_core/") and "_tests." in parts[-1])
            or name in ("vendor/bin/f2py.exe", "vendor/bin/numpy-config.exe",
                        "vendor/numpy/f2py/setup.cfg",
                        "vendor/numpy/f2py/_backends/meson.build.template",
                        "vendor/io_scene_nifly/pyn/pynifly.md"))


def trim_runtime_contents(contents: dict[str, bytes]) -> dict[str, bytes]:
    """Remove developer files and their wheel RECORD rows, keeping every licence."""
    contents = {name: data for name, data in contents.items() if not runtime_extra(name)}
    for name in contents:
        if name.startswith("vendor/") and name.endswith(".dist-info/RECORD"):
            rows = csv.reader(io.StringIO(contents[name].decode("utf-8")))
            stream = io.StringIO(newline="")
            csv.writer(stream).writerows(row for row in rows if row and "vendor/" + row[0] in contents)
            contents[name] = stream.getvalue().encode("utf-8")
    return contents


def _members(raw: bytes, prefix: str) -> dict[str, bytes]:
    files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = prefix + "/" + entry.filename
            if runtime_extra(name):
                continue
            if name in files or ".data/" in name:
                raise dist.PackageError("archive", path=name)
            files[dist.relative(name)] = archive.read(entry)
    return files


def artifact(dep: dict, cache: Path | None) -> dict[str, bytes]:
    pin = dep["artifact"]
    if cache is None:
        with urllib.request.urlopen(pin["url"], timeout=180) as stream:
            raw = stream.read()
    else:
        raw = dist.safe_path(cache, pin["filename"]).read_bytes()
    if dist.digest(raw) != pin["sha256"]:
        raise dist.PackageError("changedFile", path=pin["filename"])
    return _members(raw, dep["into"])


def write_files(stage: Path, contents: dict[str, bytes]) -> None:
    for name, data in contents.items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)


def vendor_packages(deps: list[dict], stage: Path, cache=None) -> list[str]:
    for dep in deps:
        write_files(stage, trim_runtime_contents(artifact(dep, cache)))
    return [f"{dep['into']} <- {dep['artifact']['filename']}" for dep in deps]


def vendor_python(dep: dict, stage: Path, version: str, cache=None) -> str:
    """Expand the official embedded standard library. Nexus rejects nested archives."""
    if dep["version"] != version:
        raise dist.PackageError("runtimeMismatch")
    files = artifact(dep, cache)
    tag = "python" + "".join(version.split(".")[:2])
    prefix = dep["into"] + "/" + tag
    files.update(_members(files.pop(prefix + ".zip"), prefix))
    pth = prefix + "._pth"
    if pth not in files:
        raise dist.PackageError("archive", path=pth)
    files[pth] = (tag + "\n.\n..\n..\\vendor\nimport site\n").encode()
    write_files(stage, files)
    return f"{dep['into']} <- {dep['artifact']['filename']}"


def payload_hashes(contents: dict[str, bytes]) -> dict[str, str]:
    """Pin every path and byte of each partition before the release adds its notices."""
    groups = {"python": {}, "vendor": {}}
    for name, data in contents.items():
        root, _, path = name.partition("/")
        if root in groups:
            groups[root][path] = dist.digest(data)
    return {root: dist.digest(dist.canonical(files)) for root, files in groups.items()}


def verify_payload(contents: dict[str, bytes], metadata: dict, version: str) -> dict:
    packages = {dep["name"]: dep for dep in metadata["dependencies"]}
    if packages["Python"]["version"] != version:
        raise dist.PackageError("runtimeMismatch")
    for name, pin in (("morphbench.exe", metadata["launcherHost"]["sha256"]),
                      ("vendor/io_scene_nifly/NiflyDLL.dll", packages["PyNifly"]["nativeBuild"]["dllSha256"])):
        if name not in contents or dist.digest(contents[name]) != pin:
            raise dist.PackageError("changedFile", path=name)
    if payload_hashes(contents) != metadata["payloadSha256"]:
        raise dist.PackageError("changedFile", path="python/vendor")
    return packages
