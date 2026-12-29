"""Offline numeric-save regression on the original PPB 3.0.0 skeleton set.

Read only the NIF members of a pinned local archive. Neither game assets nor
configuration files are kept. Run using the same PyNifly as the application.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "main/application"))

from morphbench.common.nifpatch import NifPatch
from morphbench.config import Config
from morphbench.physics.havok import ColliderSet, HAVOK_SCALE

ARCHIVE = "57542d5817a26a78872fcb9262b0a8b8429f3139b0b2a2f9551b2f1d005e91ac"


def shapes(rig):
    return {(bone, i): (c.block, *c.p1, *c.p2, c.radius)
            for bone, body in rig.bodies.items() for i, c in enumerate(body.capsules)}


def verify(source, config, *, all_capsules):
    rig = ColliderSet.from_nif(source, config)
    layout = NifPatch(source)
    if not layout.consistent():
        raise ValueError("Inconsistent block table")
    expected = bytearray(source.read_bytes())
    changed = set()

    def write(block, offset, number):
        if layout.types[block] != "bhkCapsuleShape":
            raise ValueError("Expected a direct capsule block")
        # The working endpoints are float32 game units. Apply this rounding
        # independently, before converting back to a Havok float in metres.
        if offset in (16, 40):
            number = struct.unpack("<f", struct.pack("<f", number))[0]
        struct.pack_into("<f", expected, layout.offsets[block] + offset, float(number) / HAVOK_SCALE)
        changed.add(block)

    if all_capsules:
        for bone, body in rig.bodies.items():
            for i, capsule in enumerate(body.capsules):
                if not body.editable or layout.types[capsule.block] != "bhkCapsuleShape":
                    continue
                p1 = capsule.p1.tolist()
                p1[0] += .091
                write(capsule.block, 16, p1[0])
                rig.set_capsule(bone, i, dict(p1=p1))
    else:
        bone = "NPC COM [COM ]"
        capsule = rig.bodies[bone].capsules[0]
        p1, p2, radius = capsule.p1.tolist(), capsule.p2.tolist(), capsule.radius + .25
        p1[0] += .125
        p2[2] -= .0625
        write(capsule.block, 16, p1[0])
        write(capsule.block, 40, p2[2])
        for offset in (4, 28, 44):
            write(capsule.block, offset, radius)
        rig.set_capsule(bone, 0, dict(p1=p1, p2=p2, radius=radius))

    destination = source.with_suffix(".all.nif" if all_capsules else ".one.nif")
    target = shapes(rig)
    rig.save_as(destination, config)
    if expected != destination.read_bytes():
        raise ValueError(f"Unexpected byte change in {destination.name}")
    actual = shapes(ColliderSet.from_nif(destination, config))
    if not changed or target.keys() != actual.keys():
        raise ValueError("Changed capsule set or empty test")
    error = max(abs(float(a) - float(b)) for key in actual
                for a, b in zip(actual[key], target[key], strict=True))
    if not error <= 1e-5:
        raise ValueError(f"Round-trip error {error} in {destination.name}")
    return len(changed), error


def check(archive, config, folder):
    with archive.open("rb") as f:
        if sha256(f.read()).hexdigest() != ARCHIVE:
            raise ValueError("Expected the unmodified PPB 3.0.0 archive")
        f.seek(0)
        with ZipFile(f) as pack:
            members = [name for name in pack.namelist() if name.startswith("10 Skeleton/") and name.endswith(".nif")]
            total = 0
            one = many = 0.
            for i, name in enumerate(members):
                source = folder / f"original-{i}.nif"
                original = pack.read(name)
                source.write_bytes(original)
                _, first = verify(source, config, all_capsules=False)
                count, largest = verify(source, config, all_capsules=True)
                total += count
                one, many = max(one, first), max(many, largest)
                if source.read_bytes() != original:
                    raise ValueError("Original modified")
    if (len(members), total) != (14, 2180):
        raise ValueError(f"Incomplete coverage {len(members)} / {total}")
    print(f"{len(members)} rigs, {total} blocks, max single edit {one:.9g}, max batch edit {many:.9g} GU")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--pynifly", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="ppb-roundtrip-") as name:
        folder = Path(name)
        cfg = Config(folder / "morphbench.json")
        if args.pynifly:
            cfg._values["pynifly"] = str(args.pynifly.resolve(strict=True))
        check(args.archive, cfg, folder)
