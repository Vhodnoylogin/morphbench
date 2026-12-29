"""Manual capsule authoring: atomic local edits, frames, reset and native save round trips."""
from __future__ import annotations

import json
import struct
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import numpy as np

import common
from morphbench import MorphBench
from morphbench.colliders import HAVOK_SCALE, Capsule, CollisionBody, ColliderSet
from morphbench.nifpatch import NifPatch
from morphbench.ragdoll import RagdollMap
from test_colliders import body, cap, rig, shift


class TestColliderEditor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bench = MorphBench(common.config(self.tmp.name))
        first = Capsule("A", 0, (0, 0, -5), (0, 0, 5), 2, block=13, material=77)
        self.bench.rig = rig(body("A", first), body("B", cap("B")),
                             matrices={"A": shift(dx=10, scale=2)})

    def test_state_is_plain_precise_and_detached(self):
        self.bench.collider_set("A", 0, {"radius": 2.0001234, "p1": [0.1234567, 0, -5]})
        state = self.bench.collider_edit_state()
        self.assertEqual((state["frame"], state["units"]), ("body-local", "game"))
        self.assertEqual(state["selected"], {"bone": "A", "index": 0})
        self.assertEqual(state["changed"], ["A"])
        self.assertEqual(state["capsules"][0]["radius"], 2.0001234)
        self.assertAlmostEqual(state["capsules"][0]["p1"][0], 0.1234567)
        self.assertTrue(common.is_plain(state))
        json.dumps(state, allow_nan=False)
        state["capsules"][0]["p1"][0] = 900
        state["selected"]["index"] = 15
        self.assertAlmostEqual(self.bench.collider_edit_state()["capsules"][0]["p1"][0], 0.1234567)
        self.assertEqual(self.bench.collider_edit_state()["selected"]["index"], 0)

    def test_frames_distinguish_body_and_node_and_move_mesh(self):
        self.bench.rig.set_ragdoll(RagdollMap("memory.hkx", {"A": shift(dy=3)}))
        payload = self.bench.collider_editor_payload()
        self.assertEqual(payload["capsules"][0]["p1"], [0, 0, -5])
        np.testing.assert_allclose(payload["nodeMatrices"]["A"], shift(dx=10, scale=2))
        np.testing.assert_allclose(payload["bodyMatrices"]["A"], shift(dx=10, dy=6, scale=2))
        before = self.bench.collider_meshes()[0]["verts"].copy()
        self.bench.collider_translate("A", 0, [1, 2, 3])
        after = self.bench.collider_meshes()[0]["verts"]
        np.testing.assert_allclose(after - before, np.tile([2, 4, 6], (len(before), 1)), atol=1e-5)

    def test_translation_keeps_segment_and_radius(self):
        original = self.bench.collider_edit_state()["capsules"][0]
        moved = self.bench.collider_translate("A", 0, [3, -4, 1])
        self.assertEqual(moved["p1"], [3, -4, -4])
        self.assertEqual(moved["p2"], [3, -4, 6])
        self.assertEqual((moved["radius"], moved["length"]), (original["radius"], original["length"]))

    def test_child_scale_skins_mesh_but_does_not_shrink_rigid_capsules(self):
        # Real XP32 hands use 0.8517. The actor's 1.03 multiplies each Havok
        # endpoint and the radius once regardless of the visual hand scale.
        actor, hand = 1.03, .8517
        bodies = rig(body("Hand", cap("Hand")), matrices={
            "Root": shift(scale=actor), "Hand": shift(dx=12, scale=hand*actor)})
        bodies.parents["Hand"] = "Root"
        for mapping, dy in [(None, 0), (RagdollMap("memory.hkx", {"Hand": shift(dy=2)}), 2)]:
            bodies.set_ragdoll(mapping)
            capsule, = bodies.world_capsules()
            self.assertAlmostEqual(capsule.radius, 2*actor, places=5)
            np.testing.assert_allclose(capsule.p1, [12, dy*actor, -5*actor], atol=1e-5)
            self.assertAlmostEqual(bodies.matrix("Hand")[0, 0], actor*hand, places=6)
            np.testing.assert_allclose(bodies._local(np.array([capsule.p2]), bodies.body_matrix("Hand")),
                                       [[0, 0, 5]], atol=1e-5)

    def test_bad_edits_are_atomic_including_selection(self):
        self.bench.collider_select("B")
        before = self.bench.collider_edit_state()
        invalid = [{"p1": [1, 2, 3], "radius": -1}, {"p1": [1, 2, 3], "p2": [1, 2]},
                   {"radius": float("inf")}, {"radius": float("nan")}, {"radius": "2"},
                   {"radius": True}, {"p1": [1, 2, float("nan")]},
                   {"p1": [[1, 2, 3]]}, {"p1": [1, 2, "3"]}, {"p1": [True, False, True]},
                   {"p1": [True, 0, 0]},
                   {"p2": [1e300, 2, 3]}, {"material": 5}, []]
        for changes in invalid:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.bench.collider_set("A", 0, changes)
                self.assertEqual(self.bench.collider_edit_state(), before)
        with self.assertRaises(ValueError):
            self.bench.collider_translate("A", 0, [0, float("inf"), 0])
        self.assertEqual(self.bench.collider_edit_state(), before)

    def test_oversized_radius_is_rejected_without_numpy_overflow_warnings(self):
        before = self.bench.collider_edit_state()
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            for value in (1e100, np.float64(1e100)):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    self.bench.collider_set("A", radius=value)
                self.assertEqual(self.bench.collider_edit_state(), before)

    def test_invalid_index_and_selection_leave_state_untouched(self):
        before = self.bench.collider_edit_state()
        for index in (-1, 3, 0.5, True, "0"):
            with self.subTest(index=index), self.assertRaises(IndexError):
                self.bench.collider_select("A", index)
        with self.assertRaises(KeyError):
            self.bench.collider_set("missing", 0, {"radius": 1})
        self.assertEqual(self.bench.collider_edit_state(), before)

    def test_zero_radius_and_sphere_endpoints_are_valid(self):
        result = self.bench.collider_set("A", 0, {"p1": [0, 0, 0], "p2": [0, 0, 0], "radius": 0})
        self.assertEqual((result["length"], result["radius"]), (0, 0))

    def test_small_but_representable_change_is_not_lost(self):
        self.bench.collider_set("A", 0, {"radius": 2.00000001})
        self.assertEqual(self.bench.collider_edit_state()["changed"], ["A"])

    def test_editor_marks_whole_bundle_and_keeps_original_rows_clean(self):
        first = body("A", cap("A"), cap("A", 1))
        self.bench.rig = rig(first, body("B", cap("B")))
        first.capsules[-1].p2[0] = 0.125
        state = self.bench.collider_editor_payload()
        self.assertEqual(state["changed"], ["A"])
        self.assertEqual([row["changed"] for row in state["bodies"]], [True, False])
        self.assertEqual([row["changed"] for row in state["capsules"]], [True, True, False])
        self.assertFalse(any(row["changed"] for row in state["originalCapsules"]))
        first.capsules[-1].p2[0] = 0
        self.assertEqual(self.bench.collider_edit_state()["changed"], [])

    def test_add_remove_reindexes_and_inherits_material(self):
        added = self.bench.collider_add("A", [1, 0, 0], [2, 0, 0], 3)
        self.assertEqual(added["index"], 1)
        self.assertEqual(self.bench.rig.body("A").capsules[1].material, 77)
        self.bench.collider_add("A", [2, 0, 0], [3, 0, 0], 4)
        state = self.bench.collider_remove("A", 0)
        self.assertEqual(state["selected"], {"bone": "A", "index": 0})
        self.assertEqual([c.index for c in self.bench.rig.body("A").capsules], [0, 1])
        self.assertEqual(self.bench.rig.body("A").capsules[0].p1.tolist(), [1, 0, 0])
        self.bench.collider_remove("A", 1)
        before = self.bench.collider_edit_state()
        with self.assertRaisesRegex(ValueError, "at least one"):
            self.bench.collider_remove("A", 0)
        self.assertEqual(self.bench.collider_edit_state(), before)

    def test_invalid_add_does_not_append_or_select(self):
        before = self.bench.collider_edit_state()
        with self.assertRaises(ValueError):
            self.bench.collider_add("A", [1, 2, 3], [4, 5, 6], -1)
        self.assertEqual(self.bench.collider_edit_state(), before)

    def test_reset_restores_loaded_values_metadata_and_count_after_fit(self):
        baseline = self.bench.collider_edit_state()
        self.bench.collider_add("A", [1, 2, 3], [4, 5, 6], 1)
        self.bench.rig.apply_fit("B", [cap("B", radius=8), cap("B", 1, radius=9)])
        self.bench.collider_set("A", 0, {"p1": [4, 5, 6], "radius": 12})
        self.assertEqual(self.bench.collider_reset(), baseline)
        first = self.bench.rig.body("A").capsules[0]
        self.assertEqual((first.block, first.material), (13, 77))
        self.bench.collider_set("A", 0, {"radius": 4})
        self.assertEqual(self.bench.collider_reset(), baseline)

    def test_new_skeleton_and_attach_do_not_retain_selection_or_wrong_rig(self):
        self.bench.collider_select("A")
        replacement = rig(body("Z", cap("Z", radius=7)))
        with patch.object(ColliderSet, "from_nif", return_value=replacement):
            self.bench.open_skeleton("different.nif")
        self.assertIsNone(self.bench.collider_edit_state()["selected"])
        self.bench.collider_set("Z", 0, {"radius": 10})
        self.bench.collider_reset()
        self.assertEqual(self.bench.collider_edit_state()["capsules"][0]["radius"], 7)
        self.bench.attach(common.model(common.grid("mesh", 2, 2)))
        self.assertFalse(self.bench.collider_edit_state()["available"])
        self.bench.attach(common.model(common.grid("mesh", 2, 2)), rig=replacement)
        self.assertEqual(self.bench.collider_edit_state()["capsules"][0]["bone"], "Z")

    def test_empty_editor_state_is_safe_without_skeleton(self):
        self.bench.rig = None
        self.assertFalse(self.bench.collider_editor_payload()["available"])
        self.assertEqual(self.bench.collider_editor_payload()["bodyMatrices"], {})
        with self.assertRaises(RuntimeError):
            self.bench.collider_reset()

    def test_partial_shape_is_read_only_for_every_replacement(self):
        unsupported = CollisionBody("A", [cap("A")], {}, shape_kind="bhkListShape", editable=False)
        self.bench.rig = rig(unsupported)
        before = self.bench.collider_edit_state()
        self.assertFalse(before["capsules"][0]["editable"])
        operations = [lambda: self.bench.collider_set("A", 0, {"radius": 3}),
                      lambda: self.bench.collider_add("A", [0, 0, 0], [0, 0, 1], 1),
                      lambda: self.bench.collider_remove("A", 0),
                      lambda: self.bench.collider_translate("A", 0, [1, 0, 0]),
                      lambda: self.bench.rig.apply_fit("A", cap("A", radius=3))]
        for action in operations:
            with self.assertRaisesRegex(ValueError, "unsupported"):
                action()
            self.assertEqual(self.bench.collider_edit_state(), before)

    def test_shape_support_checks_the_entire_tree(self):
        capsule = type("bhkCapsuleShape", (), {})()
        sphere = type("bhkSphereShape", (), {})()
        convex = type("bhkConvexVerticesShape", (), {})()
        mixed = type("bhkListShape", (), {"children": [capsule, convex]})()
        wrapper = type("bhkConvexTransformShape", (), {"child": mixed})()
        self.assertTrue(ColliderSet._shape_editable(capsule))
        for shape in (sphere, convex, mixed, wrapper):
            self.assertFalse(ColliderSet._shape_editable(shape))
        capsule.id = 1
        group = type("bhkListShape", (), {"id": 2, "children": [capsule]})()
        self.assertTrue(ColliderSet._shape_editable(group, {1: 48, 2: 40}))
        for sizes in ({}, {1: 48}, {1: 47, 2: 40}, {1: 48, 2: 44}):
            self.assertFalse(ColliderSet._shape_editable(group, sizes))
        group.children.clear()
        self.assertFalse(ColliderSet._shape_editable(group, {2: 36}))


