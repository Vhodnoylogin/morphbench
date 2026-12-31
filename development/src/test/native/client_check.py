"""Exercise the optional CLI client with both weights and real BodySlide outputs."""
from pathlib import Path
import sys

import numpy as np

main = Path(__file__).resolve().parents[2]/"main"
sys.path[:0] = [str(main.parents[1]/"tools"), str(main/"application")]
from morphbench_client import read_body
from morphbench import MorphBench

exe, mo = map(Path, sys.argv[1:3])
for mod, stem in (("NeverNude","femalebody"), ("NeverNude","malebody"), ("CLAW NeverNude HIMBO and 3BA","femalebody")):
    root = mo/f"mo2 se test/mods/BodySlide Output - {mod}/meshes/actors/character/character assets"
    for weight in (0,1):
        nif, tri = root/f"{stem}_{weight}.nif", root/f"{stem}.tri"
        bench = MorphBench()
        bench.open(nif, tri, skeleton="")
        model, fields = read_body(exe,nif,tri)
        assert model.source_sha256 == bench.model.source_sha256
        assert fields.source_sha256 == bench.morph_set.source_sha256
        assert sorted(model.body_tri_bindings) == sorted(bench.model.body_tri_bindings)
        assert model.shapes.keys()==bench.model.shapes.keys()
        for name, mesh in model.shapes.items():
            ref = bench.model.shapes[name]
            np.testing.assert_array_equal(mesh.verts, ref.verts)
            np.testing.assert_array_equal(mesh.tris, ref.tris)
            for bone, frame in ref.skin_to_bone.items():
                np.testing.assert_allclose(mesh.skin_to_bone[bone],frame,rtol=0,atol=1e-6)
        for name, group in bench.morph_set.by_shape.items():
            assert fields.by_shape[name].keys()==group.keys()
            for key, original in group.items():
                copy = fields.by_shape[name][key]
                np.testing.assert_array_equal(copy.indices,original.indices)
                np.testing.assert_array_equal(copy.offsets,original.offsets)
        print(mod,nif.name,sum(map(len,fields.by_shape.values())))
    if len(sys.argv)>3:
        import runpy
        eys = runpy.run_path(sys.argv[3])
        low, empty = read_body(exe,root/f"{stem}_0.nif")
        assert empty is None
        link = eys["binding"](low,model,tri)
        target = "ArmsFore" if stem=="malebody" else "ForearmSize"
        pieces = eys["geometry"](low,model,fields,{target})
        assert any(target in p.deltas for p in pieces.values())
        print("EYS", link, target)
