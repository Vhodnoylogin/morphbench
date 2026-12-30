"""Feed v0.14 NIF vertices to the independent C++ TRI reader and layered deformer."""
import io
from itertools import combinations
from pathlib import Path
import struct
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main/application"))
from morphbench.common.model import BodyModel
from morphbench.config import Config
from morphbench.common.mesh import triangle_edges, vector_lengths, vertex_groups
from morphbench.morphs.strain_search import edge_change
from morphbench.morphs import MorphSet


def compare(reader, tri, vertices, epsilon=0.):
    cfg = Config()
    cfg.set("frtriEpsilon", epsilon)
    morphs = MorphSet.from_file(tri, cfg)
    payload = bytearray()
    expected = []
    for shape, fields in morphs.by_shape.items():
        points, triangles = vertices[shape]
        base = points.astype("<f4")
        edges = triangle_edges(triangles)
        lengths = vector_lengths(base[edges[:, 1]] - base[edges[:, 0]])
        order, bounds = vertex_groups(base)
        seams = np.array([pair for start, stop in zip(bounds, bounds[1:]) if stop > start+1
                          for pair in combinations(order[start:stop], 2)], dtype=int).reshape(-1, 2)
        payload.extend(struct.pack("<I", len(base)))
        payload.extend(base.tobytes())
        payload.extend(struct.pack("<I", len(triangles)))
        payload.extend(triangles.astype("<u4").tobytes())
        for amount in (0., 1., -.5, .45):
            out = base.copy()
            for field in fields.values():
                field.accumulate(out, amount)
            strain = edge_change(lengths, out[edges[:, 1]] - out[edges[:, 0]])
            gap = vector_lengths(out[seams[:, 1]] - out[seams[:, 0]]).max(initial=0)
            expected.append((shape if morphs.kind == "TRIP" else "", amount, out, edges, strain, gap))
    stream = io.BytesIO(subprocess.check_output([reader, tri, "--deform", str(epsilon)], input=payload, timeout=30))
    for shape, amount, out, edges, strain, gap in expected:
        if not amount:
            size, = struct.unpack("<I", stream.read(4))
            assert stream.read(size).decode() == shape
        got = np.frombuffer(stream.read(out.nbytes), dtype="<f4").reshape(out.shape)
        np.testing.assert_array_equal(out, got, err_msg=f"{tri.name}/{shape}/{amount}")
        actual_gap, count = struct.unpack("<dI", stream.read(12))
        assert gap == actual_gap and len(edges) == count
        records = np.frombuffer(stream.read(count * 12), dtype=[("edge", "<u4", 2), ("strain", "<f4")])
        np.testing.assert_array_equal(records["edge"], edges)
        np.testing.assert_array_equal(records["strain"], strain)
    assert stream.read() == b""
    print(tri.name, len(expected), "layered comparisons")


def run(reader, mo2):
    mods = mo2 / "mo2 se test/mods"
    for output, name in [("NeverNude", "malebody"), ("NeverNude", "femalebody"),
                         ("CLAW NeverNude HIMBO and 3BA", "femalebody")]:
        folder = mods / ("BodySlide Output - " + output) / "meshes/actors/character/character assets"
        for weight in (0, 1):
            model = BodyModel.from_nif(folder / f"{name}_{weight}.nif")
            compare(reader, folder / f"{name}.tri", {k: (s.verts, s.tris) for k, s in model.shapes.items()})
    face = (mo2 / "mo2 vr/ModOrganizer/Skyrim VR/mods/Authentic Sinding Follower - Fluffy Pack FIXED"
            / "meshes/ImmersiveSindingFollower/werewolfhead.tri")
    data = face.read_bytes()
    n, faces = struct.unpack_from("<II", data, 8)
    triangles = np.frombuffer(data, "<u4", 3*faces, 64+12*n).reshape(-1, 3)
    for epsilon in (0., .0001):
        compare(reader, face, {face.stem: (np.frombuffer(data, "<f4", 3*n, 64).reshape(n, 3), triangles)}, epsilon)


if __name__ == "__main__":
    run(*[Path(arg).resolve() for arg in sys.argv[1:]])
