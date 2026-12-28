"""Offline counterexamples for frame pairing, skin samples and engine interpretation."""
import copy
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import common
from test_ragdoll import HkxCase, Packfile, quat_z, turn_z

GAME = common.HERE / "game"
with patch.object(sys, "path", [str(GAME), *sys.path]):
    from engines import FingerSettings, RF11, RF12, constraint_scales, fsmp_steps, inspect_constraint, post_centres, setup_error
    from verify_creature_contacts import (advance_surface, bracket, bullet_step, closest, compare_point, gaps_for,
                                          pose_window, prediction_check, separation, single_bone, sphere)
    from creature_probes import (BONES, DATA as CREATURES, INDICES, SHAPES, cbpc_export,
                                 radius_series, scenario as boundary_scenario)
    from scenario import plan
    from verify_creatures import (PLUGIN, all_edits, author, check_delta, check_geometry, morph_readback,
                                  observe_capsule, skin_sample, source_vertices)
    from verify_creature_cbpc import last_second, primitives, selected
    from verify_creature_fsmp import frame_errors, unprefix
    from verify_hands import finger_reference, finger_setup
    from verify_motion import HandMotion, check_stream, hand_gaps, pass_palette, topology


def frame(x=0):
    return dict(translation=[x, 0, 0], rotation=np.eye(3).tolist(), scale=1)


