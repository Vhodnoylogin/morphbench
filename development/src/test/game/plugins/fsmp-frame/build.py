"""Build the private MorphBench FSMP joint-frame test variant in a fresh directory."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BASE = "d0bdb4f0210ca54bff7ce8a16d033f6e70bc9fea"
STOCK = "5290e2a8c3ddc4c13fecfd08234ff455f50c6a9ca42dcd381cde158631446672"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--autotest", required=True, type=Path, help="Skyrim Autotest checkout or extracted developer kit")
    parser.add_argument("--edition", required=True, choices=("se", "vr"))
    parser.add_argument("--solver", required=True, type=Path, help="Stock hdtsmp64.dll")
    parser.add_argument("--toolchain", required=True, type=Path, help="Autotest SDK toolchain JSON")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.solver.name.lower() != "hdtsmp64.dll" or hashlib.sha256(args.solver.read_bytes()).hexdigest() != STOCK:
        parser.error("Expected the qualified stock FSMP 4.1.1 image")
    root = args.autotest.resolve(strict=True)
    dev = root / "development" if (root / "development/plugin-sdk").is_dir() else root
    here = Path(__file__).resolve().parent
    inputs = json.loads((here / "inputs.json").read_bytes())
    sources = {}
    for name, expected in inputs["base"].items():
        raw = (dev / "plugins/fsmp" / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != expected:
            parser.error(f"Use {name} from Skyrim Autotest {BASE}")
        sources[name] = raw
    out = args.output.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("Use a new output directory")
    project = out / "project"
    spec = json.loads(sources.pop("plugin.json"))
    for name, raw in sources.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    spec.update(version="1.0.1", editions=[args.edition])
    (project / "plugin.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    patch = (here / "frames.patch").read_bytes().replace(b"\r\n", b"\n")
    subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index", "--whitespace=error"],
                   cwd=project, input=patch, check=True)
    for name, expected in inputs["patched"].items():
        if hashlib.sha256((project / name).read_bytes()).hexdigest() != expected:
            parser.error(f"Unexpected patch output for {name}")
    sdk = [sys.executable, "-I", "-B", str(dev / "plugin-sdk/plugin.py")]
    subprocess.run([*sdk, "build", str(project), "--test", "--toolchain", str(args.toolchain),
                    "--output", str(out / "build")], check=True)
    subprocess.run([*sdk, "prepare", str(project), "--edition", args.edition, "--module", str(args.solver),
                    "--dll", str(out / "build" / "AutotestFSMP.dll"), "--output", str(out / args.edition)], check=True)


if __name__ == "__main__":
    main()
