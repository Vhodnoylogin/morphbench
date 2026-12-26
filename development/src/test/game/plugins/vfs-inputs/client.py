"""Read the MorphBench fixture from inside MO2. Standard output contains the client receipt."""
import ctypes
import hashlib
import json
import os
import sys
from pathlib import Path

ASSETS = Path("meshes/actors/character/character assets")
FEMALE = ASSETS.with_name("character assets female")
PLUGINS = Path("SKSE/Plugins")
FSMP = PLUGINS / "hdtSkinnedMeshConfigs"
PATHS = (
    ASSETS / "malehands_0.nif", ASSETS / "malehands_1.nif", ASSETS / "skeleton.nif", ASSETS / "skeleton.hkx",
    FEMALE / "skeleton_female.nif", FEMALE / "skeleton_female.hkx",
    FSMP / "MorphBench/MBHand.xml", FSMP / "configs.json",
    PLUGINS / "CBPCollisionConfig.txt", PLUGINS / "CBPCMasterConfig.txt", PLUGINS / "CBPConfig.txt",
    PLUGINS / "CBPCSystem.ini", PLUGINS / "CBPCPlayerCollisionEventConfig.txt",
)


def identity(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def read(path):
    limit = 2 * 1024**2
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            data = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
    except FileNotFoundError as exc:
        return dict(status="open_failed", win32=getattr(exc, "winerror", None), errno=exc.errno, missing=True)
    if identity(before) != identity(after) or not 0 < len(data) == before.st_size <= limit:
        raise ValueError(f"Changed, incomplete or out-of-bounds file: {path}")
    return dict(status="ok", bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                mtimeNs=before.st_mtime_ns, device=before.st_dev, index=before.st_ino)


def capture(data):
    """Use the ordinary game Data path supplied by the local launcher's environment."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    kernel.GetModuleHandleW.restype = ctypes.c_void_p
    if not data.is_absolute() or data.name.lower() != "data" or not kernel.GetModuleHandleW("usvfs_x64.dll"):
        raise RuntimeError("Expected a virtualized MO2 x64 child and absolute Data directory")
    home = Path(sys.executable).parents[2]
    app = json.loads((home / "application-manifest.json").read_bytes())
    return dict(version=app["version"], source=app["sourceCommit"],
                files=[dict(path=p.as_posix(), **read(data / p)) for p in PATHS])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -I -B client.py "path to game Data"')
    print(json.dumps(capture(Path(sys.argv[1])), indent=2))
