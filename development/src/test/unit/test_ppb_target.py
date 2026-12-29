"""Synthetic complete slot layouts. No game assets are required."""
import unittest
from pathlib import Path

import common  # noqa: F401

from morphbench.physics.havok import Capsule, ColliderSet, CollisionBody
from morphbench.physics.havok.ppb import NODES, parse_document
from morphbench.physics.havok.ppb_target import LEFT, PpbError, PpbProfile

FORE = NODES["Fore"]
BASE = "000807:Fixture with spaces.esp"
FEMALE = "Actors/Character/Character Assets Female/PPB/skeleton_female.nif"
GATE = "sculpt skeleton_female.nif forearm"
DEFAULT = "capForeEnable 1 # keep\r\ncapForeR 3.75\r\ncapForeC1R 7\r\n"
OVERRIDE = f"npcCap {BASE} forearm ForearmR 0 1 2 3 4 5 1.5"


def female_rig():
    return layout(FEMALE, dict(Hand=5, Fore=2, Upper=3, Head=30, Spine0=13, Spine1=8,
                               Spine2=26, Neck=3, Thigh=9, Calf=5, Foot=5, Com=45))


def layout(path, counts):
    bodies = {}
    block = 0
    for table in NODES, LEFT:
        for slot, name in table.items():
            n = counts[slot]
            caps = [Capsule(name, i, (1, 2, 3), (3, 4, 5), 2.5, block + i) for i in range(n)]
            block += n
            bodies[name] = CollisionBody(name, caps, {}, shape_kind="bhkListShape",
                                         shape_children=["bhkCapsuleShape"] * n)
    return ColliderSet(Path("meshes") / path, bodies, {})


