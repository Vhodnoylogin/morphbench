"""Independent motion controls in game units, without a native game or PPB DLL."""
import hashlib
import json
import unittest
from types import SimpleNamespace

import numpy as np

import common  # noqa: F401
from morphbench.physics.havok.ppb import NODES
from morphbench.physics.havok.ppb_motion import DrivePose, motion_rule, to_world
from morphbench.physics.havok.ppb_weights import BODY, PELVIS, SOURCES, WORLD

COM, THIGH, WAIST = (NODES[k] for k in ("Com", "Thigh", "Spine0"))
PELVIS_NODE = "NPC Pelvis [Pelv]"
UP = NODES["Spine1"]
SHAPE = dict(p1=[0., 0., 0.], p2=[0., 2., 0.], radius=.5)
IDENTITY = np.eye(4)


def frame(x=0., y=0., z=0., quarter=False):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    if quarter:
        m[:2, :2] = [[0., -1.], [1., 0.]]
    return m


def fixture():
    parents = {THIGH: PELVIS_NODE, PELVIS_NODE: COM, COM: None, WAIST: COM, UP: WAIST}
    return SimpleNamespace(animation_parents=parents,
                           animation_pose={name: frame() for name in parents},
                           offset=lambda _: IDENTITY)


def project(pose, bone=THIGH, role="ThighUpperR", **options):
    return pose.project(SHAPE, bone=bone, family="human_F", role=role, **options)


class TestMotion(unittest.TestCase):
    def test_full_table_matches_reviewed_revision_in_order(self):
        data = [SOURCES, PELVIS, BODY, WORLD]
        blob = json.dumps(data, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(blob).hexdigest(),
                         "d9aee0a66383729304ce8d97b291d74bd924f10312e042aef1d520cf4ddfae53")
        for table in data[1:]:
            self.assertEqual(len(set(map(id, table.values()))), len(table))

    def test_pinned_endpoint_weights(self):
        self.assertEqual([sum(map(len, data.values())) for data in (PELVIS, BODY, WORLD)], [337, 393, 79])
        self.assertEqual(sum(row[2] for row in PELVIS["human_F"].values()), 22)
        self.assertEqual(motion_rule("human_F", "HipR")["skin"], [.9149, .9802])
        self.assertEqual(motion_rule("human_F", "HipL")["skin"], [.9144, .9799])
        self.assertEqual(motion_rule("human_F", "GroinR")["weights"], [{PELVIS_NODE: 1.}] * 2)
        self.assertEqual(motion_rule("human_F", "WcSpine0Part1", world=True)["group"], "World")
        self.assertEqual(motion_rule("human_F", "WcSpine0Part1")["group"], "Rigid")

    def test_scaled_pivot_and_independent_pelvis_weights(self):
        rag = fixture()
        rag.offset = lambda _: frame(-1)
        pose = DrivePose(rag, nodes={COM: frame(z=100.), PELVIS_NODE: frame(41, 42, 99, True)})
        r = project(pose, COM, "HipR", scale=2., body=frame(1, 2, 3))
        # 90 degrees about (2,0) maps (0,0) to (2,-2), (0,4) to (-2,-2).
        np.testing.assert_allclose(r["local"]["p1"], [1.8298, -1.8298, 0])
        np.testing.assert_allclose(r["local"]["p2"], [-1.9604, 4.-6.*.9802, 0])
        np.testing.assert_allclose(r["world"]["p1"], [2.8298, .1702, 3])
        self.assertEqual(r["world"]["radius"], 1.)
        self.assertFalse(r["liveConfirmed"])

    def test_disabled_full_and_mix_thresholds(self):
        off = project(DrivePose(None), COM, "HipR", controls={"pelvisFollow": .499})
        self.assertEqual(off["local"], SHAPE)
        for knob, expected in ((.5, -2.), (1.499, -2.), (1.5, -1.9604)):
            with self.subTest(knob=knob):
                pose = DrivePose(fixture(), nodes={COM: frame(), PELVIS_NODE: frame(quarter=True)})
                r = project(pose, COM, "HipR", controls={"pelvisFollow": knob})
                self.assertAlmostEqual(r["local"]["p2"][0], expected)

    def test_relative_pose_can_ignore_missing_common_ancestors(self):
        rag = fixture()
        rag.animation_pose[THIGH] = frame(10.)
        pose = DrivePose(rag, track={THIGH: frame(9.)})
        r = project(pose, scale=2.)
        self.assertEqual(r["pose"], "track_pose")
        self.assertEqual(r["local"]["p1"], [1.2112, 0, 0])
        self.assertEqual(r["local"]["p2"], [0, 4, 0])
        off = project(pose, controls={"bodyFollowThighTop": .5})
        self.assertEqual(off["local"], SHAPE)

    def test_two_sources_preserve_remaining_share(self):
        pose = DrivePose(fixture(), track={WAIST: frame(), UP: frame(y=1), PELVIS_NODE: frame(x=1)})
        r = project(pose, WAIST, "WaistMain")
        np.testing.assert_allclose(r["local"]["p1"], [.3411, .265, 0])
        np.testing.assert_allclose(r["local"]["p2"], [.2584, 2.4325, 0])

    def test_scene_estimate_is_labelled_and_track_takes_precedence(self):
        scene = {PELVIS_NODE: frame(1.), THIGH: frame()}
        a = project(DrivePose(fixture(), nodes=scene))
        b = project(DrivePose(fixture(), nodes=scene, track={THIGH: frame()}))
        self.assertEqual(a["pose"], "scene_estimate")
        self.assertNotEqual(a["local"], b["local"])
        self.assertEqual(b["local"], SHAPE)

    def test_wrong_space_role_missing_data_and_degenerate_input_fail(self):
        for pose in (DrivePose(None), DrivePose(fixture(), track={}),
                     DrivePose(fixture(), nodes={THIGH: frame()})):
            with self.assertRaises(ValueError):
                project(pose)
        with self.assertRaisesRegex(ValueError, "role_bone_mismatch"):
            project(DrivePose(fixture()), THIGH, "ThighUpperL")
        bad = fixture()
        bad.animation_parents[PELVIS_NODE] = THIGH
        with self.assertRaisesRegex(ValueError, "hierarchy"):
            project(DrivePose(bad, track={THIGH: frame()}))
        for scale in (True, 0, -1, np.inf, np.nan):
            with self.assertRaises(ValueError):
                project(DrivePose(None), NODES["Fore"], "ForearmR", scale=scale)
        with self.assertRaisesRegex(ValueError, "short_segment"):
            DrivePose(fixture(), track={THIGH: frame()}).project(
                dict(SHAPE, p2=[0, .001, 0]), bone=THIGH, family="human_F", role="ThighUpperR")

    def test_world_basis_is_rigid_and_scale_applied_only_once(self):
        self.assertEqual(to_world(SHAPE, frame(2., quarter=True))["p2"], [0., 0., 0.])
        for m in (np.diag([2., 2., 2., 1.]), np.diag([1., -1., 1., 1.]), np.zeros((4, 4)),
                  dict(rotation=np.eye(3).tolist(), translation=[1., False, 1.])):
            with self.assertRaises(ValueError):
                to_world(SHAPE, m)
