"""Time offline morph operations on deterministic meshes. Run with PYTHONHASHSEED=0."""
from argparse import ArgumentParser
from itertools import cycle
from pathlib import Path
from random import Random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from timeit import Timer
import tracemalloc

import numpy as np

checkout = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=checkout, help="Morphbench source root")
    checkout = parser.parse_args().checkout.resolve()
tests = checkout / "development/src/test"
if not (tests / "common.py").is_file():
    raise SystemExit(f"Missing test fixtures under {tests}")
sys.path.insert(0, str(tests))
import common
import morphbench
from morphbench.analysis import Analyzer
from morphbench.bounds import Sphere
from morphbench.morphs.field_geometry import FieldMesh

if Path(morphbench.__file__).resolve().parent != checkout / "development/src/main/application/morphbench":
    raise SystemExit(f"Unexpected Morphbench source at {morphbench.__file__}")


def measure(label, operation):
    timer = Timer(operation)
    result = operation()  # Warm imports and caches, catch empty reports.
    if result is None or (hasattr(result, "__len__") and not len(result)):
        raise ValueError(f"Empty result for {label}")
    del result
    loops = max(1, round(0.03 / max(timer.timeit(3) / 3, 1e-7)))
    times = timer.repeat(repeat=9, number=loops)
    tracemalloc.start()
    try:
        operation()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print(f"{label:32} {median(times) * 1e6 / loops:10.2f} us  {peak / 1024:8.1f} KiB", flush=True)


def names(folder, count):
    body = common.model(common.grid("body", 32, 32), common.grid("fur", 32, 32, z=1))
    sliders = [f"Slider{i:04d}" for i in range(count)]
    moved = common.morph(sliders[0], "body", range(0, 1024, 4), [(1, 0, 0)])
    morphs = common.morph_set(moved,
                              *(common.empty_morph(n, "body") for n in sliders[1:3 * count // 4]),
                              *(common.empty_morph(n, "fur") for n in sliders[count // 4:]))
    bench = common.bench(folder, body, morphs)
    expected = [sliders[0], "missing", sliders[-1], "missing"]
    full = sliders + ["missing"]
    amounts = cycle((0.5, 1.0))  # change the geometry on every call
    values = {sliders[0]: 1.0}
    if not bench.has_morph(sliders[-1]) or bench.has_morph("missing"):
        raise ValueError("Morph lookup disagrees with the fixture")
    measure(f"has_morph last {count}", lambda: bench.has_morph(sliders[-1]))
    measure(f"missing_morphs {count}", lambda: bench.missing_morphs(expected))
    measure(f"missing_morphs full {count}", lambda: bench.missing_morphs(full))
    measure(f"set_slider {count}", lambda: bench.set_slider(sliders[0], next(amounts)))
    measure(f"strain_set {count}", lambda: bench.strain_set(values))
    measure(f"summary {count}", bench.summary)
    measure(f"morphs {count}", bench.morphs)

    rng = Random(17)
    shuffled = common.morph_set()
    for shape, mapping in morphs.by_shape.items():
        items = list(mapping.items())
        rng.shuffle(items)
        shuffled.by_shape[shape] = dict(items)
    measure(f"morphs shuffled {count}", common.bench(folder, body, shuffled).morphs)


def strain(folder):
    shape = common.grid("body", 96, 96)
    mesh = common.model(shape)
    lift = common.morph_set(common.morph("Lift", "body", range(0, 9216, 16), [(0, 0, 1)]))
    measure("strain 96x96 cold", lambda: Analyzer(mesh, lift).strain("body", "Lift"))

    body = common.model(common.grid("body", 24, 24), common.grid("fur", 24, 24, z=1))
    morphs = common.morph_set(*(common.morph(f"Lift{i}", shape, range(i, 576, 24), [(0, 0, 1)])
                                for i in range(24) for shape in ("body", "fur")
                                if shape == "body" or i % 3 == 0))
    bench = common.bench(folder, body, morphs)
    measure("strain_pairs 24", bench.strain_pairs)
    measure("budget 24", bench.budget)

    small = common.model(common.grid("body", 4, 4))
    many = common.morph_set(*(common.morph(f"M{i}", "body", [i % 16], [(0, 0, i * 0.001)])
                              for i in range(128)))
    measure("strain_pairs 128 top 10", common.bench(folder, small, many).strain_pairs)


def geometry(folder):
    skin = common.grid("body", 72, 72)
    shell = common.grid("fur", 72, 72, z=1)
    body = common.model(skin, shell)
    morphs = common.morph_set(common.morph("Lift", "body", range(2592), [(0, 0, 2)]))
    measure("layers 72x72 cold", lambda: Analyzer(body, morphs).layers("Lift"))
    layers = common.bench(folder, body, morphs)
    measure("layers 72x72 warm", lambda: layers.layers("Lift"))

    skin = common.grid("body", 32, 32)
    skin.bound = Sphere([16, 16, 0], 23)
    moves = common.morph_set(*(common.morph(f"Move{i}", "body", range(i, 1024, 8),
                                            [(0, 0, i + 1)]) for i in range(12)))
    bench = common.bench(folder, common.model(skin), moves)
    measure("bounds 32x32", bench.bounds)


def editor(folder):
    # Isolate selection from disk access and the native mesh parser.
    root = Path(folder)
    browser = morphbench.MorphBench(common.config(folder))
    browser.catalog(root)
    catalog = next(iter(browser._catalogs.values()))
    catalog._entries = [morphbench.CatalogEntry(root, root / "meshes" / f"Mesh{i:05}.nif", None, None)
                        for i in range(4000)]
    browser.open = lambda path: {"path": path}
    target = catalog.entries[-1].name
    measure("select name 4000", lambda: browser.open_entry(target, root))
    measure("select index 4000", lambda: browser.open_entry(3999, root))
    shape = common.grid("body", 128, 128)
    mesh = FieldMesh(shape.verts, shape.tris)
    stroke = {"points": mesh.points[::100].tolist(), "radius": 4.0}
    measure("weld 128x128", lambda: FieldMesh(shape.verts, shape.tris).weld)
    measure("mirrored brush 164 dabs", lambda: mesh.mask({"strokes": [stroke], "mirror": True}))


def deformation(folder):
    skin = common.grid("body", 96, 96)
    morphs = common.morph_set(*(common.morph(f"Move{i}", "body", range(i, i + 4608),
                                             [(0, 0, i + 1)]) for i in range(8)))
    bench = common.bench(folder, common.model(skin), morphs)
    bench.set_sliders(dict.fromkeys(bench.morphs(), 0.25))
    measure("deformed 8 sliders", lambda: bench.deformed("body"))
    measure("morph_stats 8 sliders", bench.morph_stats)
    measure("focus_targets 8 sliders", bench.focus_targets)

    bones = {str(i): common.bone(str(i), range(i, 9216, 64)) for i in range(64)}
    body = common.model(common.grid("body", 96, 96, bones=bones))
    rigged = common.bench(folder, body, morphs)
    measure("morph_bones 64", lambda: rigged.morph_bones("body", "Move0", min_share=0.01))
    measure("bones_left_behind 64", lambda: rigged.bones_left_behind("body", "Move0"))


if __name__ == "__main__":
    print(checkout)
    print(f"Python {sys.version.split()[0]}, NumPy {np.__version__}, median of 9 batches")
    with TemporaryDirectory() as folder:
        for count in (16, 256, 4096):
            names(folder, count)
        strain(folder)
        geometry(folder)
        editor(folder)
        deformation(folder)