class TestPpbTarget(unittest.TestCase):
    def setUp(self):
        self.rig = female_rig()
        self.rig.set_capsule(FORE, 0, {"p1": [2, 3, 4], "radius": 4.125})

    def test_unnamed_legacy_list_is_not_padding(self):
        rig = layout("Actors/WerewolfBeast/Character Assets/PPB/skeleton.nif",
                     dict(Hand=4, Fore=2, Upper=2, Head=16, Spine0=7, Spine1=7, Spine2=7,
                          Neck=2, Thigh=2, Calf=2, Foot=4, Com=10))
        profile = PpbProfile()
        for slot, index, key in (("Foot", 0, "capFoot"), ("Foot", 1, "capFootC1"),
                                 ("Hand", 0, "capHandC1"), ("Upper", 1, "capUpperC1")):
            node = NODES[slot]
            with self.subTest(key=key):
                rig.set_capsule(node, index, {"radius": 4.25})
                out = profile.export(rig, node, index, scope="npc", npc=BASE, sex="M")
                target = out["after"]
                self.assertIsNone(target["role"])
                self.assertEqual(target["family"], "legacy_werewolf")
                self.assertEqual((target["key"], target["npcAddress"]), (key, str(index)))
                self.assertEqual(target["configured"]["radius"], 4.25)
                self.assertIn(f" {target['slotName']} {index} ", out["files"]["PPB_skeletons.txt"])
                self.assertEqual(profile.export(rig, node, index, scope="globalTuning", activate=True)
                                 ["after"]["configured"]["radius"], 4.25)

    def test_ppb3_tuning_limits(self):
        for slot, last in (("Com", 43), ("Neck", 4), ("Spine2", 27)):
            doc = parse_document(f"cap{slot}C{last}R 1\ncap{slot}C{last + 1}R 2\n")
            self.assertEqual([c["index"] for c in doc["capsules"]], [last])

    def test_file_gate_requires_explicit_activation(self):
        p = PpbProfile(tuning=DEFAULT, skeletons="# untouched\r\n")
        x = p.target(self.rig, FORE, 0)
        self.assertEqual((x["family"], x["role"], x["source"]), ("human_F", "ForearmR", "nif"))
        self.assertEqual(x["configured"]["radius"], 2.5)
        self.assertEqual(x["edited"]["radius"], 4.125)
        self.assertFalse(x["liveConfirmed"])
        with self.assertRaisesRegex(PpbError, "sculpt_required"):
            p.export(self.rig, FORE, 0, scope="globalTuning")
        out = p.export(self.rig, FORE, 0, scope="globalTuning", activate=True)
        files = out["files"]
        self.assertEqual(files["PPB_skeletons.txt"], "# untouched\r\n" + GATE + "\r\n")
        self.assertTrue(files["PPB_tuning.txt"].startswith(DEFAULT.replace("3.75", "4.125")))
        self.assertEqual(out["after"]["configured"], x["edited"])
        self.assertEqual(out["after"]["source"], "global")
        self.assertEqual(p.tuning, DEFAULT)

    def test_full_gate_uses_basename_only_and_preserves_slot_scope(self):
        p = PpbProfile(skeletons="sculpt SKELETON_FEMALE.NIF")
        self.assertTrue(p.target(self.rig, FORE, 0)["gateMatch"])
        self.assertEqual(list(p.export(self.rig, FORE, 0, scope="globalTuning")["files"]), ["PPB_tuning.txt"])
        for gate in ("sculpt a.nif", "sculpt skeleton_female.nif com", GATE + "\n" + GATE,
                     "sculpt skeleton_female.nif Upper", "sculpt meshes/skeleton_female.nif"):
            with self.subTest(gate=gate), self.assertRaises(PpbError):
                PpbProfile(skeletons=gate).export(self.rig, FORE, 0, scope="globalTuning", activate=True)

    def test_duplicate_or_invalid_numeric_commands_block_global_write(self):
        for extra in ("capForeR 1", "capForeAX 1foo", "capMirrorL true", "capForeBY 5e999"):
            with self.subTest(extra=extra), self.assertRaises(PpbError):
                PpbProfile(tuning=DEFAULT+extra, skeletons=GATE).export(self.rig, FORE, 0, scope="globalTuning")

    def test_off_partial_and_missing(self):
        p = PpbProfile(tuning=DEFAULT, skeletons=GATE)
        self.assertEqual(p.target(self.rig, FORE, 0)["unresolved"], "partial_group")
        p = PpbProfile(tuning="capForeEnable 0", skeletons=GATE)
        self.assertEqual(p.target(self.rig, FORE, 0)["source"], "nif")
        self.assertEqual(p.target(self.rig, FORE, 1)["unresolved"], "missing_group")

    def test_role_override_replaces_only_numeric_spans(self):
        before = GATE + "\r\n  " + OVERRIDE.replace("ForearmR", "forearmR").replace("0 1", "0  \t1") + " # ok"
        p = PpbProfile(tuning=DEFAULT, skeletons=before)
        out = p.export(self.rig, FORE, 0, scope="npc", npc="807:Fixture with spaces.ESP")
        self.assertEqual(out["before"]["source"], "npc")
        self.assertEqual(out["before"]["configured"]["radius"], 1.5)
        self.assertEqual(out["files"], {"PPB_skeletons.txt":
                         before.replace("0  \t1 2 3 4 5 1.5", "2  \t3 4 3 4 5 4.125")})
        with self.assertRaisesRegex(PpbError, "npc_priority"):
            p.export(self.rig, FORE, 0, scope="globalTuning", npc=BASE)
        self.assertNotEqual(p.target(self.rig, FORE, 0, npc="806:Fixture with spaces.esp")["source"], "npc")

    def test_only_one_valid_base_override_allowed(self):
        for ref in ("", "07000807:A.esp", "807:../A.esp", "0:A.esm", "807:A.esp B.esp",
                    "807:A#B.esp", "807:A  B.esp", "807:X.esp\nsculpt Y.nif"):
            with self.subTest(ref=ref), self.assertRaises(PpbError):
                PpbProfile().export(self.rig, FORE, 0, scope="npc", npc=ref)
        for extra in (OVERRIDE, OVERRIDE[:-4], OVERRIDE.replace("ForearmR", "ForearmL"), "npcCap X"):
            with self.subTest(extra=extra), self.assertRaises(PpbError):
                PpbProfile(skeletons=OVERRIDE + "\n" + extra).export(self.rig, FORE, 0, scope="npc", npc=BASE)

    def test_unaddressable_global_child_retains_personal_role(self):
        p = PpbProfile()
        com = NODES["Com"]
        with self.assertRaisesRegex(PpbError, "no_global_key"):
            p.export(self.rig, com, 44, scope="globalTuning", activate=True)
        out = p.export(self.rig, com, 44, scope="npc", npc=BASE)
        self.assertIn(" com PerineumR ", out["files"]["PPB_skeletons.txt"])
        self.assertFalse(out["after"]["gateMatch"])
        self.assertEqual(out["after"]["source"], "npc")
        self.assertEqual(p.target(self.rig, com, 1)["npcAddress"], "HipL")

    def test_hand_offset_and_no_left_twin_or_shape_guess(self):
        p = PpbProfile()
        self.assertEqual(p.target(self.rig, NODES["Hand"], 0)["key"], "capHandC1")
        with self.assertRaisesRegex(PpbError, "edit_right"):
            p.export(self.rig, LEFT["Fore"], 0, scope="npc", npc=BASE)
        self.rig.bodies[LEFT["Fore"]].shape_children = ("bhkListShape",)
        with self.assertRaisesRegex(PpbError, "unsupported_shape"):
            p.export(self.rig, FORE, 0, scope="npc", npc=BASE)

    def test_mismatch_and_auto_fit(self):
        for options in (dict(sex="M"), dict(model="XP32/skeleton_female.nif"), dict(path="untitled.nif")):
            with self.subTest(options=options), self.assertRaises(PpbError):
                PpbProfile().export(self.rig, FORE, 0, scope="npc", npc=BASE, **options)
        with self.assertRaisesRegex(PpbError, "auto_fit"):
            PpbProfile(tuning="capAutoFit 1").export(self.rig, FORE, 0, scope="npc", npc=BASE)

    def test_auto_sex_resolves_race_only_for_verified_sex_specific_rigs(self):
        profile = PpbProfile(assignments="[Other/PPB/skeleton.nif]\nrace=ExampleRace")
        target = profile.target(self.rig, FORE, 0, race="ExampleRace", npc=BASE)
        self.assertEqual(target["assigned"]["sex"], "F")
        self.assertEqual(target["assigned"]["model"], "Other/PPB/skeleton.nif")
        self.assertIn("different_skeleton", target["errors"]["npc"])
        self.assertIsNone(target["configured"])
        with self.assertRaisesRegex(PpbError, "different_skeleton"):
            profile.export(self.rig, FORE, 0, scope="npc", npc=BASE, race="ExampleRace")
        shared = layout("Actors/WerewolfBeast/Character Assets/PPB/skeleton.nif",
                        dict(Hand=4, Fore=2, Upper=2, Head=16, Spine0=7, Spine1=7, Spine2=7,
                             Neck=2, Thigh=2, Calf=2, Foot=4, Com=10))
        options = dict(race="ExampleRace", npc=BASE)
        first = profile.target(shared, FORE, 0, **options)
        self.assertEqual(first["assigned"]["sex"], "")
        self.assertIn("sex_required", first["errors"]["npc"])
        male = profile.target(shared, FORE, 0, sex="M", **options)
        self.assertEqual(male["source"], "nif")
        same = profile.target(shared, FORE, 0, race="UnaffectedRace", npc=BASE)
        self.assertEqual(same["source"], "nif")
        both = PpbProfile(assignments=f"[{shared.path}]\nrace=ExampleRace\nmaleRace=ExampleRace")
        same = both.target(shared, FORE, 0, **options)
        self.assertEqual(same["source"], "nif")
        self.assertEqual([t["key"] for t in same["assigned"]["trace"]], ["race", "maleRace"])
        self.assertNotIn("sex_required", same["errors"]["npc"])

    def test_ordered_reassignment_and_sex(self):
        p = PpbProfile(assignments="[A.nif]\nfemaleModelContains=x.NIF\n[B.nif]\nfemaleModelContains=a.nif\n"
                       "maleRace=NordRace\n[C.nif]\nrace=NordRace",
                       skeletons="race NordRace " + FEMALE + " # ok")
        female = p.assigned(race="NordRace", sex="F", model="X.nif")
        self.assertEqual(female["model"], FEMALE)
        self.assertEqual([entry["line"] for entry in female["trace"]], [2, 4, 7, 1])
        self.assertEqual(p.assigned(race="NordRace", sex="M", model="X.nif")["model"], "B.nif")

    def test_private_world_channels_are_separate_from_npc_geometry(self):
        p = PpbProfile(tuning="rigWorld 1\npcwOthers 3\nrigWorldRoom 3\n", settings="; bPrivateWorlds=0",
                       overrides={"B.ini": "bOtherPeople=false", "a.ini": "bOtherPeople=1\nbFurniture=0"})
        self.assertTrue(p.worlds["requested"])
        self.assertEqual(p.worlds["channels"]["bFurniture"], 0)
        self.assertEqual(p.worlds["channels"]["bOtherPeople"], 0)
        off = PpbProfile(tuning="rigWorld 1", settings="bPrivateWorlds = 0\n")
        self.assertFalse(off.worlds["requested"])
        override = PpbProfile(tuning="pcwOthers 3", settings='bOtherPeople = "on"\nbPrivateWorlds=0,00',
                              overrides={"x.ini": "bOtherPeople = false\nbPrivateWorlds = true"})
        self.assertTrue(override.worlds["disabled"])
        self.assertEqual(override.worlds["channels"]["bOtherPeople"], 3)
        self.assertEqual(override.worlds["settings"]["bOtherPeople"]["file"], "PPB_Settings.ini")
        self.assertEqual(off.target(self.rig, FORE, 0)["source"], "nif")