class TestColliderEditorSave(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = common.config(self.tmp.name)
        self.pynifly = common.load_pynifly(self.cfg)
        self.path = common.write_skeleton(self.pynifly, Path(self.tmp.name) / "source.nif", {
            "A": (12, ((0, 0, 0), (0, 0, 0.1), 0.03)),
            "B": (8, ((0, 0, 0), (0, 0, 0.2), 0.02))})
        self.bench = MorphBench(self.cfg)
        self.bench.open_skeleton(self.path)

    def test_manual_edit_bundle_remove_and_reset_round_trip(self):
        source = self.path.read_bytes()
        original = self.bench.collider_edit_state()
        self.bench.collider_set("A", 0, {"p1": [1, 2, 3], "p2": [4, 5, 6], "radius": 2.5})
        self.bench.collider_add("A", [7, 8, 9], [10, 11, 12], 4)
        output = Path(self.tmp.name) / "new.nif"
        self.bench.collider_save(output)
        reread = ColliderSet.from_nif(output, self.cfg)
        caps = reread.body("A").capsules
        self.assertEqual(len(caps), 2)
        np.testing.assert_allclose(caps[0].p1, [1, 2, 3], atol=1e-4)
        np.testing.assert_allclose(caps[1].p2, [10, 11, 12], atol=1e-4)
        self.assertAlmostEqual(caps[0].radius, 2.5, places=4)
        self.assertEqual(caps[1].material, 591247106)
        np.testing.assert_allclose(reread.matrix("A"), self.bench.rig.matrix("A"))
        self.assertEqual(reread.body("B").capsules[0].as_dict(),
                         self.bench.rig.body("B").capsules[0].as_dict())
        self.bench.collider_remove("A", 0)
        single = Path(self.tmp.name) / "single.nif"
        self.bench.collider_save(single)
        remaining = ColliderSet.from_nif(single, self.cfg).body("A").capsules
        self.assertEqual(len(remaining), 1)
        np.testing.assert_allclose(remaining[0].p1, [7, 8, 9], atol=1e-4)
        self.assertEqual(self.path.read_bytes(), source)
        self.assertEqual(self.bench.collider_reset(), original)
        with self.assertRaisesRegex(ValueError, "nothing to write"):
            self.bench.collider_save(Path(self.tmp.name) / "unchanged.nif")

    def test_save_refuses_source_existing_files_and_alias(self):
        import os
        self.bench.collider_set("A", radius=5)
        source = self.path.read_bytes()
        other = Path(self.tmp.name) / "other.nif"
        other.write_bytes(b"unchanged")
        alias = Path(self.tmp.name) / "alias.nif"
        os.link(self.path, alias)
        with self.assertRaises(ValueError):
            self.bench.collider_save(self.path)
        for path in (other, alias):
            with self.assertRaises(FileExistsError):
                self.bench.collider_save(path)
        self.assertEqual(other.read_bytes(), b"unchanged")
        self.assertEqual(self.path.read_bytes(), source)

    def test_round_trip_keeps_list_material_and_detects_child_material_edits(self):
        from pyn.nifdefs import bhkCapsuleShapeProps, bhkListShapeProps
        nif = self.pynifly.NifFile(str(self.path))
        props = bhkListShapeProps()
        props.bhkMaterial = 1591009235
        bundle = nif.nodes["A"].collision_object.body.add_shape(props)
        child_materials = [3741512247, 398949039]
        for material in child_materials:
            cap = bhkCapsuleShapeProps()
            cap.bhkMaterial = material
            cap.point1, cap.point2 = (0, 0, 0), (0, 0, 0.1)
            cap.bhkRadius = cap.radius1 = cap.radius2 = 0.02
            bundle.add_shape(cap)
        root = Path(self.tmp.name)
        source = root / "material-list.nif"
        nif.filepath = str(source)
        nif.save()
        original = source.read_bytes()
        self.bench.open_skeleton(source)

        def materials(path):
            reopened = self.pynifly.NifFile(str(path))
            shape = reopened.nodes["A"].collision_object.body.shape
            return shape.properties.bhkMaterial, [child.properties.bhkMaterial for child in shape.children]

        self.assertEqual(materials(source), (1591009235, child_materials))
        self.bench.collider_set("A", 0, {"radius": 5})
        output = self.bench.collider_save(root / "edited-radius.nif")
        self.assertEqual(materials(output), (1591009235, child_materials))

        self.bench.collider_reset()
        previous = self.bench.rig.body("A").capsules[0]
        self.bench.collider_remove("A", 0)
        self.bench.collider_add("A", previous.p1, previous.p2, previous.radius)
        self.assertEqual(self.bench.collider_edit_state()["changed"], ["A"])
        output = self.bench.collider_save(root / "edited-child-material.nif")
        self.assertEqual(materials(output), (1591009235, [child_materials[1]] * 2))
        self.assertEqual(source.read_bytes(), original)

    def _flat_source(self):
        from pyn.nifdefs import bhkCapsuleShapeProps, bhkListShapeProps
        source = Path(self.tmp.name) / "flat-list.nif"
        nif = self.pynifly.NifFile(str(self.path))
        props = bhkListShapeProps()
        props.bhkMaterial = 1591009235
        props.childShape_flags = 0x80000008
        props.childFilter_flags = 0x80000004
        bundle = nif.nodes["A"].collision_object.body.add_shape(props)
        for height, material in ((1, 398949039), (2, 3741512247)):
            capsule = bhkCapsuleShapeProps()
            capsule.bhkMaterial = material
            capsule.point1, capsule.point2 = (0, 0, height), (0, 0, height + 0.1)
            capsule.bhkRadius, capsule.radius1, capsule.radius2 = 0.01, 0.02, 0.03
            bundle.add_shape(capsule)
        nif.filepath = str(source)
        nif.save()
        return source

    def test_flat_list_preserves_native_fields_of_retained_capsules(self):
        source = self._flat_source()
        before = self._native_shape(source)
        layout = NifPatch(source)
        sibling = before.children[1]
        offset = layout.offsets[sibling.id]
        layout.raw[offset + 8:offset + 16] = b"reserved"
        source.write_bytes(layout.raw)
        self.bench.open_skeleton(source)
        self.bench.collider_set("A", 0, {"p1": [4, 5, 6]})
        output = self.bench.collider_save(Path(self.tmp.name) / "edited-flat-list.nif")
        after = self._native_shape(output)
        self.assertEqual(bytes(before.properties), bytes(after.properties))
        edited_before, edited_after = before.children[0].properties, after.children[0].properties
        for key in ("bhkMaterial", "bhkRadius", "radius1", "radius2"):
            self.assertEqual(getattr(edited_before, key), getattr(edited_after, key))
        self.assertEqual(edited_before.point2[:], edited_after.point2[:])
        np.testing.assert_allclose(np.asarray(edited_after.point1) * HAVOK_SCALE,
                                   [4, 5, 6], atol=1e-6)
        self.assertEqual(bytes(sibling.properties), bytes(after.children[1].properties))
        output_layout = NifPatch(output)
        offset = output_layout.offsets[after.children[1].id]
        self.assertEqual(output_layout.raw[offset + 8:offset + 16], b"reserved")

        self.bench.collider_remove("A", 0)
        reduced = self.bench.collider_save(Path(self.tmp.name) / "reduced-flat-list.nif")
        reduced_list = self._native_shape(reduced)
        self.assertEqual(len(reduced_list.children), 1)
        self.assertEqual(bytes(sibling.properties), bytes(reduced_list.children[0].properties))
        reduced_layout = NifPatch(reduced)
        offset = reduced_layout.offsets[reduced_list.children[0].id]
        self.assertEqual(reduced_layout.raw[offset + 8:offset + 16], b"reserved")

    def test_numeric_edits_on_flat_list_and_direct_body_are_byte_local(self):
        source = self._flat_source()
        shape = self._native_shape(source)
        raw = NifPatch(source)
        offset = raw.offsets[shape.children[0].id]
        raw.raw[offset + 8:offset + 16] = b"reserved"
        # An untouched axis need not survive a convert-to-game-units round trip.
        struct.pack_into("<f", raw.raw, offset + 20, 0.12345679)
        source.write_bytes(raw.raw)
        self.bench.open_skeleton(source)
        cap = self.bench.rig.capsule_row("A", 0)
        np.testing.assert_allclose(cap["sourceRadii"], np.array([.01, .02, .03]) * HAVOK_SCALE)
        self.assertFalse(cap["normalizesRadii"])
        self.bench.collider_set("A", 0, {"p1": [1.5, *cap["p1"][1:]]})
        self.bench.collider_set("B", 0, {"radius": 4.5})
        saved = self.bench.collider_save(Path(self.tmp.name) / "partial.nif")
        expected = raw.raw.copy()
        struct.pack_into("<f", expected, offset + 16, 1.5 / HAVOK_SCALE)
        direct = raw.offsets[self.bench.rig.body("B").capsules[0].block]
        for field in (4, 28, 44):
            struct.pack_into("<f", expected, direct + field, 4.5 / HAVOK_SCALE)
        self.assertEqual(Path(saved).read_bytes(), expected)
        self.assertEqual(source.read_bytes(), raw.raw)
        self.bench.collider_set("A", 0, {"radius": 5})
        self.assertTrue(self.bench.rig.capsule_row("A", 0)["normalizesRadii"])
        saved = self.bench.collider_save(Path(self.tmp.name) / "normalized.nif")
        for field in (4, 28, 44):
            struct.pack_into("<f", expected, offset + field, 5 / HAVOK_SCALE)
        self.assertEqual(Path(saved).read_bytes(), expected)
        self.bench.open_skeleton(saved)
        self.assertNotIn("sourceRadii", self.bench.rig.capsule_row("A", 0))

    def test_list_links_must_match_all_indices_and_the_edited_leaf_must_be_unique(self):
        source = self._flat_source()
        obj = self.pynifly.NifFile(str(source))
        owner = obj.nodes["A"].collision_object.body
        other = obj.nodes["B"].collision_object.body.id
        shape = owner.shape
        ids = [c.id for c in shape.children]
        raw = NifPatch(source)

        def allowed(children):
            return raw.capsule_list(shape.id, owner.id, children, ids[:1])

        self.assertTrue(allowed(ids))
        self.assertFalse(allowed(ids[::-1]))
        self.assertFalse(allowed(ids[:1]))
        self.assertFalse(allowed([ids[0], ids[0]]))
        for shared in (ids[0], shape.id):
            struct.pack_into("<I", raw.raw, raw.offsets[other], shared)
            self.assertFalse(allowed(ids))

    def test_direct_capsule_edits_only_selected_fields_even_with_opaque_data(self):
        layout = NifPatch(self.path)
        block = self.bench.rig.body("A").capsules[0].block
        offset = layout.offsets[block]
        layout.raw[offset + 8:offset + 16] = bytes.fromhex("3400000048000000")
        self.path.write_bytes(layout.raw)
        self.bench.open_skeleton(self.path)
        self.bench.collider_set("A", 0, {"p1": [1, 2, 3], "radius": 4.5})
        out = Path(self.bench.collider_save(Path(self.tmp.name) / "direct-opaque.nif"))
        expected = layout.raw.copy()
        struct.pack_into("<3f", expected, offset + 16, *(i / HAVOK_SCALE for i in [1, 2, 3]))
        for index in (4, 28, 44):
            struct.pack_into("<f", expected, offset + index, 4.5 / HAVOK_SCALE)
        self.assertEqual(out.read_bytes(), expected)
        self.assertEqual(self.path.read_bytes(), layout.raw)
        self.bench.open_skeleton(out)
        capsule = self.bench.rig.body("A").capsules[0]
        self.assertAlmostEqual(capsule.radius, 4.5, places=5)
        np.testing.assert_allclose(capsule.p1, [1, 2, 3], atol=1e-6)

    def test_direct_edit_requires_a_unique_matching_owner_and_known_size(self):
        layout = NifPatch(self.path)
        block = self.bench.rig.body("A").capsules[0].block
        first, second = [i for i, kind in enumerate(layout.types) if kind == "bhkRigidBody"]
        owner, other = (first, second) if layout.direct_capsule(block, first) else (second, first)
        self.assertTrue(layout.direct_capsule(block, owner))
        self.assertFalse(layout.direct_capsule(block, other))
        layout.sizes[block] -= 1
        self.assertFalse(layout.direct_capsule(block, owner))
        layout.sizes[block] += 1
        struct.pack_into("<I", layout.raw, layout.offsets[other], block)
        self.assertFalse(layout.direct_capsule(block, owner))
        self.assertFalse(layout.direct_capsule(block, other))

    def test_rigid_body_data_is_not_a_second_shape_link(self):
        layout = NifPatch(self.path)
        block = self.bench.rig.body("A").capsules[0].block
        owner, other = sorted((i for i, name in enumerate(layout.types) if name == "bhkRigidBody"),
                              key=lambda i: not layout.direct_capsule(block, i))
        # The wolf repeats a shape ID in other bodies at byte offsets 236 and 240.
        offset = layout.offsets[other]
        self.assertGreaterEqual(layout.sizes[other], 240)
        struct.pack_into("<I", layout.raw, offset + 236, block)
        self.assertTrue(layout.direct_capsule(block, owner))
        # An unrecognised shape container could own the same child at this offset.
        layout.types[other] = "bhkListShape"
        self.assertFalse(layout.direct_capsule(block, owner))

    def test_numeric_matches_in_joint_payloads_and_list_material_are_not_shape_links(self):
        layout = NifPatch(self.path)
        block = self.bench.rig.body("A").capsules[0].block
        a, b = sorted((i for i, kind in enumerate(layout.types) if kind == "bhkRigidBody"),
                      key=lambda i: not layout.direct_capsule(block, i))
        other = self.bench.rig.body("B").capsules[0].block
        self.assertEqual(layout.bs_version, 100)
        # Append a block to the in-memory layout only. Keep both actual body links intact.
        extra = layout.block_count
        layout.offsets[extra] = len(layout.raw)
        layout.types.append("")
        layout.sizes.append(0)

        def append(kind, data):
            layout.types[extra] = kind
            layout.sizes[extra] = len(data)
            layout.raw[layout.offsets[extra]:] = data

        for kind, size in (("bhkRagdollConstraint", 169), ("bhkLimitedHingeConstraint", 157)):
            with self.subTest(kind=kind):
                data = bytearray(size)
                struct.pack_into("<4I", data, 0, 2, a, b, 1)
                for pos in (39, 59, 123):
                    struct.pack_into("<I", data, pos, block)
                append(kind, data)
                self.assertTrue(layout.direct_capsule(block, a))
                append(kind, data[:-1])
                self.assertFalse(layout.direct_capsule(block, a))
                struct.pack_into("<I", data, 8, block)
                append(kind, data)
                self.assertFalse(layout.direct_capsule(block, a))

        data = bytearray(44)
        struct.pack_into("<II", data, 0, 1, other)
        struct.pack_into("<I", data, 11, block)
        struct.pack_into("<I", data, 36, 1)
        append("bhkListShape", data)
        self.assertTrue(layout.direct_capsule(block, a))
        append("bhkUnknownContainer", data)
        self.assertFalse(layout.direct_capsule(block, a))
        append("bhkListShape", data)
        layout.bs_version = 83
        self.assertFalse(layout.direct_capsule(block, a))
        layout.bs_version = 100
        for pos, value in ((0, 0xFFFFFFFF), (36, 0), (4, block)):
            changed = data.copy()
            struct.pack_into("<I", changed, pos, value)
            append("bhkListShape", changed)
            self.assertFalse(layout.direct_capsule(block, a))

    def test_direct_capsule_retains_raw_radii_on_an_endpoint_edit(self):
        source = self._flat_source()
        nif = self.pynifly.NifFile(str(source))
        target = nif.nodes["A"].collision_object.body
        raw = target.shape.children[0].properties
        target.add_shape(raw)
        source = Path(self.tmp.name) / "direct.nif"
        nif.filepath = str(source)
        nif.save()
        self.bench.open_skeleton(source)
        self.bench.collider_translate("A", 0, [1, 2, 3])
        output = self.bench.collider_save(Path(self.tmp.name) / "direct-edited.nif")
        reopened = self._native_shape(output).properties
        self.assertEqual((reopened.bhkMaterial, reopened.bhkRadius, reopened.radius1, reopened.radius2),
                         (raw.bhkMaterial, raw.bhkRadius, raw.radius1, raw.radius2))

    def test_fit_recipe_replaces_the_old_native_capsule_even_at_the_same_radius(self):
        source = self._flat_source()
        self.bench.open_skeleton(source)
        original = self.bench.rig.body("A").capsules[0]
        expected_radius = self._native_shape(source).children[0].properties.radius1
        self.bench.rig.apply_fit("A", cap("A", p1=(4, 5, 6), radius=original.radius))
        replay = MorphBench(self.cfg)
        replay.open_skeleton(source)
        replay.workspace_replay(self.bench.rig.edit_actions)
        for editor, name in ((self.bench, "direct-fit.nif"), (replay, "replayed-fit.nif")):
            output = editor.collider_save(Path(self.tmp.name) / name)
            bundle = self._native_shape(output)
            self.assertEqual(len(bundle.children), 1)
            props = bundle.children[0].properties
            self.assertEqual((props.bhkRadius, props.radius1, props.radius2), (expected_radius,) * 3)

    def _nested_source(self):
        from pyn.nifdefs import bhkCapsuleShapeProps, bhkListShapeProps
        nif = self.pynifly.NifFile(str(self.path))

        def add_bundle(parent, material, capacity):
            props = bhkListShapeProps()
            props.bhkMaterial = material
            props.childFilter_flags = capacity
            return parent.add_shape(props)

        def add_capsule(parent, height, material):
            props = bhkCapsuleShapeProps()
            props.bhkMaterial = material
            props.point1, props.point2 = (0, 0, height), (0, 0, height + 0.1)
            props.bhkRadius, props.radius1, props.radius2 = 0.01, 0.02, 0.03
            return parent.add_shape(props)

        bundle = add_bundle(nif.nodes["A"].collision_object.body, 1591009235, 0x80000004)
        head = add_capsule(bundle, 1, 591247106)
        nested = add_bundle(bundle, 398949039, 0x80000002)
        shared = add_capsule(nested, 2, 591247106)
        add_capsule(nested, 3, 3741512247)
        add_capsule(bundle, 4, 591247106)
        bundle.add_child(shared)
        bundle.add_child(head)
        source = Path(self.tmp.name) / "nested-list.nif"
        nif.filepath = str(source)
        nif.save()
        return source

    def _native_shape(self, source):
        # Keep the native file alive as long as its shape is read by the caller.
        return self.pynifly.NifFile(str(source)).nodes["A"].collision_object.body.shape

    def test_nested_list_edit_preserves_groups_materials_and_shared_leaves(self):
        source = self._nested_source()
        source_bytes = source.read_bytes()
        self.bench.open_skeleton(source)

        state = self.bench.collider_edit_state()
        rows = [row for row in state["capsules"] if row["bone"] == "A"]
        self.assertEqual([row["index"] for row in rows], list(range(6)))
        self.assertTrue(all(row["editable"] and row["fixedTopology"] for row in rows))
        operations = [lambda: self.bench.collider_add("A", [0, 0, 0], [0, 0, 1], 1),
                      lambda: self.bench.collider_remove("A", 1),
                      lambda: self.bench.rig.apply_fit("A", cap("A"))]
        for action in operations:
            with self.assertRaisesRegex(ValueError, "preserve the nested list"):
                action()
            self.assertEqual(self.bench.collider_edit_state(), state)

        self.bench.collider_set("A", 1, {"radius": 5})
        self.bench.collider_set("A", 2, {"p1": [4, 5, 6]})
        geometry = self.bench.rig.local_capsules(["A"])[0]
        self.assertEqual(geometry["shapeChildren"], ["bhkCapsuleShape", "bhkListShape",
                                                     "bhkCapsuleShape", "bhkCapsuleShape",
                                                     "bhkCapsuleShape"])
        output = self.bench.collider_save(Path(self.tmp.name) / "nested-edited.nif")
        before, after = map(self._native_shape, (source, output))
        self.assertEqual(bytes(before.properties), bytes(after.properties))
        self.assertEqual(bytes(before.children[1].properties), bytes(after.children[1].properties))
        self.assertEqual(before.children[1].properties.bhkMaterial, 398949039)
        self.assertEqual(before.children[1].children[0].id, before.children[3].id)
        self.assertNotEqual(after.children[1].children[0].id, after.children[3].id)
        self.assertEqual(before.children[0].id, before.children[4].id)
        self.assertEqual(after.children[0].id, after.children[4].id)
        for index in (0, 2, 3, 4):
            self.assertEqual(bytes(before.children[index].properties),
                             bytes(after.children[index].properties))
        changed_before, changed_after = before.children[1].children, after.children[1].children
        self.assertEqual(changed_before[0].properties.bhkMaterial,
                         changed_after[0].properties.bhkMaterial)
        self.assertEqual(changed_before[0].properties.point1[:],
                         changed_after[0].properties.point1[:])
        self.assertAlmostEqual(changed_after[0].properties.radius1 * HAVOK_SCALE, 5, places=5)
        for key in ("bhkMaterial", "bhkRadius", "radius1", "radius2"):
            self.assertEqual(getattr(changed_before[1].properties, key),
                             getattr(changed_after[1].properties, key))
        np.testing.assert_allclose(np.asarray(changed_after[1].properties.point1) * HAVOK_SCALE,
                                   [4, 5, 6], atol=1e-6)
        self.assertEqual(source.read_bytes(), source_bytes)

    def test_nested_capsule_opaque_data_survives_other_edits_and_blocks_its_own_edit(self):
        source = self._nested_source()
        before = self._native_shape(source)
        layout = NifPatch(source)
        offset = layout.offsets[before.children[0].id]
        guard = b"reserved"
        layout.raw[offset + 8:offset + 16] = guard
        source.write_bytes(layout.raw)
        self.bench.open_skeleton(source)
        self.bench.collider_set("A", 1, {"radius": 5})
        output = self.bench.collider_save(Path(self.tmp.name) / "siblings.nif")
        after_layout = NifPatch(output)
        after = self._native_shape(output)
        after_offset = after_layout.offsets[after.children[0].id]
        self.assertEqual(after_layout.raw[after_offset + 8:after_offset + 16], guard)

        self.bench.collider_set("A", 0, {"radius": 5})
        refused = Path(self.tmp.name) / "refused.nif"
        with self.assertRaisesRegex(ValueError, "capsule 0 on A carries data"):
            self.bench.collider_save(refused)
        self.assertFalse(refused.exists())

    def test_flat_and_nested_lists_with_native_filters_are_read_only(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                self._check_list_native_filter(nested)

    def _check_list_native_filter(self, nested):
        source = self._nested_source() if nested else self._flat_source()
        shape = self._native_shape(source)
        if nested:
            shape = shape.children[1]
        layout = NifPatch(source)
        size = layout.sizes[shape.id]
        filter_count = layout.offsets[shape.id] + size - 4
        self.assertEqual(struct.unpack_from("<I", layout.raw, filter_count), (0,))
        size_table = struct.pack(f"<{len(layout.sizes)}I", *layout.sizes)
        self.assertEqual(layout.raw.count(size_table), 1)
        struct.pack_into("<I", layout.raw, layout.raw.index(size_table) + 4 * shape.id, size + 4)
        native_filter = struct.pack("<I2BH", 1, 4, 2, 1)
        layout.raw[filter_count:filter_count + 4] = native_filter
        source.write_bytes(layout.raw)

        self.bench.open_skeleton(source)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            self.bench.collider_set("A", 1, {"radius": 5})
        self.bench.collider_set("B", 0, {"radius": 5})
        output = self.bench.collider_save(Path(self.tmp.name) / f"unrelated-edit-{nested}.nif")
        reopened = self._native_shape(output)
        if nested:
            reopened = reopened.children[1]
        out_layout = NifPatch(output)
        filter_count = out_layout.offsets[reopened.id] + size - 4
        self.assertEqual(out_layout.raw[filter_count:filter_count + 8], native_filter)

    def test_refused_nested_refit_keeps_already_fitted_bodies_unmodified(self):
        self.bench.open_skeleton(self._nested_source())
        self.bench.attach(common.model(common.grid("mesh", 2, 2)), rig=self.bench.rig)
        original = self.bench.collider_edit_state()
        vertices = common.grid("mesh", 2, 2).verts
        with (patch.object(self.bench, "collider_bones", return_value=["B", "A"]),
              patch.object(self.bench, "covered_skin_points", return_value=vertices),
              patch.object(ColliderSet, "fit", side_effect=lambda bone, *_: cap(bone, radius=5))):
            preview = self.bench.collider_fit(apply=False)
            self.assertEqual([row["fitted"] for row in preview], [True, True])
            with self.assertRaisesRegex(ValueError, "preserve the nested list"):
                self.bench.collider_fit()
        self.assertEqual(self.bench.collider_edit_state(), original)

    def test_unsupported_list_is_detected_and_kept_read_only(self):
        from pyn.nifdefs import bhkBoxShapeProps, bhkCapsuleShapeProps, bhkListShapeProps
        nif = self.pynifly.NifFile(str(self.path))
        target = nif.nodes["A"].collision_object.body
        bundle = target.add_shape(bhkListShapeProps())
        props = bhkCapsuleShapeProps()
        props.point1, props.point2 = (0, 0, 0), (0, 0, 0.1)
        props.bhkRadius = props.radius1 = props.radius2 = 0.02
        bundle.add_shape(props)
        bundle.add_shape(bhkBoxShapeProps())
        mixed = Path(self.tmp.name) / "mixed.nif"
        nif.filepath = str(mixed)
        nif.save()
        del nif
        self.bench.open_skeleton(mixed)
        state = self.bench.collider_edit_state()
        row = next(row for row in state["bodies"] if row["bone"] == "A")
        self.assertEqual((row["shapeKind"], row["editable"]), ("bhkListShape", False))
        with self.assertRaisesRegex(ValueError, "unsupported"):
            self.bench.collider_set("A", 0, {"radius": 5})
        # Even a direct reference mutation cannot make the writer silently drop the box.
        self.bench.rig.body("A").capsules[0].radius = 8
        out = Path(self.tmp.name) / "must-not-exist.nif"
        with self.assertRaisesRegex(ValueError, "unsupported"):
            self.bench.collider_save(out)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    common.main()
