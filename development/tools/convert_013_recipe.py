"""Flatten a local 0.13.0 recipe using that release's own editor. See docs/fields.md."""
import argparse
import atexit
import json
from pathlib import Path
import sys


def convert(editor, recipe):
    editor.replay(recipe)
    fields = []
    for shape, key in editor.changed:
        value = editor.get(shape, key)
        fields.append(dict(op="replace", shape=shape, morph=key, create=key not in editor.base[shape],
                           indices=value["indices"], deltas=value["deltas"]))
    return {**editor.identity, "operations": fields}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=Path)
    parser.add_argument("output", type=Path)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--nif", type=Path)
    src.add_argument("--bodyslide", type=Path, action="append")
    parser.add_argument("--tri", type=Path)
    args = parser.parse_args()
    if args.tri and not args.nif:
        parser.error("--tri requires --nif")
    root = Path(sys.executable).resolve().parents[2]
    manifest = root / "application-manifest.json"
    if not manifest.is_file() or json.loads(manifest.read_bytes()).get("version") != "0.13.0":
        parser.error("Run with the original MorphBench 0.13.0 launcher/python/python.exe -IB")
    app = root / "app"
    sys.path.insert(0, str(app))
    from mb_distribution import startup
    lease = startup(app)
    atexit.register(lease.__exit__, None, None, None)
    from morphbench import MorphBench
    from morphbench.morphs.fields import read_recipe
    recipe = read_recipe(args.recipe.read_bytes())
    bench = MorphBench()
    if args.nif:
        bench.open(args.nif, tri=args.tri)
        editor = bench.field_editor()
    else:
        source = recipe["sources"]
        osp, = (path for path in source["files"] if path.lower().endswith(".osp"))
        editor = bench.bodyslide(args.bodyslide, Path(osp).name, source["project"]).editor
    result = convert(editor, recipe)
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    with args.output.open("xb") as file:
        file.write(data)
    print(f'{len(result["operations"])} local fields saved. Keep this file private.')


if __name__ == "__main__":
    main()
