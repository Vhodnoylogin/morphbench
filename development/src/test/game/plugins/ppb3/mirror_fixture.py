"""Make two passive, persistent WerewolfBeastRace references using the owner's master.

Use the same binary record helpers as the human witness. This optional fixture
is strictly local. The NPC template and the cell never enter the distribution.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import runpy
import struct
from types import SimpleNamespace

PLUGIN = "test_MorphbenchPpbMirror.esp"
CELL, NPC, RACE = 0x32AE7, 0x23ABC, 0xCDD84
tes = SimpleNamespace(**runpy.run_path(str(
    Path(__file__).resolve().parents[2] / "fixtures/human-collider-witness/build.py")))


def build(esm):
    records = {(kind, fid): (flags, raw) for kind, fid, flags, raw in tes.records(esm.read_bytes())
               if (kind, fid) in {(b"CELL", CELL), (b"NPC_", NPC)}}
    flags, raw = records[b"CELL", CELL]
    cell = tes.changed(raw, {b"FULL": tes.string("QASmoke")})
    template = records[b"NPC_", NPC][1]
    fields = dict(tes.subs(template))
    if fields[b"RNAM"] != tes.form(RACE) or len(fields[b"ACBS"]) < 4 or b"NAM7" not in fields:
        raise ValueError("Unexpected werewolf template")
    bases, refs = [], []
    for i in (0, 1):
        name = "test_MBPpbMirror_" + ("Edit" if i else "Control")
        actor = tes.changed(template, {
            b"EDID": tes.string(name), b"FULL": tes.string("MorphBench " + str(i)),
            b"ACBS": tes.form(0x12) + fields[b"ACBS"][4:], b"AIDT": bytes(len(fields[b"AIDT"])),
            b"NAM7": struct.pack("<f", 100.),
        }, omit=(b"VMAD", b"SNAM", b"INAM", b"WNAM", b"DOFT", b"DPLT", b"PKID", b"CNTO", b"COCT"))
        base = 0x02000806 + i
        bases.append(tes.record(b"NPC_", base, actor))
        ref = (tes.sub(b"EDID", tes.string(name + "Ref")) + tes.sub(b"NAME", tes.form(base)) +
               tes.sub(b"DATA", struct.pack("<6f", -478. + 230. * i, 2165., 6980., 0., 0., 3.14)))
        refs.append(tes.record(b"ACHR", 0x02000900 + i, ref, 0x400))
    children = tes.group(tes.form(CELL), 6, tes.group(tes.form(CELL), 8, b"".join(refs)))
    cell = tes.record(b"CELL", CELL, cell, flags) + children
    tree = tes.group(tes.form(1), 2, tes.group(tes.form(9), 3, cell))
    head = tes.sub(b"HEDR", struct.pack("<fII", 1.7, 11, 0xA00))
    head += tes.sub(b"CNAM", tes.string("MorphBench private PPB test"))
    for master in ("Skyrim.esm", "Update.esm"):
        head += tes.sub(b"MAST", tes.string(master)) + tes.sub(b"DATA", bytes(8))
    plugin = tes.record(b"TES4", 0, head) + tes.group(b"NPC_", 0, b"".join(bases)) + tes.group(b"CELL", 0, tree)
    if [fid for _, fid, _, _ in tes.records(plugin)] != [0, 0x02000806, 0x02000807, CELL, 0x02000900, 0x02000901]:
        raise ValueError("Unexpected fixture contents")
    return plugin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("esm", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = build(args.esm)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / PLUGIN).open("xb") as output:
        output.write(data)