class CreatureCapsuleTests(unittest.TestCase):
    def setUp(self):
        self.local = dict(p1=[0, 0, 0], p2=[2, 0, 0], radius=.5)
        self.offset = np.eye(4)
        self.offset[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
        self.offset[0, 3] = 1
        shape = dict(kind="capsule", space="world", status="available", radiusGameUnits=1,
                     localA=[0, 0, 0], localB=[4, 0, 0], a=[5, 0, 0], b=[5, 4, 0])
        self.body = dict(membership="cell_world", nodeWorld=dict(frame(3), scale=.4),
                         bodyWorld=dict(frame(5), rotation=self.offset[:3, :3].tolist()), shape=shape)

    def check(self):
        return observe_capsule(self.body, self.local, self.offset, 2.)

    def test_export_control_requires_both_ends_and_radius_to_change(self):
        previous = [0., 0., 0., 2., 0., 0., .5]
        for keep in (slice(0, 3), slice(3, 6), slice(6, 7)):
            values = [1., 0., 0., 4., 0., 0., .9]
            values[keep] = previous[keep]
            plan = {"skeleton": "original", "exports": {"paired": {"capsules": {"leg": values}}}}
            with self.subTest(keep=keep), patch("verify_creatures.digest", return_value="original"), \
                    patch("verify_creatures.MorphBench") as editor, \
                    patch("verify_creatures.capsule_values", return_value={"leg": previous}):
                with self.assertRaisesRegex(ValueError, "Weak negative control"):
                    author(None, plan, "paired", None, None)
                editor.return_value.collider_save.assert_not_called()

    def test_individual_writes_must_preserve_opaque_bytes_and_unselected_capsules(self):
        layout = SimpleNamespace(raw=bytes(104), offsets={2: 8, 3: 56})
        blocks = {"leg": 2, "foot": 3}
        data = bytearray(layout.raw)
        data[8 + 4] = data[8 + 47] = 1
        check_delta(layout, data, blocks, ["leg"])
        for i in (0, 8, 8 + 8, 8 + 15, 56 + 4):
            bad = data.copy()
            bad[i] = 1
            with self.subTest(i=i), self.assertRaises(ValueError):
                check_delta(layout, bad, blocks, ["leg"])
        for bad in (layout.raw, data[:-1], data + b"\x00"):
            with self.assertRaises(ValueError):
                check_delta(layout, bad, blocks, ["leg"])
        with self.assertRaisesRegex(ValueError, "Missing change to foot"):
            check_delta(layout, data, blocks, blocks)

    def test_full_export_preserves_controls_and_moves_all_other_capsules(self):
        exports = CREATURES["wolf"]["exports"]
        sample = [2, 1, 0, 3, 5, 7, 1]
        controls = exports["paired"]["capsules"] | exports["lower-leg"]["capsules"]
        values = all_edits(dict(controls, other=sample), exports)
        other = values.pop("other")
        self.assertEqual(values, controls)
        self.assertEqual(other[6], .5)
        delta = np.subtract(other[:6], sample[:6])
        np.testing.assert_array_equal(delta[:3], delta[3:])
        self.assertTrue(.4 < np.linalg.norm(delta[:3]) < .5)

    def test_export_rejects_unknown_variant_or_changed_skeleton_before_editing(self):
        plan = {"skeleton": "original", "exports": {"paired": {}}}
        with patch("verify_creatures.digest", return_value="different"), patch("verify_creatures.MorphBench") as editor:
            for variant in ("missing", "paired"):
                with self.assertRaisesRegex(ValueError, "Unexpected source"):
                    author(None, plan, variant, None, None)
            editor.assert_not_called()

    def test_uses_actor_scale_once_and_hkx_for_node_projection(self):
        result = self.check()
        self.assertGreater(result.pop("nodeOnly"), 4.)
        self.assertEqual(set(result.values()), {0.})

    def test_body_motion_is_distinct_from_an_authored_shape_error(self):
        self.body["bodyWorld"]["translation"][0] += 3.
        self.body["shape"]["a"][0] += 3.
        self.body["shape"]["b"][0] += 3.
        result = self.check()
        self.assertEqual((result["mapped"], result["rotate"], result["moveOrigin"]), (3., 3., 0.))
        self.assertEqual((result["world"], result["local"]), (0., 0.))
        check_geometry([result])
        self.local["p2"][0] += 1.
        result = self.check()
        self.assertEqual((result["observed"], result["world"], result["local"]), (0., 2., 2.))

        with self.assertRaises(ValueError):
            check_geometry([result])

    def test_wrong_radius_or_actor_scale_fails_even_on_a_good_body_pose(self):
        with self.assertRaises(ValueError):
            check_geometry([observe_capsule(self.body, self.local, self.offset, 1.)])
        self.local["radius"] = 1.
        with self.assertRaises(ValueError):
            check_geometry([self.check()])
        self.local["radius"] = float("nan")
        with self.assertRaises(ValueError):
            self.check()

    def test_rejects_world_coordinates_inconsistent_with_measurement(self):
        self.body["shape"]["b"][0] += .1
        with self.assertRaisesRegex(ValueError, "observer"):
            check_geometry([self.check()])

    def test_detached_never_reports_world_alignment(self):
        self.body.update(membership="detached", bodyWorld=None)
        shape = self.body["shape"]
        shape.update(space="body_local", a=shape.pop("localA"), b=shape.pop("localB"))
        self.assertEqual(self.check(), {"local": 0., "radius": 0.})
        self.body["membership"] = "other_world"
        with self.assertRaises(ValueError):
            self.check()

    def test_rejects_indeterminate_poses(self):
        for bad in (0, -1, np.nan):
            with self.assertRaises(ValueError):
                observe_capsule(self.body, self.local, self.offset, bad)
        self.body["bodyWorld"]["rotation"][0][1] = 1
        with self.assertRaises(ValueError):
            self.check()
    def test_only_initial_read_can_use_unchanged_vertices(self):
        shape = SimpleNamespace(verts=np.array([[1., 0., 0.]]))
        output = shape.verts + [0, .125, 0]
        mesh = dict(vertices=[dict(cpuPosition=[1, 0, 0])])
        self.assertIs(source_vertices(shape, output, mesh, [0], entry=True), shape.verts)
        self.assertIs(source_vertices(shape, output, mesh, [0], entry=False), output)
        mesh["vertices"][0]["cpuPosition"][1] = .25
        self.assertIs(source_vertices(shape, output, mesh, [0], entry=True), output)

    def test_both_morph_reads_must_cover_the_same_npc_and_all_body_channels(self):
        before = dict(args=dict(function="GetBodyMorph", args=[dict(form="0xD000901"), "torso", "CLAW.Distribution"]))
        after = copy.deepcopy(before)
        steps = [before, dict(name="Push werewolf"), after]
        before["name"], after["name"] = "start", "end"
        reply = b'{"called":true,"returnedType":"float","returned":0.125}'
        with patch("pathlib.Path.read_bytes", return_value=reply):
            def check(keys=("torso",)):
                return morph_readback(GAME, steps, keys, {"torso": .125})
            self.assertEqual(check(), (0xD000901, 0))
            with self.assertRaises(ValueError):
                check(("torso", "chest"))
            with self.assertRaises(ValueError):
                morph_readback(GAME, steps, ("torso",), {"torso": .25})
            after["args"]["args"][0]["form"] = "0xD000900"
            with self.assertRaises(ValueError):
                check()

    def test_partial_blends_drop_the_vertex_not_just_the_missing_weight(self):
        names = ["hip", "spine", "tail"]
        verts = np.array([[2., 0., 0.], [4., 0., 0.]])
        shape = SimpleNamespace(skin_to_bone={n: np.eye(4) for n in names})
        def bone(index, x):
            rows = np.eye(4)[:3]
            rows[0, 3] = x
            return dict(index=index, name=names[index], world=frame(x), nodeWorldMatches=True,
                        skinToBone=frame(), skinToWorldRows=rows.ravel().tolist())
        missing = dict(index=2, name=None, world=None, skinToWorldRows=None, skinToBone=frame())
        mesh = dict(boneCount=3, transformCount=2, skinStatus="partial", bones=[bone(0, 2), bone(1, 6), missing],
                    missingBoneNodes=[2], vertices=[dict(predictedWorld=[7., 0., 0.]), dict(predictedWorld=None)])
        weights = np.array([[.25, .75, 0.], [.5, 0., .5]])
        result = skin_sample(mesh, {}, shape, names, [0, 1], verts, weights)
        self.assertEqual(result["forecast"].tolist(), [[7., 0., 0.]])
        with self.assertRaises(ValueError):
            skin_sample(mesh, {"hip": dict(nodeWorld=frame(3))}, shape, names, [0, 1], verts, weights)
        weights[0] = [.25, .5, .25]
        with self.assertRaises(ValueError):
            skin_sample(mesh, {}, shape, names, [0, 1], verts, weights)


class ContactBoundaryTests(unittest.TestCase):
    def test_boundary_plan_keeps_scene_and_exit_and_pins_both_meshes(self):
        actors = ["0x0D000900", "0x0D000901"]
        witness = dict(name="Verify both witnesses", args=dict(refs=actors), poll=True)
        steps = [dict(name="start"), witness]
        for actor, name in zip(actors, SHAPES):
            req = dict(targetFormId=int(actor, 16), selection=dict(name=SHAPES[name], path="old", indices=[3]))
            steps.append({"name": name+" idle 0", "args": {"request": req}, "assert": []})
            steps.append(dict(name="push " + name))
        steps.extend([dict(name="werewolf motion 13"), dict(name="exit")])
        original = dict(cell="RealmLorkhan", requireSaveCustody=True, steps=steps)
        saved = copy.deepcopy(original)
        result = boundary_scenario("vr", original, "fitted", True)["steps"]
        self.assertEqual(original, saved)
        self.assertEqual(result[:2], steps[:2])
        self.assertEqual(result[-1], steps[-1])
        captures = [t for t in result if t["name"].startswith("Reference nodes ")]
        self.assertEqual(len(captures), 5)
        self.assertNotIn("poll", captures[0])
        self.assertEqual(len(captures[0]["args"]["nodes"]), 29)
        self.assertFalse(any(t["name"].startswith("push ") for t in result))
        self.assertEqual([t["args"]["version"] for t in result if t["name"].startswith("fsmp ")], ["1.0.1"]*8)
        for step in result:
            if " geo " in step["name"]:
                selection = step["args"]["request"]["selection"]
                self.assertNotIn("path", selection)
                self.assertEqual(selection["indices"], INDICES[step["name"].split()[0]]+[3])
        with self.assertRaises(ValueError):
            boundary_scenario("se", original, "fitted", True)
        actors.reverse()
        with self.assertRaises(ValueError):
            boundary_scenario("vr", original, "fitted", False)

    def test_native_path_control_moves_only_the_extra_player_spheres(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            config = common.Config(root / "settings.json")
            def export(layout, edition="vr"):
                txt, _, _ = cbpc_export(config, root / layout, {}, edition, layout, None)
                body, sources = txt.read_text(encoding="utf-8").split("[NPC]\n")
                return body, np.array([list(map(float, row.split(","))) for row in sources.splitlines()])

            with self.assertRaisesRegex(ValueError, "VR scene"):
                export("track", "se")
            original, near = export("track")
            control, away = export("track-away")
            self.assertEqual(original, control)
            np.testing.assert_array_equal(near[0], [0, 0, 0, 3.25])
            np.testing.assert_array_equal(away[0], near[0])
            np.testing.assert_array_equal(away[1:], near[1:] + [0, 0, 150, 0])
            # Head and finger observations from B04, in the player's NPC frame.
            for point, scale in (([-101, 477, 64], 1.2), ([-34, 22, 94], 1.13), ([-86, -9, 17], 1.13)):
                receiver = [(np.array(point), 6 * scale)]
                for panel, inside in ((near, True), (away, False)):
                    gap, _, _ = separation(receiver, [(p[:3], p[3]) for p in panel])
                    self.assertEqual(gap < 0, inside)

    def test_equal_centres_isolate_the_radius_and_reverse_the_probe_order(self):
        for species, scale in (("wolf", 1.20), ("werewolf", 1.13)):
            for edition in ("se", "vr"):
                series = radius_series(species, edition, scale, False)
                self.assertEqual(len(series), 11)
                self.assertEqual(len({entry[:3] for entry in series}), 1)
                self.assertEqual(series[::-1], radius_series(species, edition, scale, True))
                gaps = [(x - r)*scale - 3.25 for x, _, _, r in series]
                self.assertTrue(all(a < b for a, b in zip(gaps, gaps[1:])))
                # At both extrema of the observed offsets there must be a receiver
                # on each side. In SE the original +/-0.06 scan was entirely inside.
                offsets = (-.103, -.091) if edition == "se" else (
                    (.041, .741) if species == "wolf" else (-.007, .004))
                for shift in offsets:
                    self.assertLess(gaps[0] + shift, -.05)
                    self.assertGreater(gaps[-1] + shift, .05)

    def test_sphere_applies_world_scale_once_and_rejects_mirrors(self):
        world = dict(rotationRowMajor=[0, -1, 0, 1, 0, 0, 0, 0, 1], translation=[5, 2, 3], scale=1.25)
        node = dict(world=world, status="available")
        pos, radius = sphere(node, [4, 2, -4, 8])
        np.testing.assert_allclose(pos, [2.5, 7, -2])
        self.assertEqual(radius, 10)
        world["rotationRowMajor"][-1] = -1
        with self.assertRaises(ValueError):
            sphere(node, [4, 2, -4, 8])

    def test_contact_window_requires_five_consistent_world_observations_around_delivery(self):
        event = dict(windowStartNs=11, windowEndNs=49)
        frames = [dict(sessionId="sample", loadGeneration=2, producerMonotonicNs=10*i,
                       space="world", quality="complete", coherence=dict(mode="single_main_thread_task"),
                       nodes=[dict(name="NPC", identity=dict(runtimeHandle=7))]) for i in range(1, 6)]
        pose_window(frames, event)
        for change in (dict(sessionId="other"), dict(loadGeneration=3), dict(space="local"),
                       dict(quality="partial"), dict(producerMonotonicNs=20),
                       dict(nodes=[dict(name="NPC", identity=dict(runtimeHandle=8))])):
            altered = [*frames]
            altered[2] = dict(frames[2], **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                pose_window(altered, event)
        with self.assertRaises(ValueError):
            pose_window(frames[:-1], event)
        with self.assertRaises(ValueError):
            pose_window(frames, dict(event, windowEndNs=51))

    def test_distinct_vr_roots_share_an_origin_but_not_an_off_axis_collider(self):
        actor = dict(form=0x0D000900, runtimeHandle=22)

        def node(name, origin, first=False):
            form = "0x00000014" if name == "NPC" else "0x0D000900"
            identity = dict(form=form, sourcePlugin=PLUGIN, runtimeHandle=22, loadGeneration=3)
            turn = [0, -1, 0, 1, 0, 0, 0, 0, 1] if first else np.eye(3).ravel()
            world = dict(rotationRowMajor=turn, translation=origin, scale=1.)
            return dict(form=form, identity=identity, status="available", name=name, world=world, firstPerson=first)

        origin = [3, 4, 0]
        row = dict(ok=True, producerMonotonicNs=100, loadGeneration=3,
                   nodes=[node("NPC", origin, True), node("receiver", [13, 4, 0]), node("NPC", origin)])
        coords = dict(NPC=[[[10, 0, 0, 2]]], receiver=[[[0, 0, 0, 1]]])

        def predict(first):
            gap, _, _ = gaps_for(["receiver"], row, actor, coords, "NPC", first)["receiver"]
            return prediction_check(gap, gap, 1)

        self.assertEqual(predict(False), "inside")
        self.assertEqual(predict(True), "mismatch")
        row["nodes"].pop()
        with self.assertRaises(ValueError):
            predict(False)

    def test_callback_does_not_certify_a_transient_overlap(self):
        for count in (0, 1):
            self.assertEqual(prediction_check(-.0012, .0045, count), "transition")
            self.assertEqual(prediction_check(0, .001, count), "transition")
        self.assertEqual(prediction_check(.001, .2, 0), "outside")
        self.assertEqual(prediction_check(-.1, -.05, 0), "mismatch")
        rows = dict(a=dict(min=-4, max=-2, events=3), b=dict(min=-.1, max=-.02, events=4),
                    c=dict(min=.01, max=.04, events=0), d=dict(min=2, max=7, events=0))
        self.assertEqual(bracket(rows), dict(event=(-.1, -.02), quiet=(.01, .04), separated=True))
        rows["c"]["min"] = -.01
        self.assertFalse(bracket(rows)["separated"])
        rows["c"]["events"] = 1
        self.assertFalse(bracket(rows)["separated"])
        rows["d"]["events"] = 1
        with self.assertRaises(ValueError):
            bracket(rows)
        rows["d"]["events"] = -1
        with self.assertRaises(ValueError):
            bracket(rows)

    def test_sphere_capsule_uses_nearest_interior_or_endpoint(self):
        sources = [(np.zeros(3), 1.), (np.array([20., 0., 0.]), 2.)]
        a = np.array([2.8, 0, 0])
        side = [(a + [0, -3, 0], 2.), (a + [0, 3, 0], 2.)]
        tip = [(a, 2.), (a + [6, 0, 0], 2.)]
        for ends, t in ((side, .5), (side[::-1], .5), (tip, 0.), (tip[::-1], 1.)):
            gap, index, position = separation(ends, sources[::-1])
            self.assertEqual((index, position), (1, t))
            self.assertAlmostEqual(gap, -.2)
        self.assertGreater(separation([side[0]], sources)[0], 1.)
        with self.assertRaises(ValueError):
            separation([side[0], (side[1][0], 1.5)], sources)

    def test_only_single_bone_support_is_a_rigid_contact_witness(self):
        shape = SimpleNamespace(verts=np.array([[2., 0., 0.], [4., 1., 1.], [1., 2., 3.]]),
                                bones={"a": SimpleNamespace(weights={0: 1., 1: 1., 2: .7}),
                                       "b": SimpleNamespace(weights={0: .0001, 2: .3})},
                                skin_to_bone={"a": np.eye(4)})
        shape.skin_to_bone["a"][0, 3] = -1.
        ids, xyz = single_bone(shape, "a")
        self.assertEqual(ids, [1])
        np.testing.assert_array_equal(xyz, [[3., 1., 1.]])

    def test_first_step_uses_damped_motion_before_constraints(self):
        pre = dict(frame(1), linearVelocity=[-60, 0, 0], angularVelocity=[0, 0, 15])
        body = dict(pre=pre, mass=1, linearDamping=.5, angularDamping=0)
        rotation, shift = bullet_step(body, 1/60)
        np.testing.assert_allclose(shift, [1 - .5**(1/60), 0., 0.])
        np.testing.assert_allclose(rotation[:, 0], [np.cos(.25), np.sin(.25), 0.])
        with self.assertRaises(ValueError):
            bullet_step(body, 1/30)

    def test_game_contact_witnesses_cover_moving_finger_and_two_distinct_head_poses(self):
        for species, fixture in CREATURES["solverWitnesses"].items():
            scale = fixture["scale"]
            radii = [scale * fixture["margin"]] * 2
            for record in fixture["samples"]:
                with self.subTest(species=species, step=record["step"]):
                    points, start = [], []
                    for i, local in enumerate(fixture["local"]):
                        pre = dict(rotation=record["rotation"][i], translation=record["centres"][i],
                                   linearVelocity=record["linearVelocity"][i],
                                   angularVelocity=record["angularVelocity"][i])
                        body = dict(pre=pre, mass=i*.1, linearDamping=.7, angularDamping=.7)
                        offset = np.array([.25, -.125, .375]) * i
                        start.append([np.array(pre["rotation"]) @ local * scale + pre["translation"] - scale*offset])
                        points.append(advance_surface(body, 1/60, [local], scale, offset))
                    prediction = closest(np.array(points), radii)
                    self.assertAlmostEqual(prediction[0], record["referenceGap"], places=6)
                    if record["contact"] is None:
                        self.assertGreater(prediction[0], .1)
                        continue
                    self.assertLess(prediction[0], 0)
                    first = BONES[species][0]
                    actual = dict(record["contact"], a=dict(node=first))
                    diff = compare_point(prediction, actual, first)
                    self.assertLess(diff["depth"], .00005)
                    self.assertLess(diff["point"], .001)
                    self.assertAlmostEqual(diff["cosine"], 1., places=6)
                    if species == "werewolf":
                        self.assertGreater(closest(np.array(start), radii)[0], 0)

    def test_margin_and_point_side_survive_reversed_order(self):
        xyz = np.array([[[9., 0., 0.], [2., 0., 0.]], [[5., 0., 0.], [20., 0., 0.]]])
        prediction = closest(xyz, [2., 1.2])
        gap, i, j = prediction[:3]
        self.assertAlmostEqual(gap, -.2)
        self.assertEqual((i, j), (1, 0))
        self.assertGreater(closest(xyz, [2., .9])[0], 0)
        point = dict(a=dict(node="jaw"), pointA=[3.8, 0, 0], pointB=[4., 0, 0],
                     signedDistance=-.2, normalOnB=[1., 0, 0])
        err = compare_point(prediction, point, "head")
        self.assertEqual(err["cosine"], 1)
        self.assertLess(max(err["point"], err["depth"]), 1e-10)
        self.assertGreater(compare_point(prediction, point, "jaw")["point"], .1)

    def test_process_misses_do_not_excuse_incomplete_solver_pairs(self):
        row = dict(step=40, ready=True, status="observed", diagnostic=True, truncated=False,
                   pre=dict(observedNs=100, timeStep=.01), post=dict(observedNs=102, timeStep=.01),
                   droppedCallbacks=1, contactsDropped=0, contactStatus="no_matching_points", contacts=[],
                   substeps=2, unresolvedBodies=0)
        def replay(*, independent=True, stamp=104, **change):
            data = dict(actor={"form": 20}, fsmp=dict(row, **change), sample=dict(producerMonotonicNs=stamp))
            return list(fsmp_steps([data], ("head", "jaw"), independent=independent))

        self.assertEqual(replay(), [(row, [])])
        for change in (dict(independent=False), dict(stamp=500_000_103), dict(truncated=True),
                       dict(contactsDropped=1), dict(contactStatus="observed"), dict(substeps=0),
                       dict(post=dict(observedNs=102, timeStep=.02))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replay(**change)


class ContactInputTests(unittest.TestCase):
    def test_held_delivery_has_a_full_second_after_the_ack_for_this_command(self):
        command = dict(version=2, owner="test", command="left", sequence=2,
                       publishedTickMs=2000, expiresTickMs=7000)
        ack = dict(acknowledgedByDriver=True, errorRoles=0, rolesUpdated=7, expired=False, command="left",
                   sequence=2, acknowledgedTickMs=2050, observedTickMs=2100, publication=command)
        row = dict(windowEndNs=3_500_000_000, events=[dict(observedNs=t, stringArg="chest")
                                                    for t in (2_500_000_000, 2_500_000_001, 3_500_000_000)])
        self.assertEqual(last_second(ack, dict(command, sequence=1), row, 100), {"chest": 2})
        for other in (dict(command, owner="other"), dict(command, sequence=3), dict(command, command="right")):
            with self.assertRaises(ValueError):
                last_second(ack, other, row, 100)
        for bad in (dict(ack, observedTickMs=2400), dict(ack, rolesUpdated=0), dict(ack, expired=True)):
            with self.assertRaises(ValueError):
                last_second(bad, command, row, 100)
        with self.assertRaises(ValueError):
            last_second(ack, command, row, 2_500_000_000)

    def test_rejects_ambiguous_radii_and_out_of_range_vertex_lists(self):
        for line in ("0,1,2,3 & 4,5,6,7", "0,0,0,nan", "1,2,-1,0"):
            with self.assertRaises(ValueError):
                list(primitives("[Receiver]\n" + line))
        self.assertEqual(selected("0,2-4", 5), [0, 2, 3, 4])
        for ranges in ("2-1", "-1", "0-5", "0-1-2"):
            with self.assertRaises(ValueError):
                selected(ranges, 5)


class CreatureJointTests(unittest.TestCase):
    def test_centre_and_actor_scale_apply_before_comparing_solver_offsets(self):
        node = np.eye(4)
        node[1, 3] = -1.
        shift = np.array([0., 1.32919884, 1.49439991])
        local = frame()
        local["translation"] = [0., -2.32920265, -1.49439991]
        delta = frame_errors(local, node, shift, 1.)
        self.assertLess(delta["offsetGU"], .000004)
        self.assertAlmostEqual(delta["beforeCOM"], 2., places=5)
        self.assertGreater(frame_errors(local, node, -shift, 1.)["offsetGU"], 3.99)
        self.assertGreater(frame_errors(local, node, shift, 1.13)["offsetGU"], .3)
        with self.assertRaises(ValueError):
            frame_errors(local, node, [0., 0., np.nan], 1.)

    def test_scale_powers_are_distinct_and_preserve_angular_limits(self):
        factors = {k: (a, b) for k, a, b in constraint_scales(2)}
        self.assertEqual(factors, dict(lower=(2, 1), upper=(2, 1), stiffness=(8, 32), damping=(1, 1)))
        for scale in (0, -1, np.nan):
            with self.assertRaises(ValueError):
                constraint_scales(scale)

    def test_only_strip_exact_engine_armor_prefix(self):
        self.assertEqual(unprefix("hdtSSEPhysics_AutoRename_Armor_0000a00C CLAW Bone"), "CLAW Bone")
        label = "prefix hdtSSEPhysics_AutoRename_Armor_0000a00C CLAW Bone"
        self.assertEqual(unprefix(label), label)


class FingerReferenceTests(HkxCase):
    def fixture(self, *, child=RF12, parent=1, count=3, angle=30, scale=1, x=2):
        pack = Packfile()
        # A ragdoll with the same names comes first. RF12 is not at the game's usual index.
        pack.ragdoll(pack.skeleton("Ragdoll", [RF11, RF12]))
        sk = pack.skeleton("Animation", ["Root", RF11, child])
        parents = pack._array(sk + 0x18, 3, 2)
        struct.pack_into("<3h", pack.data, parents, -1, 0, parent)
        poses = pack._array(sk + 0x38, count, 48)
        if count == 3:
            struct.pack_into("<12f", pack.data, poses + 96, x, 1, 3, 0, *quat_z(angle), scale, 1, 1, 0)
        return self.write(pack.bytes())

    def test_same_nif_and_xml_distinguish_two_hkx_poses(self):
        rig = SimpleNamespace(parents={RF12: "helper", "helper": RF11},
                              matrices={RF11: np.eye(4), "helper": np.eye(4)})
        xml = (GAME / "fixtures/hand-physics/MBHand.xml").read_text(encoding="utf-8")
        bench = SimpleNamespace(cfg=self.cfg, rig=rig, physics_export=lambda kind: xml)
        joint = dict(rest_node_joint_frames=dict(a=dict(body=RF11, matrix=turn_z(0, 2, 1, 3).tolist()),
                                                 b=dict(body=RF12, matrix=np.eye(4).tolist())))
        first = finger_setup(bench, self.fixture(angle=0), joint)
        second = finger_setup(bench, self.fixture(x=2.25), joint)
        self.assertEqual(first["nifA"], second["nifA"])
        self.assertAlmostEqual(first["shiftGU"], 0)
        self.assertAlmostEqual(second["shiftGU"], .25)
        self.assertAlmostEqual(second["turnDeg"], 30, places=5)
        np.testing.assert_allclose(second["hkxA"], turn_z(30, 2.25, 1, 3), atol=1e-6)
        rig.matrices["helper"][0, 3] = 1
        with self.assertRaises(ValueError):
            finger_setup(bench, self.fixture(), joint)

    def test_reject_unqualified_reference_instead_of_falling_back_to_nif(self):
        for case in [dict(child=RF11), dict(parent=-1), dict(count=2), dict(scale=0), dict(x=float("nan"))]:
            with self.subTest(case=case), self.assertRaises(ValueError):
                finger_reference(self.fixture(**case), self.cfg)


class MotionTests(unittest.TestCase):
    def test_motion_summary_only_includes_palms_paired_to_a_qualified_pass(self):
        sample = dict(vsInputGap=3, measured=2.999, bound=-1, rotationOnly=-.5, translationOnly=3.2)
        rows = [dict(actor=actor, hands={"right": dict(sample)}, lighting=dict(qualified=False))
                for actor in (0x900, 0x901)]
        motion = SimpleNamespace(original=True, rows=rows)
        self.assertIsNone(HandMotion.report(motion)["lightingComparison"])
        rows[0]["lighting"]["qualified"] = True
        rows[1]["hands"]["right"]["vsInputGap"] = 200
        report = HandMotion.report(motion)
        self.assertFalse(report["pixelVisibilityProven"])
        summary = report["lightingComparison"]
        self.assertEqual((summary["palms"], summary["maxGapGU"]), (1, 3))
        self.assertAlmostEqual(summary["maxCpuVsInputGU"], .001)
        self.assertAlmostEqual(summary["medianErrorGU"]["translationOnly"], .2)

    def test_setup_uses_independent_body_scales_and_distinguishes_nif_from_hkx(self):
        bodies = {i: dict(node=node, shape=dict(localScaling=[scale]*3))
                  for i, node, scale in [(3, RF11, .5), (7, RF12, 2.)]}
        joint = dict(a=dict(bodyIndex=3), b=dict(bodyIndex=7), frameOffsetA=frame(2), frameOffsetB=frame(6))
        def pose(x, node):
            m = np.eye(4)
            m[0, 3] = x
            return dict(body=node, matrix=m.tolist())
        reference = dict(setup_node_joint_frames=dict(a=pose(4, RF11), b=pose(3, RF12)),
                         rest_node_joint_frames=dict(a=pose(5, RF11), b=pose(3, RF12)))
        self.assertEqual(setup_error(joint, bodies, reference),
                         dict(setupGU=0, rotationDegrees=0, nifOnlyGU=.5))
        for bad in (frame(2.01), frame(float("nan")), dict(frame(2), rotation=np.diag([1, 1, -1])),
                    dict(frame(2), rotation=np.diag([-1, -1, 1]))):
            with self.assertRaises(ValueError):
                setup_error(dict(joint, frameOffsetA=bad), bodies, reference)
        for bad in ([1, 2, 1], [-1]*3, [0]*3):
            bodies[7]["shape"]["localScaling"] = bad
            with self.assertRaises(ValueError):
                setup_error(joint, bodies, reference)

    def test_hand_shift_is_distinct_from_spin_and_child_scale(self):
        body = dict(nodeWorld=dict(frame(), scale=.5), bodyWorld=frame(5),
                    shape=dict(localA=[0, 0, 0], localB=[2, 0, 0], radiusGameUnits=1,
                               a=[5, 0, 0], b=[5, 2, 0]))
        out = hand_gaps(np.array([[2., 0., 0.]]), body, np.eye(4), 2.)
        self.assertEqual(out, dict(bound=-1., translationOnly=2., rotationOnly=1., measured=2., originDelta=5.))

    def test_triangle_order_is_irrelevant_but_winding_matters(self):
        expected = topology([(0, 1, 2), (2, 1, 3)])
        self.assertEqual(expected, topology([(1, 3, 2), (2, 0, 1)]))
        self.assertNotEqual(expected, topology([(0, 2, 1), (2, 1, 3)]))

    def test_sample_requires_consistent_packed_weights_and_indices(self):
        row = dict(cpuPosition=[1, 2, 3], index=0, weights=[1., 0., 0., 0.],
                   halfBits=[15360, 0, 0, 0], boneIndices=[0, 0, 0, 0])
        g = dict(matches=[dict(skinned=True, dynamic=False, vertexCount=3, triangleCount=1)],
                 topologyStatus="available", stream=dict(indexSpace="runtime_global"),
                 topology=dict(triangleCount=1, directFNV64="a", mappedFNV64="a"),
                 partitions=[dict(vertices=3, triangles=1, boneMap=[0], selectedLocalRows=[0])],
                 vertexStatus="available", vertexSamples=1, vertices=[row])
        args = [0], np.array([[1, 2, 3]]*3), np.ones((3, 1)), "a"
        check_stream(g, *args)
        for change in (dict(weights=[0]*4), dict(halfBits=[15360+65536, 0, 0, 0]),
                       dict(cpuPosition=[1, 2, 4]), dict(boneIndices=[1, 0, 0, 0])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_stream(dict(g, vertices=[dict(row, **change)]), *args)

    def test_partial_snapshot_uses_only_pure_palm_vertices(self):
        names = ["hand", "finger"]
        mesh = SimpleNamespace(verts=np.array([[2., 0., 0.], [3., 0., 0.]]),
                               skin_to_bone={n: np.eye(4) for n in names})
        fixture = SimpleNamespace(shape=mesh, names=names, palms={"hand": [0]})
        m = np.eye(4)
        m[0, 3] = 5.
        hand = dict(index=0, name="hand", world=frame(5), nodeWorldMatches=True, skinToBone=frame(),
                    skinToWorldRows=m[:3].ravel().tolist())
        absent = dict(index=1, name=None, world=None, skinToWorldRows=None, skinToBone=frame())
        g = dict(boneCount=2, transformCount=1, skinStatus="partial", bones=[hand, absent], missingBoneNodes=[1],
                 missingBoneWorldTransforms=[], vertices=[dict(index=0, predictedWorld=[7, 0, 0]),
                                                         dict(index=1, predictedWorld=None)])
        palette, vertices, count, error = HandMotion.replay(fixture, g)
        self.assertEqual((list(palette), count, error), (["hand"], 1, 0))
        self.assertTrue(np.isnan(vertices[1]).all())
        for change in (dict(transformCount=2), dict(skinStatus="available"), dict(missingBoneNodes=[]),
                       dict(bones=[hand, dict(absent, world=frame())]),
                       dict(bones=[dict(hand, skinToWorldRows=np.eye(4)[:3].ravel()), absent])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                HandMotion.replay(fixture, dict(g, **change))

    def test_pass_requires_same_lighting_ticket_mesh_frame_buffer_and_phase(self):
        mesh = dict(name="hand", path="0.4", triangleCount=2, vertexCount=4)
        pose = dict(matches=[mesh], window=dict(frameBefore=30, frameAfter=30, endNs=5),
                    sameFrameHavok=True, stream=dict(stride=32), bones=[{}])
        read = dict(matches=[mesh], window=dict(startNs=12))
        arm = dict(armedId=8, armedFrame=30)
        event = dict(id=8, armedFrame=30, armedNs=6, startNs=7, endNs=11, clock="steady_clock",
                     status="pass_observed", stage="end_of_lighting_pass", frameBefore=30, frameAfter=30,
                     source="BSLightingShader.SetupGeometry..RestoreGeometry", pipelineActivity=True,
                     sameFrameHavok=True, paletteMatchesCache=True, sameFrameAsArm=True,
                     ia=dict(stride=32, vertexMatch=True, indexMatch=True, topology=4, indexOffset=0, vertexOffset=0),
                     view="mono", stereoEnabled=False,
                     stats=dict(status="available", vsInvocations=4, iaVertices=6, iaPrimitives=2),
                     palette=dict(source="VSGetConstantBuffers1", slot=10, length16=3, offset16=0, bufferBytes=48,
                                  status="available", rawFloat12=[np.eye(4)[:3].ravel().tolist()], cacheFrame=30))
        self.assertEqual(pass_palette(event, arm, pose, read).shape, (1, 3, 4))
        for key in ("pipelineActivity", "sameFrameHavok", "paletteMatchesCache"):
            self.assertIsNone(pass_palette(dict(event, **{key: False}), arm, pose, read))
        for change in (dict(id=7), dict(frameBefore=29), dict(frameAfter=31), dict(endNs=13),
                       dict(stage="end_of_utility_pass"), dict(palette=dict(event["palette"], slot=9)),
                       dict(palette=dict(event["palette"], offset16=1)), dict(ia=dict(event["ia"], indexMatch=False)),
                       dict(stats=dict(event["stats"], iaPrimitives=1)), dict(view="stereo", stereoEnabled=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pass_palette(dict(event, **change), arm, pose, read)
        with self.assertRaises(ValueError):
            pass_palette(event, arm, pose, dict(read, matches=[dict(mesh, path="0.5")]))

    def test_fsmp_scales_lengths_and_mass_but_keeps_angles(self):
        source = (GAME / "fixtures/hand-physics/MBHand.xml").read_bytes()
        self.assertEqual(FingerSettings.from_xml(source), FingerSettings())
        edited = source.replace(b'linearUpperLimit x="0.28"', b'linearUpperLimit x="0.19"')
        ref = FingerSettings.from_xml(edited)
        actor = dict(form=20, runtimeHandle=44)
        a, b = [dict(actor=20, runtimeHandle=44, perspective="third-person", bodyIndex=i, node=n)
                for i, n in enumerate((RF11, RF12))]
        body = dict(b, shape=dict(kind="sphere", radius=1.96, localScaling=[2]*3),
                    mass=.44, pre=frame(), post=frame(3), inverseLocalInertia=[.3125]*3,
                    linearDamping=.45, angularDamping=.45)
        joint = dict(a=a, b=b, enabled=True, lower=[-.56]*3+[-.12]*3, upper=[.38, .56, .56]+[.12]*3,
                     springEnabled=[True]*6, stiffness=[8]*3+[16]*3, damping=[.45]*6)
        reading = dict(bodyCount=2, bodies=[a, body], constraints=[joint])
        self.assertEqual(inspect_constraint(reading, actor, ref), (1.96, .44, 3., None))
        with self.assertRaises(ValueError):
            inspect_constraint(reading, actor)
        for offset, value in [(0, .56), (1, .38), (3, .24)]:
            invalid = copy.deepcopy(reading)
            invalid["constraints"][0]["upper"][offset] = value
            with self.assertRaises(ValueError):
                inspect_constraint(invalid, actor, ref)
        for change in (dict(springEnabled=[True]*5+[False]), dict(stiffness=[8]*6), dict(damping=[.9]*6)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                inspect_constraint(dict(reading, constraints=[dict(joint, **change)]), actor, ref)
        for change in (dict(inverseLocalInertia=[1.25]*3), dict(angularDamping=.9), dict(linearDamping=.9)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                inspect_constraint(dict(reading, bodies=[a, dict(body, **change)]), actor, ref)

    def test_post_step_uses_measured_offsets_and_ignores_undated_cache(self):
        a = dict(frame(10), rotation=[[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        bodies = {3: dict(post=a), 7: dict(post=frame(12))}
        joint = dict(a=dict(bodyIndex=3), b=dict(bodyIndex=7), type=12,
                     frameSource="hdtSMP64.PostStep.btGeneric6DofSpring2Constraint",
                     frameOffsetA=frame(4), frameOffsetB=frame(1), linearLimited=[True]*3,
                     lower=[-2, -1, -2], upper=[1, 1, 1],
                     solverCache=dict(relativePivotPosition=[0, 0, 0], calculationStep=None))
        self.assertEqual(post_centres(joint, bodies),
                         dict(centreDistanceGU=5, outerRadiusGU=3, radialExcessGU=2,
                              displacementInAGU=[-4, -3, 0], axisExcessGU=[2, 2, 0]))
        for change in (dict(frameSource="pre"), dict(linearLimited=[True, False, True]),
                       dict(frameOffsetA=frame(float("nan"))), dict(type=6)):
            with self.assertRaises(ValueError):
                post_centres(dict(joint, **change), bodies)

    def test_inside_bounding_sphere_can_still_exceed_a_limit(self):
        bodies = {1: dict(post=frame()), 2: dict(post=frame(2))}
        turn = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
        joint = dict(a=dict(bodyIndex=1), b=dict(bodyIndex=2), type=12,
                     frameSource="hdtSMP64.PostStep.btGeneric6DofSpring2Constraint",
                     frameOffsetA=dict(frame(), rotation=turn), frameOffsetB=frame(),
                     lower=[-5, -1, 0], upper=[5, 4, 0], linearLimited=[True]*3)
        result = post_centres(joint, bodies)
        self.assertLess(result["radialExcessGU"], 0)
        self.assertEqual(result["displacementInAGU"], [0, -2, 0])
        self.assertEqual(result["axisExcessGU"], [0, 1, 0])
        for bad in (np.diag([-1, 1, 1]), np.zeros((3, 3)), np.eye(3)*2, [[float("nan")]*3]*3):
            with self.subTest(rotation=bad), self.assertRaises(ValueError):
                post_centres(dict(joint, frameOffsetA=dict(frame(), rotation=bad)), bodies)
        with self.assertRaises(ValueError):
            post_centres(dict(joint, upper=[float("inf"), 4, 0]), bodies)


class MotionScenario(unittest.TestCase):
    def test_vr_actors_and_position_checks_swap_together(self):
        def positions(swap):
            steps = plan("vr", geometry_pass=True, swap=swap)["steps"]
            self.assertEqual(len(steps), 52)
            moves = [s["args"] for s in steps if s["args"].get("function") == "MoveTo"]
            self.assertEqual([m["self"]["form"] for m in moves], ["0x0B000900", "0x0B000901"])
            checks = next(s["assert"] for s in steps if s["name"] == "Both hand rigs loaded")
            result = []
            for i, move in enumerate(moves):
                offset = move["args"][1:4]
                result.append(offset)
                for j, base in enumerate((5578.38, -17423.75, 4506.60)):
                    self.assertIs(type(offset[j]), float)
                    limits = [a for a in checks if a["path"] == f"refs.{i}.position.{j}"]
                    self.assertEqual(len(limits), 2)
                    self.assertAlmostEqual(limits[0]["min"], base + offset[j] - 70)
                    self.assertAlmostEqual(limits[1]["max"], base + offset[j] + 70)
            return result

        self.assertEqual(positions(True), [[115., 10., 0.], [-12., -140., 0.]])
        self.assertEqual(positions(True), positions(False)[::-1])
        with self.assertRaises(ValueError):
            plan("se", geometry_pass=True, swap=True)

    def test_pass_selection_is_complete_and_scoped_to_the_fixture(self):
        for edition, count in (("se", 48), ("vr", 52)):
            steps = plan(edition, geometry_pass=True)["steps"]
            self.assertEqual(len(steps), count)
            self.assertEqual(sum(s["name"].startswith("Pass ") for s in steps), 8)
            calls = [s["args"] for s in steps if s["tool"] == "test-extension"]
            self.assertEqual(len(calls), 21)
            for call in calls:
                self.assertEqual((call["extension"], call["version"]), ("autotest.geometry-pass", "1.0.3"))
                request = call["request"]
                selection = request["selection"]
                if request["targetFormId"] == 20:
                    self.assertEqual(selection, {"includeHavok": True})
                    continue
                self.assertTrue(selection["topology"] and selection["includeHavok"])
                self.assertEqual(selection["contains"], "(00000D6C)")
                self.assertEqual(len(set(selection["indices"])), 104)
                self.assertEqual(len(set(selection["nodes"])), 18)
