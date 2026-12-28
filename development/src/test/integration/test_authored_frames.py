"""Independent model/driver/capsule frames, through the real Python and browser facades."""
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from collections import defaultdict
from unittest.mock import patch

import numpy as np

import common
from game.engines import axis_angle, cbpc, cbpc_coverage, cbpc_probe_window, pose_window
from morphbench.colliders import ColliderSet
from morphbench.common.frames import node_matrix
from morphbench.physics.workspace import PhysicsWorkspace
from morphbench.model import Bone, MeshRestNode, _skin_palette
from presenters.physics_document import parse_document
from presenters.web import WebPage
from test_colliders import body, cap, rig, shift
from test_workspace_integration import run_browser
from test_physics_workspace import XML


class CBPCWindowTests(unittest.TestCase):
    event = dict(senderForm=20, sequence=1, observedNs=12, callbackFrame=43,
                 stringArg="NPC L Finger12 [LF12]", numberArg=0.25, name="CBPCPlayerCollisionWithMaleEvent")

    @staticmethod
    def sample(end, *events):
        status = "armed" if end == 10 else "observed" if events else "no_matching_events"
        return dict(actor={"form": 20}, sample=dict(clock="steady_clock", producerMonotonicNs=end + 1),
                    cbpc=dict(status=status, moduleLoaded=True, sinkReady=True, dropped=0, unattributed=0,
                              contentionDropsSinceLoad=0, windowStartNs=10, windowEndNs=end,
                              sequence=len(events), count=len(events), events=list(events)))

    def test_single_overlap_with_and_without_a_node_delivery(self):
        fixture = common.HERE / "game/fixtures/cbpc-windows.json"
        windows = json.loads(fixture.read_bytes())["windows"]
        for key, overlap, delivery in (("t20/probe17", 23144618336, []), ("t18/probe3", 22585283269, [22585018914])):
            with self.subTest(probe=key), tempfile.TemporaryDirectory() as folder:
                row = windows[key]
                node = row["node"]
                gaps = []
                for stamp, receiver, token, *ends, radius in row["samples"]:
                    self.assertLess(stamp, receiver)
                    shape = cap(node, row["slot"], ends[:3], ends[3:], radius)
                    gap = float(shape.distance_to([[0, 0, 0]])[0]) - row["wandRadiusGU"]
                    gaps.append((stamp, gap))
                result = cbpc_probe_window(gaps, row["callbacks"], actor=row["actor"], node=node,
                                           event_name=row["eventName"])
                self.assertEqual(result, dict(overlapSampleUs=[overlap], deliveryUs=delivery))
                if key == "t20/probe17":
                    np.testing.assert_allclose([gaps[i][1] for i in (0, -2, -1)],
                                               [-5.116805, 18.794513, 14.258361], atol=5e-6)
                # Link the observations to a resolved preview of the actual overlapping capsule.
                _, _, _, x, y, z, u, v, w, r = next(s for s in row["samples"] if s[0] == overlap)
                bench = common.MorphBench(common.config(folder))
                bench.attach(common.model(common.grid("body", 2, 2)), rig=rig(matrices={node: shift()}))
                bench.physics_replace(parse_document("cbpc", f"[{node}]\n{x},{y},{z},{r} & {u},{v},{w},{r}\n"))
                trace = Path(folder) / "probe.json"
                trace.write_text(json.dumps(dict(row, **result)), encoding="utf-8")
                report = bench.physics_evidence(runtime_evidence=trace, runtime_stage="mixed", runtime_animation="running")
                self.assertEqual(report["offlineChecks"]["cbpcSpatialFit"], "authored_rest_preview")
                self.assertEqual(report["runtimeChecks"]["handContact"], "unverified")
                self.assertEqual(report["runtimeChecks"]["cbpcEventPoseAlignment"], "unverified")

    def test_held_wand_keeps_planned_gap_slot_samples_and_node_deliveries_separate(self):
        trace = json.loads((common.HERE / "game/fixtures/cbpc-held.json").read_bytes())
        late = trace["probes"]["t24/probe6"]
        self.assertEqual(late["nodeCallbackUs"][0] - late["sampleUs"][-1], 235268)
        # One node can cover several slots. Only their sampled gaps are slot-specific.
        for key, slot, overlaps, count in (("t24/probe4", 38, slice(0), 1),
                                            ("t24/probe4", 43, slice(1), 1),
                                            ("t24/probe6", 20, slice(-1, None), 0),
                                            ("t27/probe1", 38, slice(4, -1), 11)):
            with self.subTest(probe=key, slot=slot):
                row = trace["probes"][key]
                times = row["sampleUs"]
                self.assertLess(row["aimUs"], times[0])
                self.assertLess(row["predictedGapGU"], 0)
                actor, node, name = row["actor"], row["node"], trace["eventName"]
                callbacks = [(t, actor, name, node) for t in row["nodeCallbackUs"]]
                samples = zip(times, row["gapGU"][str(slot)], strict=True)
                result = cbpc_probe_window(samples, callbacks, actor=actor, node=node, event_name=name)
                self.assertEqual(result["overlapSampleUs"], times[overlaps])
                self.assertEqual(result["deliveryUs"], row["nodeCallbackUs"][:count])
                self.assertEqual(len(result["deliveryUs"]), count)

    def test_probe_deliveries_belong_to_one_window_and_one_receiver(self):
        target = dict(actor=42, node="Hand", event_name="Collision")
        events = [(10, 42, "Collision", "Hand"), (11, 43, "Collision", "Hand"),
                  (12, 42, "Other", "Hand"), (13, 42, "Collision", "Arm"),
                  (20, 42, "Collision", "Hand"), (21, 42, "Collision", "Hand")]
        result = cbpc_probe_window([(10, 1.), (20, 2.)], events, **target)
        self.assertEqual(result, dict(overlapSampleUs=[], deliveryUs=[20]))
        for samples in ([], [(20, 1.), (10, 0.)], [(10, 1.), (10, 0.)], [(10, np.nan)]):
            with self.subTest(samples=samples), self.assertRaises(ValueError):
                cbpc_probe_window(samples, events, **target)

    def test_custom_cbpc_target_preserves_actor_and_exact_node_checks(self):
        event = dict(self.event, senderForm=0x0D000901, stringArg="CLAWContactPelvisReceiver")
        reads = [self.sample(10), self.sample(20, event), self.sample(30, event)]
        for row in reads:
            row["actor"] = {"form": event["senderForm"]}
        target = dict(actor=event["senderForm"], nodes={event["stringArg"], "CLAWContactSpineReceiver"})
        self.assertEqual(cbpc(reads, **target)["events"], 1)
        for options in ({}, dict(target, nodes={"Pelvis"}), dict(target, nodes=event["stringArg"])):
            with self.assertRaises(ValueError):
                cbpc(reads, **options)
        reads[0]["actor"] = {"form": 20}
        with self.assertRaises(ValueError):
            cbpc(reads, **target)

    def test_cumulative_delivery_times_survive_later_silence(self):
        first = self.event
        second = dict(first, sequence=2, observedNs=18)
        result = cbpc([self.sample(10), self.sample(20, first, second), self.sample(40, first, second)])
        self.assertEqual((result["events"], result["frames"]), (2, 1))
        self.assertEqual(result["scope"], "callback_delivery")
        self.assertEqual((result["firstDeliveryNs"], result["lastDeliveryNs"]), (12, 18))
        self.assertEqual((result["windowStartNs"], result["windowEndNs"]), (10, 40))
        empty = cbpc([self.sample(10), self.sample(20), self.sample(40)])
        self.assertIsNone(empty["firstDeliveryNs"])
        self.assertIsNone(empty["lastDeliveryNs"])

    def test_reject_mixed_clocks_gaps_and_disappearing_callbacks(self):
        event = self.event
        for field, change in (("sample", {"clock": "other"}), ("sample", {"producerMonotonicNs": 29}),
                              ("cbpc", {"sequence": 2}), ("cbpc", {"status": "no_matching_events"}),
                              ("cbpc", {"events": [], "count": 0, "sequence": 0, "status": "no_matching_events"}),
                              ("cbpc", {"events": [dict(event, observedNs=14)]})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                last = self.sample(30, event)
                last[field].update(change)
                cbpc([self.sample(10), self.sample(20, event), last])

    def test_window_starts_empty_and_bounds_each_delivery_at_first_read(self):
        for change in (dict(windowEndNs=11), dict(events=[self.event], count=1, sequence=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                initial = self.sample(10)
                initial["cbpc"].update(change)
                cbpc([initial, self.sample(20, self.event), self.sample(30, self.event)])
        for change in (dict(observedNs=9), dict(observedNs=21), dict(observedNs=12.5),
                       dict(callbackFrame=None), dict(sequence=2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                event = dict(self.event, **change)
                cbpc([self.sample(10), self.sample(20, event), self.sample(30, event)])


class CBPCGeometryTests(unittest.TestCase):
    # Translation and scale are already baked into the receiver rows.
    frame = [[0, -2, 0, 5], [2.0001, 0, 0, 6], [0, 0, 2, 7]]
    capsule = [1, 0, 0, 1, 0, 2, 3]

    def test_werewolf_vr_poses_distinguish_missed_and_intersected_capsules(self):
        cases = json.loads((common.HERE / "game/fixtures/creatures.json").read_bytes())["cbpc"]["placements"]
        self.assertEqual(len(cases), 6)
        for case in cases:
            with self.subTest(run=case["run"], slot=case["slot"]):
                node, local = case["node"], case["local"]
                points = [case["centre"]]

                def endpoint(i):
                    return ",".join(str(x) for x in [*local[i:i+3], local[6]])

                text = f"[AffectedNodes]\n{node}\n[{node}]\n{endpoint(0)} & {endpoint(3)}\n"
                editor = PhysicsWorkspace(parse_document("cbpc", text))
                receiver = np.vstack([case["matrix"], [0., 0., 0., 1.]])
                row, = editor.envelopes({node: receiver.tolist()}, weight=100.)["records"]
                self.assertEqual(row["status"], "resolved")
                a, b = row["world_endpoints"]
                self.assertEqual(a[3], b[3])
                world = [*a[:3], *b[:3], a[3]]
                from_editor = cbpc_coverage(points, world, np.eye(4)[:3], world_scale=1.)
                measured = cbpc_coverage(points, local, case["matrix"], world_scale=case["scale"])
                for value in (measured, from_editor):
                    gap = value["worldMaxGap"] - case["wandRadius"]
                    self.assertAlmostEqual(gap, case["minGapGU"], delta=.00005)

    def test_separate_runtime_scale_and_already_scaled_endpoints(self):
        points = [[5, 8.0001, 7], [11, 8.0001, 9], [5, 8.0001, 17]]
        local = cbpc_coverage(points, self.capsule, self.frame)
        self.assertAlmostEqual(local["localMaxGap"], 0)
        self.assertEqual(local["scaleSource"], "unavailable")
        self.assertIsNone(local["worldRadius"])
        self.assertIsNone(local["worldMaxGap"])
        world = cbpc_coverage(points, self.capsule, self.frame, world_scale=np.float32(2))
        self.assertEqual(world["worldRadius"], 6)
        self.assertEqual(world["scaleSource"], "node.world.scale")
        self.assertAlmostEqual(world["worldMaxGap"], 0)
        sphere = cbpc_coverage([[5, 8.0001, 14]], [1, 0, 0, 1, 0, 0, 3], self.frame, world_scale=2.)
        self.assertAlmostEqual(sphere["worldMaxGap"], 1.)
        self.assertAlmostEqual(sphere["localMaxGap"], .5)

    def test_invalid_measurements_cannot_claim_coverage(self):
        for scale in (0., -1., np.nan, np.inf, True):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                cbpc_coverage([[0, 0, 0]], self.capsule, self.frame, world_scale=scale)
        for points, frame in (([], self.frame), ([[0, 0, 0]], np.zeros((3, 4))), ([[0, np.nan, 0]], self.frame)):
            with self.assertRaises(ValueError):
                cbpc_coverage(points, self.capsule, frame)


class HavokWindowTests(unittest.TestCase):
    def test_only_report_state_for_one_frame_and_an_unbroken_window(self):
        window = dict(source="ActorState::GetKnockState", clock="steady_clock", startNs=10, endNs=20,
                      frameBefore=42, frameAfter=42, knockStateBefore=0, knockStateAfter=0,
                      knockStateStable=True, frameStable=True, traversalComplete=True, consistent=True, knockState=0)
        row = dict(producerFrame=42, bodies=[{}], truncated=False, poseWindow=window, providerVersion="1.1.0",
                   sample={"producerMonotonicNs": 21})
        self.assertEqual(pose_window(row), 0)
        self.assertIsNone(pose_window(dict(row, producerFrame=43)))
        self.assertIsNone(pose_window({"providerVersion": "1.0.0"}))
        with self.assertRaises(ValueError):
            pose_window(dict(row, sample={"producerMonotonicNs": 19}))
        for change in (dict(frameAfter=43, frameStable=False), dict(knockStateAfter=6, knockStateStable=False),
                       dict(startNs=20), dict(frameBefore=None, frameAfter=None, frameStable=False)):
            with self.subTest(change=change):
                split = dict(window, **change, consistent=False, knockState=None)
                self.assertIsNone(pose_window(dict(row, poseWindow=split)))
                with self.assertRaises(ValueError):
                    pose_window(dict(row, poseWindow=dict(split, consistent=True, knockState=0)))

    def test_actor_pose_comparison_ignores_a_global_shift(self):
        centre = {"nodeWorld": {"translation": [10, 10, 10]}, "bodyWorld": {"translation": [0, 0, 0]}}
        head = {"nodeWorld": {"translation": [10, 10, 12]}, "bodyWorld": {"translation": [0, 0, 1]}}
        bones = {"NPC COM [COM ]": centre, "NPC Head [Head]": head}
        self.assertAlmostEqual(axis_angle(bones), 0)
        head["bodyWorld"]["translation"] = [0, 1, 0]
        self.assertAlmostEqual(axis_angle(bones), 90)
        head["bodyWorld"]["translation"] = [0, 0, 0]
        with self.assertRaises(ValueError):
            axis_angle(bones)


class AuthoredFrameTests(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.bench = common.bench(self.folder, common.model(common.grid("body", 2, 2)))
        model = self.bench.model
        model.source_sha256 = "e" * 64
        model.fsmp_bindings = ("SKSE/Plugins/Physics.xml",)
        model.scene_root = 0
        model.shape("body").block = 3
        self.root = shift(dx=40)
        self.turn = np.array([[0, -2, 0, 10], [2, 0, 0, 20], [0, 0, 2, 30], [0, 0, 0, 1]])
        child = shift(dy=2)
        self.frame = self.root @ self.turn @ child
        model.rest_nodes = {
            0: MeshRestNode("Root", (), self.root, self.root),
            1: MeshRestNode("Mount", (0,), self.turn, self.root @ self.turn),
            2: MeshRestNode("Anchor", (1,), child, self.frame),
            3: MeshRestNode("body", (2,), shift(), self.frame),
        }
        self.bench.rig = rig(matrices={"Tip": shift(dz=5)})

    def browser(self, code):
        addon = common.script("addon_session.js").read_text(encoding="utf8")
        return run_browser(self, self.folder, WebPage(self.bench).payload(), addon +
                           "\nconst bench=new BenchMirror(DATA);\n" + code)

    def test_raw_vertices_skip_global_to_skin_even_when_bind_origin_is_offset(self):
        name = "Clavicle"
        bone = Bone(name, dict.fromkeys(range(4), 1.), node_name=name, wrapper_labels=(name,))
        bind = SimpleNamespace(translation=[0., -1., 0.], rotation=np.eye(3), scale=1.)
        raw = SimpleNamespace(global_to_skin=SimpleNamespace(translation=[0., -.28, 0.],
                              rotation=np.eye(3), scale=1.), get_shape_skin_to_bone=lambda key: bind)
        mesh = common.grid("skin", 2, 2, bones={name: bone})
        mesh.skin_to_bone = _skin_palette(raw, {1: bone})
        self.bench = common.bench(self.folder, common.model(mesh))
        self.bench.rig = rig(matrices={name: shift(dy=3)})
        self.bench.workspace_mode("physics")
        expected = mesh.verts + [0, 2, 0]
        np.testing.assert_allclose(self.bench.display_vertices("skin"), expected)
        self.assertEqual(self.browser("console.log(JSON.stringify(Array.from(bench.display_vertices('skin'))));"),
                         expected.ravel().tolist())

    def test_blend_skin_in_skeleton_space_after_morphs_never_in_body_space(self):
        mesh = common.grid("skin", 2, 2, bones={
            "A": common.bone("A", [0, 1, 3], .25),
            "B": common.bone("B", [0, 2, 3], .75)})
        mesh.skin_to_bone = {"A": shift(dx=-1), "B": shift()}
        morphs = common.morph_set(common.morph("Reach", "skin", [0], [1, 0, 0]))
        b = self.bench = common.bench(self.folder, common.model(mesh), morphs)
        # A maps (x,y,z) to (10-y,x-1,z). B translates four units along Y.
        a = np.array([[0., -1., 0., 10.], [1., 0., 0., 0.], [0., 0., 1., 0.], [0., 0., 0., 1.]])
        b.rig = rig(body("A", cap("A")), matrices={"A": a, "B": shift(dy=4)})
        b.rig.body_matrices["A"] = shift(dx=99)
        raw = b.deformed("skin").copy()
        b.workspace_mode("physics")
        expected = [[2.5, 2.75, 0], [10, 0, 0], [0, 5, 0], [3, 3.75, 0]]
        np.testing.assert_allclose(b.display_vertices("skin"), expected)
        np.testing.assert_allclose(b.skin_points("A", 0), [expected[1]])
        b.set_slider("Reach", 1)
        changed = [[3.25, 3, 0], *expected[1:]]
        np.testing.assert_allclose(b.skin_vertices("skin"), changed)
        self.assertEqual(b.deformed("skin")[0].tolist(), [1, 0, 0])
        b.reset_sliders()
        np.testing.assert_array_equal(b.deformed("skin"), raw)
        self.assertEqual(self.browser("""
const display=()=>Array.from(bench.display_vertices('skin'));
const result=[display()];
bench.set_slider('Reach',1); result.push(display());
bench.reset_sliders(); result.push(display());
bench.workspace_mode('morphs'); result.push(display());
console.log(JSON.stringify(result));
"""), [np.ravel(v).tolist() for v in [expected, changed, expected, raw]])

    def test_vrik_skin_retains_the_measured_basis_without_relaxing_rigid_frames(self):
        # Player 0x14, t16, token 1, body/NPC L Clavicle [RClv]. The measured
        # basis is close to a uniform scale but replacing it changes the vertices.
        frame = np.array([
            [0.3261070403494557, 0.37725075676041797, 0.7492163817295392, -5.267578125],
            [-0.7301330015359184, -0.26803305929149346, 0.45274817936292777, 23.701171875],
            [0.41293701031639785, -0.7718861435019662, 0.20898252619021385, 103.35400390625],
            [0, 0, 0, 1]])
        original = frame.copy()
        mesh = common.grid("skin", 2, 2, bones={"A": common.bone("A", range(4))})
        mesh.skin_to_bone = {"A": shift(dy=-8)}
        self.bench = common.bench(self.folder, common.model(mesh))
        self.bench.rig = rig(matrices={"A": frame})
        self.bench.workspace_mode("physics")
        expected = frame[:3].copy()
        expected[:, 3] -= 8 * frame[:3, 1]
        pose = mesh.pose_map(self.bench.rig.matrices)
        self.assertIsNotNone(pose)
        np.testing.assert_array_equal(pose, np.repeat(expected[None], 4, axis=0).astype(np.float32))
        vertices = mesh.verts @ expected[:, :3].T + expected[:, 3]
        np.testing.assert_allclose(self.bench.display_vertices("skin"), vertices, atol=1e-5, rtol=0)
        shown = self.browser("console.log(JSON.stringify(Array.from(bench.display_vertices('skin'))));")
        np.testing.assert_allclose(shown, vertices.ravel(), atol=1e-5, rtol=0)
        np.testing.assert_array_equal(frame, original)
        self.assertIsNone(node_matrix(frame.tolist()))
        self.assertIsNone(self.bench.rig.projection_frame("A"))
        with self.assertRaises(ValueError):
            cap("A").transformed(frame)

    def test_skin_drift_bound_is_relative_and_does_not_apply_to_bind_or_body_frames(self):
        mesh = common.grid("skin", 2, 2, bones={"A": common.bone("A", range(4))})
        mesh.skin_to_bone = {"A": shift()}
        for scale in (0.1, 1., 10.):
            for spread, valid in ((0.00019, True), (0.00021, False)):
                frame = np.diag([scale, scale * (1 + spread), scale, 1.])
                with self.subTest(scale=scale, spread=spread):
                    self.assertEqual(mesh.pose_map({"A": frame}) is not None, valid)
        for source in ("body", "havok", "ragdoll"):
            self.assertIsNone(mesh.pose_map({"A": {"source": source, "matrix": shift().tolist()}}))
        skeleton = rig(matrices={"A": shift()})
        skeleton.body_matrices["A"] = shift(dx=10)
        self.assertIsNone(mesh.pose_map(skeleton.body_matrices))
        self.assertIsNone(mesh.pose_map(skeleton.body_matrices.copy()))
        missing = defaultdict(shift)
        self.assertIsNone(mesh.pose_map(missing))
        self.assertFalse(missing)
        mesh.skin_to_bone["A"] = np.diag([1., 1.0001, 1., 1.])
        self.assertIsNone(mesh.pose_map({"A": shift()}))

    def test_reused_pose_mapping_cannot_hide_missing_or_mutated_bones(self):
        mesh = common.grid("skin", 2, 2, bones={"A": common.bone("A", [0, 1]),
                                                "B": common.bone("B", [2, 3])})
        mesh.skin_to_bone = {"A": shift(), "B": shift()}
        nodes = {"A": shift(), "B": shift(dz=1)}
        first = mesh.pose_map(nodes)
        nodes["B"][2, 3] = 2
        self.assertEqual(mesh.pose_map(nodes)[2, 2, 3], 2)
        self.assertEqual(first[2, 2, 3], 1)
        nodes["B"][0, 0] = np.nan
        self.assertIsNone(mesh.pose_map(nodes))
        nodes["B"] = shift(dz=3)
        self.assertEqual(mesh.pose_map(nodes)[2, 2, 3], 3)
        mesh.skin_to_bone["B"][0, 0] = 0
        self.assertIsNone(mesh.pose_map(nodes))
        del mesh.skin_to_bone["B"]
        self.assertIsNone(mesh.pose_map(nodes))
        mesh.skin_to_bone["B"] = shift()
        del nodes["B"]
        self.assertIsNone(mesh.pose_map(nodes))
        self.assertIs(mesh.posed(mesh.verts, nodes), mesh.verts)

    def test_cached_vertices_follow_the_source_and_pose_and_never_leak_edits(self):
        mesh = common.grid("skin", 2, 2, bones={"A": common.bone("A", range(4))})
        mesh.skin_to_bone = {"A": shift()}
        nodes = {"A": shift(dx=1)}
        for _ in range(2):
            result = mesh.posed(mesh.verts, nodes)
            self.assertEqual(result[0].tolist(), [1, 0, 0])
            result[0, 0] = 99
        mesh.verts[0, 0] = 2
        self.assertEqual(mesh.posed(mesh.verts, nodes)[0].tolist(), [3, 0, 0])
        deformed = mesh.verts + 1
        mesh.posed(deformed, nodes)[0] = 99
        self.assertEqual(mesh.posed(deformed.copy(), nodes)[0].tolist(), [4, 1, 1])
        deformed[0, 1] = 5
        self.assertEqual(mesh.posed(deformed, nodes)[0].tolist(), [4, 5, 1])
        nodes["A"][0, 3] = 5
        self.assertEqual(mesh.posed(mesh.verts, nodes)[0].tolist(), [7, 0, 0])

    def test_invalid_skinning_is_all_or_nothing_and_rig_switch_is_fresh(self):
        mesh = common.grid("skin", 2, 2, bones={"A": common.bone("A", [0, 1]),
                                                "B": common.bone("B", [2, 3])})
        mesh.skin_to_bone = {"A": shift(), "B": shift()}
        for invalid in [None, shift(scale=0), shift(scale=-1), np.full((4, 4), np.nan),
                        np.eye(3), np.diag([1., 2., 1., 1.]), np.diag([1., 1., -1., 1.]),
                        np.diag([1e-70, 1e-70, 1e-70, 1.]),
                        np.diag([1., 1., 0., 1.]), np.diag([1., 1., 1., 1.01]),
                        shift(dx=np.inf), np.eye(4) + np.eye(4, k=1) * 0.01]:
            nodes = {"A": shift(dx=10)}
            if invalid is not None:
                nodes["B"] = invalid
            self.assertIsNone(mesh.pose_map(nodes))
        valid = {"A": shift(dx=10), "B": shift(dz=20)}
        original = mesh.pose_map(valid)
        self.assertIs(mesh.pose_map(valid), original)
        self.assertEqual(mesh.pose_map(dict(valid, B=shift(dz=4)))[2, 2, 3], 4)
        for weight in [-1, 0, float("inf")]:
            mesh.bones["B"].weights[3] = weight
            self.assertIsNone(mesh.pose_map(valid.copy()))

    def test_invisible_capsules_do_not_shrink_a_visible_mesh(self):
        mesh = common.grid("skin", 2, 2, bones={"A": common.bone("A", range(4))})
        b = self.bench = common.bench(self.folder, common.model(mesh),
                                      collidersFollowParts=True, boneMinVertices=1)
        b.rig = rig(body("A", cap("A")), body("Hidden", cap("Hidden")),
                    matrices={"A": shift(), "Hidden": shift(dx=1000)})
        b.workspace_mode("colliders")
        self.assertEqual(b.visible_collider_bones(), ["A"])
        self.assertLess(b.framing()[1], 10)
        self.assertLess(self.browser("console.log(bench.framing()[1]);"), 10)

    def test_cover_deforms_each_shape_once_and_keeps_vertex_order(self):
        b = common.bench(self.folder, common.sample_model())
        b.rig = rig(body("Hand", cap("Hand")))
        b.rig.parents = {"Finger": "Hand", "Fur": "Finger"}
        expected = np.vstack([b.skin_points(n) for n in ("Hand", "Finger", "Fur")])
        with patch.object(b, "skin_vertices", wraps=b.skin_vertices) as vertices:
            actual = b.covered_skin_points("Hand", shapes=iter(b.visible_shapes()))
        self.assertEqual(vertices.call_count, 2)
        np.testing.assert_array_equal(actual, expected)

    def test_mesh_only_driver_is_static_and_does_not_become_a_cbpc_node(self):
        self.bench.physics_replace(parse_document("fsmp", XML, source_name="Physics.xml"))
        envelopes = self.bench.physics_envelopes()
        row = envelopes["records"][0]
        self.assertNotIn("world_origin", row)
        self.assertNotIn("rest_node_joint_frames", row)
        self.assertEqual(envelopes["lines"], [])
        self.assertTrue(envelopes["mesh_lines"])
        self.assertEqual(row["mesh_guide"]["origin"], [42, 22, 36])
        self.assertEqual(row["mesh_guide"]["block"], 2)
        self.assertEqual(row["mesh_guide"]["binding"], "SKSE/Plugins/Physics.xml")
        self.assertEqual(row["mesh_guide"]["nifSha256"], "e" * 64)
        self.assertNotIn("Anchor", self.bench.slots_anchors())
        self.assertEqual(self.bench.physics_export(), XML)
        mirror = self.browser("console.log(JSON.stringify(bench.physics_envelopes()));")
        self.assertEqual(mirror["records"][0]["mesh_guide"], row["mesh_guide"])
        self.assertNotIn("world_origin", mirror["records"][0])
        self.assertEqual(mirror["lines"], [])
        self.assertEqual(len(mirror["mesh_lines"]), len(envelopes["mesh_lines"]))
        self.bench.physics_replace(parse_document("cbpc", "[Anchor]\n0,0,0,1\n"))
        self.assertEqual(self.bench.physics_envelopes()["records"][0]["status"], "unresolved_node")
        self.assertEqual(self.browser("console.log(JSON.stringify(bench.physics_envelopes().records[0].status));"),
                         "unresolved_node")

    def test_skeleton_precedence_duplicate_name_and_bad_frame(self):
        self.bench.physics_replace(parse_document("fsmp", XML, source_name="Physics.xml"))
        nodes = self.bench.model.rest_nodes
        nodes[99] = nodes[2]._replace(name="anchor")
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        del nodes[99]
        for bad in (None, shift(scale=0), np.full((4, 4), np.nan)):
            nodes[2] = nodes[2]._replace(world=bad)
            self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        nodes[2] = nodes[2]._replace(world=self.frame)
        self.bench.rig.matrices["Anchor"] = shift(dx=100)
        row = self.bench.physics_envelopes()["records"][0]
        self.assertEqual(row["world_origin"], [101, 2, 3])
        self.assertNotIn("mesh_guide", row)

    def test_wrong_mesh_and_shape_named_like_driver_cannot_supply_a_frame(self):
        other = {"id": "a" * 64, "name": "other.nif"}
        document = parse_document("fsmp", XML, source_name="Physics.xml")
        self.bench.physics_replace(dict(document, sourceMesh=other, sourceMeshSha256="e"*64))
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        self.assertNotIn("mesh_guide", self.browser("console.log(JSON.stringify(bench.physics_envelopes().records[0]));"))
        self.bench.physics_replace(parse_document("fsmp", XML.replace("Anchor", "body"), source_name="Physics.xml"))
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        self.bench.physics_replace(document)
        self.bench.model.scene_graph_issues = ("ambiguous-parent",)
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])

    def test_mesh_only_requires_one_matching_declaration_and_unchanged_bytes(self):
        model = self.bench.model
        self.bench.physics_replace(parse_document("fsmp", XML, source_name="Physics.xml"))
        for links in ((), ("other.xml",), ("a/physics.xml", "b/Physics.xml")):
            model.fsmp_bindings = links
            self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        model.fsmp_bindings = ("other.xml", r"folder\physics.xml")
        self.assertEqual(self.bench.physics_envelopes()["records"][0]["mesh_guide"]["block"], 2)
        model.source_sha256 = "f" * 64
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])
        self.assertNotIn("mesh_guide", self.browser("console.log(JSON.stringify(bench.physics_envelopes().records[0]));"))
        self.bench.physics_replace(parse_document("fsmp", XML))
        self.assertNotIn("mesh_guide", self.bench.physics_envelopes()["records"][0])

    def test_rigid_child_including_root_is_applied_to_both_arrays_once(self):
        self.bench.model.shape("body").verts[0] = [1, 2, 3]
        self.bench.attach(self.bench.model, common.morph_set(common.morph("Move", "body", [0], [(2, 0, 0)])))
        self.bench.set_sliders({"Move": .5})
        geometry = self.bench.addon_geometry("body")
        self.assertEqual(geometry["baseVertices"][:3], [42, 22, 36])
        self.assertEqual(geometry["vertices"][:3], [42, 24, 36])
        self.assertEqual(geometry["nifSha256"], "e" * 64)
        self.assertEqual(geometry["shapeBlock"], 3)
        self.assertEqual(geometry, self.browser("console.log(JSON.stringify(bench.addon_geometry('body')));"))
        np.testing.assert_array_equal(self.bench.model.shape("body").verts[0], [1, 2, 3])

    def test_skinned_shape_avoids_double_transform(self):
        shape = self.bench.model.shape("body")
        shape.has_skin = True
        geometry = self.bench.addon_geometry("body")
        self.assertNotIn("shapeToModel", geometry)
        self.assertEqual(geometry["vertices"], shape.verts.reshape(-1).tolist())
        self.assertEqual(geometry, self.browser("console.log(JSON.stringify(bench.addon_geometry('body')));"))

    def test_ambiguous_or_unresolved_rigid_child_does_not_publish_model_space(self):
        self.bench.model.duplicate_shape_names.add("body")
        with self.assertRaises(ValueError):
            self.bench.addon_geometry("body")
        self.bench.model.duplicate_shape_names.clear()
        nodes = self.bench.model.rest_nodes
        nodes[3] = nodes[3]._replace(world=None)
        with self.assertRaises(ValueError):
            self.bench.addon_geometry("body")
        self.assertEqual(self.browser("""
try {bench.addon_geometry("body");} catch(error) {console.log(JSON.stringify(error.code));}
"""), "unavailableFrame")

    def test_missing_and_degenerate_frames_leave_only_local_edits(self):
        for matrices in ({}, {"B": shift(scale=0)}, {"B": np.diag([1., 2., 1., 1.])},
                         {"B": np.full((4, 4), np.nan)}):
            with self.subTest(matrices=matrices):
                self.bench.rig = ColliderSet(Path("memory.nif"), {"B": body("B", cap())}, matrices)
                self.bench.collider_set("B", radius=3)
                self.assertEqual(self.bench.rig.world_capsules(), [])
                self.assertNotIn("B", self.bench.collider_editor_payload()["bodyMatrices"])
                self.assertEqual(self.bench.collider_local()[0]["capsules"][0]["radius"], 3)
                with self.assertRaises(ValueError):
                    self.bench.rig.clearance("B", [(1, 0, 1)])
                with self.assertRaises(ValueError):
                    self.bench.rig.fit("B", np.eye(4, 3))
                self.assertEqual(self.browser("""
bench.collider_set('B',0,{radius:4});
console.log(JSON.stringify(bench._colliderMeshes.length));
"""), 0)
        with self.assertRaises(ValueError):
            cap().transformed(shift(scale=0))
