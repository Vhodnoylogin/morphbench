"""Saved PPB configurations and independent, synthetic two-sided game samples."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import common
from morphbench import MorphBench
from morphbench.physics.havok.ppb import NODES
from morphbench.physics.havok.ppb_samples import _STOCK
from morphbench.physics.havok.ppb_target import LEFT, PpbError
from test_ppb_target import BASE, FEMALE, FORE, female_rig, layout

SKELETONS, TUNING = "PPB_skeletons.txt", "PPB_tuning.txt"
FILES = {SKELETONS: "# fixture\r\n", TUNING: "", "PPB_Settings.ini": "",
         "PPB_Skeletons_Added_Race.ini": "", "VR.ini": "bOtherPeople = 1"}
ACTOR = 0x07000901
FRAME = {"rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "translation": [10, 20, 30]}


def sample(plan):
    target = plan["target"]
    pins = {"meshes/" + FEMALE: "1" * 64,
            "meshes/actors/character/character assets female/skeleton_female.hkx": "2" * 64,
            "SKSE/Plugins/PPB.dll": _STOCK}
    pins.update({"SKSE/Plugins/" + k: v for k, v in plan["hashes"].items()})
    # The two original capsules are identical. Apply scale 2 once, then translate.
    caps = [dict(node=bone, index=0, bound=2, listSize=2, role=role, slot=1, left=side,
                 ok=True, membership="cell_world", uid=12 + side, body=FRAME,
                 localA=[2, 4, 6], localB=[6, 8, 10], localRadius=5,
                 a=[12, 24, 36], b=[16, 28, 40], radius=5, worldSource="PPBT",
                 bounds=dict(min=[7, 19, 31], max=[21, 33, 45]))
            for role, bone, side in (("ForearmR", target["bone"], False), ("ForearmL", LEFT["Fore"], True))]
    row = dict(step=3, sequence=1, build=20112, epoch=2, producerFrame=20, driven=True, ready=True,
               actor=dict(form=ACTOR, runtimeHandle=3, cell=0x6040404), base=0x07000807,
               basePlugin=BASE.split(":")[1], baseLocalId=0x807, skeleton="human",
               window=dict(consistent=True, traversalComplete=True, frameBefore=20, frameAfter=20,
                           knockState=1, knockStateBefore=1, knockStateAfter=1, startNs=5, endNs=7),
               capsules=caps, nodes={c["node"]: dict(scale=2) for c in caps})
    return dict(schema=1, scenarioSha256="a" * 64, run="20261229-001237-123abc",
                observations=[row], pins=pins)


class TestPpbPlan(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bench = MorphBench(common.config(self.root))
        self.rig = self.bench.rig = female_rig()
        self.rig.source_sha256 = "1" * 64
        self.rig.ragdoll = SimpleNamespace(source_sha256="2" * 64, ragdoll_rotations={})

    def plan(self, **options):
        return self.bench.ppb_plan(**dict(dict(bone=FORE, index=0, files=FILES), **options))

    def test_export_does_not_mutate_source_and_rereads_custom_placement(self):
        self.rig.set_capsule(FORE, 0, {"radius": 3.5})
        staged = self.plan(scope="npc", context={"npc": BASE})
        self.assertEqual(staged["target"]["configured"]["radius"], 3.5)
        self.assertEqual(staged["priorSource"], "nif")
        saved = staged["files"][SKELETONS]
        self.assertTrue(saved.startswith("# fixture\r\nnpcCap "))
        self.assertEqual(staged["hashes"][SKELETONS], hashlib.sha256(saved.encode()).hexdigest())
        self.assertEqual(self.plan()["target"]["configured"]["radius"], 2.5)
        result = self.plan(context={"npc": BASE}, files=staged["files"])
        self.assertEqual(result["target"]["source"], "npc")
        self.assertFalse(result["mirror"]["verified"])
        self.assertEqual(result["target"]["original"]["radius"], 2.5)

    def test_required_files_and_untrusted_context(self):
        for values, message in ((dict(files={}, scope="npc"), "missing_skeletons"),
                                (dict(files={SKELETONS: ""}, scope="globalTuning"), "missing_tuning"),
                                (dict(files={"../X.ini": ""}), "invalid_file"),
                                (dict(files={"X.ini": "", "x.ini": ""}), "invalid_file"),
                                (dict(files={TUNING: "a\\b\0"}), "invalid_text"),
                                (dict(context={"path": "skeleton.nif"}), "invalid_target"),
                                (dict(tilt=float("nan")), "invalid_angle")):
            with self.subTest(case=values), self.assertRaisesRegex(PpbError, message):
                self.plan(**values)

    def test_adjacent_files_with_explicit_input_precedence(self):
        self.rig.path = self.root / "meshes" / FEMALE
        parent = self.root / "SKSE/Plugins"
        (parent / "PPB/Choices").mkdir(parents=True)
        for name, content in FILES.items():
            (parent / ("PPB/Choices" if name == "VR.ini" else "") / name).write_bytes(content.encode())
        files = {SKELETONS.lower(): "# external"}
        output = self.plan(files=files, discover=True, activate=True, scope="globalTuning")
        self.assertEqual(output["target"]["source"], "global")
        self.assertTrue(output["files"][SKELETONS].startswith("# external"))
        self.assertEqual((parent / SKELETONS).read_bytes(), FILES[SKELETONS].encode())
        self.assertIn("PPB/Choices/VR.ini", output["hashes"])

    def test_game_keeps_world_and_reference_units_distinct(self):
        data = sample(self.plan())
        result = self.plan(observations=data)["samples"]
        self.assertEqual(result["status"], "within_tolerance")
        self.assertTrue(all(v == 0 for v in result["maxima"].values()))
        sides = result["frames"][0]["sides"]
        self.assertEqual(len(sides), 2)
        self.assertEqual(sides[0]["predicted"]["p1"], [1, 2, 3])
        self.assertEqual(sides[0]["measuredWorld"]["p1"], [12, 24, 36])
        self.assertEqual(sides[1]["measured"]["radius"], 2.5)
        data["observations"][0]["capsules"][0]["bounds"]["min"][1] -= .05
        result = self.plan(observations=data)["samples"]
        self.assertEqual(result["status"], "mismatch")
        self.assertAlmostEqual(result["maxima"]["bounds"], .05)
        self.assertEqual(result["maxima"]["world"], 0)

    def test_wrong_geometry_and_detached_or_ambiguous_samples(self):
        data = sample(self.plan())
        row = data["observations"][0]
        row["capsules"][1]["a"][1] -= 1
        sample_out = self.plan(observations=data)["samples"]
        self.assertEqual(sample_out["status"], "mismatch")
        self.assertEqual(sample_out["maxima"]["world"], 1)
        self.assertEqual(sample_out["maxima"]["local"], 0)
        row["capsules"][0]["membership"] = "detached"
        self.assertEqual(self.plan(observations=data)["samples"]["status"], "no_samples")
        other = deepcopy(row)
        other["actor"]["form"] = ACTOR - 1
        other["sequence"] += 1
        data["observations"].append(other)
        self.assertEqual(self.plan(observations=data)["samples"]["status"], "select_actor")
        self.assertEqual(self.plan(observations=data, actor=ACTOR)["samples"]["status"], "no_samples")

    def test_wrong_inputs_fail_closed(self):
        data = sample(self.plan())
        row = data["observations"][0]
        for mapping, field, bad in (
                (row, "build", 20111), (row, "base", ACTOR), (row["actor"], "runtimeHandle", 0),
                (row["capsules"][0], "index", False), (row["capsules"][0], "listSize", 1),
                (row["capsules"][1], "role", "ForearmR"), (row["capsules"][0], "worldSource", "Havok"),
                (row["capsules"][1], "b", [0, float("nan"), 1]),
                (row["nodes"][FORE], "scale", 0), (data["pins"], "SKSE/Plugins/PPB.dll", "f" * 64),
                (data["pins"], "meshes/" + FEMALE, "2" * 64),
                (data["pins"], "SKSE/Plugins/PPB/Choices/VR.ini", "3" * 64)):
            with self.subTest(key=field):
                old, mapping[field] = mapping[field], bad
                with self.assertRaises(PpbError):
                    self.plan(observations=data)
                mapping[field] = old
        old = next(k for k in data["pins"] if k.endswith(".hkx"))
        data["pins"]["meshes/other/skeleton.hkx"] = data["pins"].pop(old)
        with self.assertRaisesRegex(PpbError, "wrong_hkx"):
            self.plan(observations=data)

    def test_every_saved_input_and_reference_is_bound_to_the_observation(self):
        data = sample(self.plan())
        for filename in FILES:
            with self.subTest(filename=filename), self.assertRaises(PpbError):
                self.plan(files={k: v for k, v in FILES.items() if k != filename}, observations=data)
        row = data["observations"][0]
        row["actor"]["localId"] = 0x900
        with self.assertRaisesRegex(PpbError, "wrong_actor"):
            self.plan(observations=data)
        row["actor"]["localId"] = 0x901
        ref = deepcopy(row)
        ref.update(sequence=2, producerFrame=21, step=4)
        ref["window"].update(frameBefore=21, frameAfter=21)
        data["observations"].append(ref)
        self.assertEqual(len(self.plan(observations=data)["samples"]["frames"]), 2)
        for field in ("step", "sequence", "epoch", "race"):
            with self.subTest(field=field):
                old, ref[field] = ref.get(field), row.get(field, 0) if field in ("step", "sequence") else 3
                with self.assertRaises(PpbError):
                    self.plan(observations=data)
                ref[field] = old
        ref["window"]["frameStable"] = False
        result = self.plan(observations=data)["samples"]
        self.assertEqual(len(result["frames"]), 1)
        self.assertEqual(result["skipped"], [dict(step=4, reason="transition")])
        row["ready"] = False
        result = self.plan(observations=data)["samples"]
        self.assertEqual(result["status"], "no_samples")
        self.assertEqual(result["skipped"][0]["reason"], "missing_read")

    def test_two_numeric_children_with_same_bone_require_exact_index_and_bounds(self):
        path = "Actors/WerewolfBeast/Character Assets/PPB/skeleton.nif"
        rig = layout(path, dict(Hand=4, Fore=2, Upper=2, Head=16, Spine0=7, Spine1=7, Spine2=7,
                                Neck=2, Thigh=2, Calf=2, Foot=4, Com=10))
        rig.source_sha256, rig.ragdoll = self.rig.source_sha256, self.rig.ragdoll
        self.bench.rig = rig
        options = dict(bone=NODES["Foot"], index=1)
        data = sample(self.plan(**options))
        data["pins"] = {k: v for k, v in data["pins"].items() if not k.startswith("meshes/")}
        data["pins"]["meshes/" + path] = "1" * 64
        data["pins"]["meshes/Actors/WerewolfBeast/Character Assets/skeleton.hkx"] = "2" * 64
        row = data["observations"][0]
        row.update(skeleton="werewolf", nodes={})
        for cap in list(row["capsules"]):
            node = LEFT["Foot"] if cap["left"] else NODES["Foot"]
            row["nodes"][node] = dict(scale=2)
            cap.update(node=node, index=1, slot=10, role=None, listSize=4, bound=0,
                       worldSource="Havok", ppbtFailure="outside_reported_bound")
            row["capsules"].append(dict(cap, index=0, localRadius=19))
        result = self.plan(observations=data, **options)["samples"]
        self.assertEqual(result["status"], "within_tolerance")
        self.assertEqual([s["index"] for s in result["frames"][0]["sides"]], [1, 1])
        cap = row["capsules"][1]
        cap["index"] = 0
        with self.assertRaisesRegex(PpbError, "missing_role"):
            self.plan(observations=data, **options)
        cap["index"] = 1
        del cap["bounds"]
        with self.assertRaisesRegex(PpbError, "wrong_child"):
            self.plan(observations=data, **options)

    def test_last_pose_is_not_reused_when_drive_is_missing_or_stale(self):
        options = dict(bone=NODES["Com"], index=0)
        self.rig.ragdoll.offset = lambda bone: [[1, 0, 0, 0], [0, 1, 0, 0],
                                                [0, 0, 1, 0], [0, 0, 0, 1]]
        data = sample(self.plan(**options))
        row = data["observations"][0]
        cap = row["capsules"][0]
        cap.update(node=NODES["Com"], role="HipR", slot=11, listSize=45, bound=45)
        row.update(capsules=[cap], nodes={NODES["Com"]: dict(scale=2)})
        drive = dict(frameBefore=19, frameAfter=19, sequence=1, generation=1,
                     startNs=1, endNs=4, status="observed", source="PPB.preDrive",
                     nodes={NODES["Com"]: FRAME, "NPC Pelvis [Pelv]": FRAME})
        for value, reason in ((None, "missing_drive"), (dict(drive, endNs=6), "stale_drive"),
                              (dict(drive, frameAfter=18, frameBefore=18), "stale_drive")):
            row["drive"] = value
            result = self.plan(observations=data, **options)["samples"]
            self.assertEqual(result["skipped"][0]["reason"], reason)
            self.assertEqual(result["status"], "no_samples")
        row["drive"] = drive
        self.assertEqual(self.plan(observations=data, **options)["samples"]["status"], "within_tolerance")
        repeat = deepcopy(row)
        repeat.update(step=4, producerFrame=21, sequence=2)
        repeat["window"].update(frameBefore=21, frameAfter=21)
        repeat["drive"].update(frameBefore=20, frameAfter=20)
        data["observations"].append(repeat)
        with self.assertRaisesRegex(PpbError, "duplicate_drive"):
            self.plan(observations=data, **options)
