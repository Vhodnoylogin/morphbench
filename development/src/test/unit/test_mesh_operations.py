"""Independent references for topology and the indexed brush."""
from collections import Counter
import unittest

import numpy as np

import common
from morphbench.common.mesh import indexed_rows, nearest_batches, triangle_edges, triangle_key
from morphbench.morphs.field_geometry import FieldMesh


class TestSkinWeights(unittest.TestCase):
    def test_after_an_in_place_edit_weights_are_read_again(self):
        weights = {0: 0., 1: .25, 2: 1., 4: .25}
        bone = common.Bone("joint", weights)
        np.testing.assert_array_equal(bone.mask(3), [0, .25, 1])
        weights[1] = .5
        del weights[2]
        self.assertEqual(bone.mask(5).tolist(), [0, .5, 0, 0, .25])
        bone.add_weights([(1, .25), (2, .75)])
        self.assertEqual(bone.mask(3).tolist(), [0, .75, .75])

    def test_sparse_ownership_preserves_ties_order_and_small_weights(self):
        mesh = common.grid("body", 3, 2)
        mesh.bones = {"A": common.Bone("A", {3: .1, 1: .5, 4: .5, 7: 1., -1: 1.}),
                      "B": common.Bone("B", {4: .75, 1: .5, 3: 0., 2: 1e-12})}
        np.testing.assert_array_equal(mesh.dominant_bone(), [-1, 0, 1, 0, 1, -1])
        np.testing.assert_array_equal(mesh.owned_vertices("A"), [1, 3])
        np.testing.assert_array_equal(mesh.owned_vertices("A", .5, dominant=False), [1, 4])
        np.testing.assert_array_equal(mesh.bone_vertices("A", True), [1, 3, 4])
        self.assertEqual(mesh.held_bones(2), ["A", "B"])


class TestTopology(unittest.TestCase):
    def test_batches_keep_first_nearest_even_for_float32_ties(self):
        rng = np.random.default_rng(413)
        points = rng.normal(size=(2407, 3)).astype(np.float32)
        centres = rng.normal(size=(73, 3)).astype(np.float32)
        centres[0] = centres[1]
        points[::25] = centres[1]
        reference = np.sum((points[:, None] - centres) ** 2, axis=2)
        for squared in (False, True):
            expected = reference if squared else np.sqrt(reference)
            batches = list(nearest_batches(points, centres, squared=squared))
            self.assertGreater(len(batches), 1)
            for rows, indices, best in batches:
                np.testing.assert_array_equal(indices, expected[rows].argmin(axis=1))
                np.testing.assert_array_equal(best, expected[rows].min(axis=1))

    def test_counts_match_all_non_loop_occurrences(self):
        rng = np.random.default_rng(790)
        for dtype in (np.int16, np.uint16, np.int64, np.uint64):
            for size in (0, 1, 250):
                faces = rng.integers(0, 12, (size, 3)).astype(dtype)[::-1, ::-1]
                counts = Counter(tuple(sorted((a, b))) for face in faces
                                 for a, b in zip(face, np.roll(face, 1)) if a != b)
                edges, uses = triangle_edges(faces, counts=True)
                self.assertEqual(edges.dtype, dtype)
                self.assertEqual(edges.shape, (len(counts), 2))
                self.assertEqual(list(map(tuple, edges)), sorted(counts))
                self.assertEqual(uses.tolist(), [counts[pair] for pair in sorted(counts)])
                np.testing.assert_array_equal(edges, triangle_edges(faces))

    def test_grouping_and_inverse_keep_first_duplicate_in_input_order(self):
        data = np.array([[1., 2., 0.], [-0., 0., 1.], [0., 0., 1.], [1., 2., 0.]])
        for points in (data, data[::-1], data[:0]):
            unique, rows = indexed_rows(points)
            np.testing.assert_array_equal(unique, np.unique(points, axis=0))
            np.testing.assert_array_equal(unique[rows], points)
            if len(rows):
                self.assertEqual(np.signbit(unique[0, 0]), np.signbit(points[1, 0]))

    def test_only_the_face_reader_ignores_winding(self):
        abc, bca, cba = [[0, 1, 2]], [[1, 2, 0]], [[2, 1, 0]]
        np.testing.assert_array_equal(triangle_key(abc), triangle_key(cba))
        np.testing.assert_array_equal(triangle_key(abc, oriented=True), triangle_key(bca, oriented=True))
        self.assertFalse(np.array_equal(triangle_key(abc, oriented=True), triangle_key(cba, oriented=True)))


class TestAxisMasks(unittest.TestCase):
    def test_radial_vectors_and_mask_share_the_same_projection(self):
        vertices = np.random.default_rng(817).normal(size=(503, 3))
        vertices[:4] = [[0, 0, 0], [1, 0, 0], [-1, 0, 0], [10, 0, 0]]
        mesh = FieldMesh(vertices, np.empty((0, 3), dtype=int))
        for mirror in (False, True):
            x, y, z = mesh.points.T
            dx = x - np.where((x < 0) & mirror, -1, 1)
            if mirror:
                dx[x == 0] = 0
            dist = np.hypot(dx, y)
            for radius, fade in ((.00001, .2), (1., 0.), (1.2, .9), (30., 1.)):
                band = dict(start=[1, 0, -1], end=[1, 0, 1], radius=radius, feather=fade, ramp=0)
                mask, vectors = mesh.selection(dict(axis=band, mirror=mirror, protect="none"))
                if fade:
                    v = np.clip((radius - dist) / (radius * fade), 0, 1)
                    expected = v * v * (3 - 2 * v)
                else:
                    expected = dist <= radius
                np.testing.assert_allclose(mask, expected * (abs(z) <= 1), atol=1e-14)
                np.testing.assert_array_equal(vectors[:, 0], dx)
                np.testing.assert_array_equal(vectors[:, 1], y)
                np.testing.assert_array_equal(vectors[:, 2], 0.)

    def test_welded_boundary_does_not_merge_original_indices(self):
        shape = common.grid("plane", 6, 6)
        vertices = np.vstack([shape.verts, shape.verts])
        faces = shape.tris.copy()
        faces[::2] += shape.vertex_count
        mesh = FieldMesh(vertices, faces)
        original = FieldMesh(shape.verts, shape.tris)
        np.testing.assert_array_equal(mesh.mask({"fade": 2}), np.tile(original.mask({"fade": 2}), 2))
