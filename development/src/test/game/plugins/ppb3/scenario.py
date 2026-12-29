"""Generate a Skyrim Autotest scenario for the two persistent adult witnesses."""

from __future__ import annotations

import argparse
import json

PLUGIN = "test_MorphbenchHumanColliders.esp"
MIRROR_PLUGIN = "test_MorphbenchPpbMirror.esp"
REFS = (0x900, 0x901)
BONES = ("NPC COM [COM ]", "NPC Pelvis [Pelv]", "NPC R Forearm [RLar]", "NPC L Forearm [LLar]")


MIRROR_BONES = ("NPC R Foot [Lft ]", "NPC L Foot [Lft ]", "NPC R UpperArm [RUar]", "NPC L UpperArm [RUar]")


def scenario(index: int, realm: int, samples: int = 12, *, mirror=False) -> dict:
    """Require both full runtime references to resolve before either MoveTo."""
    if not (0 < index < 254 and 0 < realm < 254 and index != realm and 1 <= samples <= 40):
        raise ValueError("Expected distinct full mod indices and 1..40 samples per push")
    plugin, bones = (MIRROR_PLUGIN, MIRROR_BONES) if mirror else (PLUGIN, BONES)
    ids = [index << 24 | local for local in REFS]
    refs = [f"0x{t:08X}" for t in ids]
    steps = []

    def step(name, tool, args, checks=(), **extra):
        s = dict(name=name, tool=tool, args=args, **extra)
        if checks:
            s["assert"] = [dict(path=k, equals=v) for k, v in checks]
        steps.append(s)

    step("Confirm initial world", "inspect", {"kind": "scene"},
         [("playerLoaded", True), ("cell.editorId", "RealmLorkhan")])
    for i, ref in enumerate(refs):
        step("Resolve " + ref, "papyrus",
             dict(action="call", script="Game", function="GetFormFromFile",
                  args=[REFS[i], plugin], timeoutMs=3500),
             [("called", True), ("returned.formId", ref)], timeout=10)
    for ref, (x, y) in zip(refs, ((-12.0, -140.0), (115.0, 10.0))):
        step("Move witness " + ref, "papyrus",
             dict(action="call", script="ObjectReference", function="MoveTo",
                  self={"form": ref}, args=[{"form": "0x14"}, x, y, 0.0, False], timeoutMs=3500),
             [("called", True)], timeout=10)

    nodes = [dict(name=name, ref=ref, firstPerson=False) for ref in refs for name in bones]
    checks = []
    for i, ref in enumerate(refs):
        checks.extend((f"refs.{i}.{field}", value) for field, value in (
            ("loaded3D", True), ("identity.form", ref), ("identity.sourcePlugin", plugin),
            ("baseForm", f"0x{index:02X}00080{6 + i}"), ("cellForm", f"0x{realm:02X}01A5C6"),
            ("disabled", False), ("deleted", False)))
    checks.extend((f"nodes.{i}.status", "available") for i in range(len(nodes)))
    step("Check both witness skeletons", "inspect",
         dict(kind="world_observer", action="snapshot", refs=refs, nodes=nodes, timeoutMs=2500),
         checks, timeout=30, poll=True)

    def sample(i, label):
        step(f"{refs[i]} {label}", "test-extension",
             dict(extension="morphbench.ppb", version="1.0.0", operation="sample",
                  request={"targetFormId": ids[i]}),
             [("result.actor.form", ids[i]), ("result.base", index << 24 | (0x806 + i)),
              ("result.build", 20112)], timeout=20)

    for j in range(3):
        for i in range(2):
            sample(i, f"initial {j}")
    for i, local in enumerate(REFS):
        target = dict(plugin=plugin, localId=f"{local:06X}")
        step("Push witness " + refs[i], "platform",
             dict(operation="object.perform", request=dict(
                 action="push_fixture_actor", source="player", target=target, strength=2.5)),
             timeout=10, observe=True)
        for j in range(samples):
            sample(i, f"after push {j}")
    for i in range(2):
        sample(i, "recovery")
    return dict(schemaVersion=1, name="PPB 3 adult witness motion", cell="RealmLorkhan",
                startMode="new-game", requireSaveCustody=True, steps=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=lambda x: int(x, 0), required=True)
    parser.add_argument("--realm", type=lambda x: int(x, 0), required=True)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--mirror", action="store_true", help="Use the isolated werewolf pair")
    print(json.dumps(scenario(**vars(parser.parse_args())), indent=2))
