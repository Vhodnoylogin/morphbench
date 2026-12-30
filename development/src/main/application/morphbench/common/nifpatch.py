"""Single numbers edited in place inside a NIF file - where PyNifly cannot write them.

The only place in the tool that touches the bytes of a NIF, and it is deliberately tiny.
Parsing the format stays PyNifly's job: what is read here is the header, and only for the
addresses of the blocks. The header lists the length of every block one after another, so
the offset of any one of them comes out of addition, with nothing understood about what is
inside it.

What it is for: writing the bounding sphere of a shape through PyNifly's setter raises no
error and quietly changes nothing. The sphere is a field of fixed size inside the block of
the shape, so the file is copied byte for byte and the numbers are overwritten where they
lie: no block length, no string table and no reference moves. Uniquely owned capsules,
direct or in a flat list, use the same strategy to retain all unrelated data.
Changes to shape topology still use PyNifly.
"""
from __future__ import annotations

import struct
from pathlib import Path
from .i18n import t


class NifPatch:
    """A NIF file copied into memory with the offsets of its blocks; edits numbers in place."""

    #: A shape of the mesh: name (4), the count of extra data (4) and its references,
    #: controller (4), flags (4), translation (12), rotation (36), scale (4), collision (4)
    #: - and then the centre (12) and radius (4) of the bounding sphere. The references to
    #: extra data are the only part of variable length before the sphere.
    SHAPE_TYPES = ("BSTriShape", "BSDynamicTriShape", "BSSubIndexTriShape")
    SHAPE_HEAD = 4 + 4 + 4 + 4 + 12 + 36 + 4 + 4

    def __init__(self, path):
        self.path = Path(path)
        self.raw = bytearray(self.path.read_bytes())
        self.offsets, self.sizes, self.types, self.bs_version, self.end = self._block_table(self.raw)

    # ---- the header -------------------------------------------------------------------
    @staticmethod
    def _block_table(raw: bytearray) -> tuple[dict[int, int], list[int], list[str], int, int]:
        """The offset, the length and the type of every block by its number, the Bethesda
        version, and the position just past the last block."""
        pos = raw.index(b"\n") + 1                       # the format version line
        pos += 4 + 1 + 4                                 # version, byte order, game version
        blocks = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        bs_version = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        for _ in range(3):                               # three strings on what built the file
            pos += 1 + raw[pos]
        types = struct.unpack_from("<H", raw, pos)[0]
        pos += 2
        names = []
        for _ in range(types):
            n = struct.unpack_from("<I", raw, pos)[0]
            names.append(raw[pos + 4:pos + 4 + n].decode("ascii", "replace"))
            pos += 4 + n
        kinds = struct.unpack_from("<%dH" % blocks, raw, pos)
        pos += 2 * blocks                                # the type of every block
        block_types = [names[k] if k < len(names) else "?" for k in kinds]
        sizes = list(struct.unpack_from("<%dI" % blocks, raw, pos))
        pos += 4 * blocks
        strings, _maxlen = struct.unpack_from("<II", raw, pos)
        pos += 8
        for _ in range(strings):
            pos += 4 + struct.unpack_from("<I", raw, pos)[0]
        groups = struct.unpack_from("<I", raw, pos)[0]
        pos += 4 + 4 * groups
        offsets = {}
        for i, size in enumerate(sizes):
            offsets[i] = pos
            pos += size
        return offsets, sizes, block_types, bs_version, pos

    @property
    def block_count(self) -> int:
        return len(self.sizes)

    def consistent(self) -> bool:
        """Whether the reading of the header adds up against the file: past the last block
        lies the footer - the count of roots and their numbers - and there the file ends.
        A check for anyone who does not trust the addition, and for the tests."""
        if self.end + 4 > len(self.raw):
            return False
        roots = struct.unpack_from("<I", self.raw, self.end)[0]
        return self.end + 4 + 4 * roots == len(self.raw)

    def has_block(self, block: int) -> bool:
        return block in self.offsets

    def skyrim_header(self):
        # Skyrim and SSE use the same capsule/list format. A few of the
        # distributed PPB files retain the earlier Bethesda stream version.
        pos = self.raw.find(b"\n") + 1
        return (pos > 0 and self.bs_version in (83, 100) and
                self.raw.startswith(struct.pack("<IBI", 0x14020007, 1, 12), pos) and
                self.raw.startswith(struct.pack("<I", self.bs_version), pos + 13))

    def _unrelated_shape_match(self, i: int, block: int) -> bool:
        """Disambiguate a raw byte match only for known Skyrim block layouts."""
        start, size, kind = self.offsets[i], self.sizes[i], self.types[i]
        if not self.skyrim_header() or start + size > len(self.raw):
            return False
        if (kind, size) in (("bhkRagdollConstraint", 169), ("bhkLimitedHingeConstraint", 157)):
            # bhkConstraintCInfo links two entities. The motor-less payload has
            # only numeric joint data after the header, including unaligned matches.
            count, a, b = struct.unpack_from("<3I", self.raw, start)
            return (count == 2 and self.raw[start + size - 1] == 0
                    and all(self.has_block(j) and self.types[j] in ("bhkRigidBody", "bhkRigidBodyT")
                            for j in (a, b)))
        if kind == "bhkBlendController" and size == 30:
            # NiTimeController flags 12 followed by frequency 1.0 produce the
            # bytes of block ID 12. Both actual links must be well typed.
            nxt, _, _, _, _, _, target, _ = struct.unpack_from("<IH4fII", self.raw, start)
            return ((nxt == 0xFFFFFFFF or self.has_block(nxt) and
                     self.types[nxt] in ("NiTransformController", "bhkBlendController"))
                    and self.has_block(target) and self.types[target] in ("NiNode", "BSFadeNode"))
        if kind == "bhkListShape":
            children = self._list_children(i)
            return children is not None and block not in children
        return False

    def _list_children(self, block):
        """Skyrim list with optional per-child filters. Empty arrays are common in PPB."""
        if not self.has_block(block) or self.types[block] != "bhkListShape" or not self.skyrim_header():
            return None
        start, size = self.offsets[block], self.sizes[block]
        if size < 40 or start + size > len(self.raw):
            return None
        count, = struct.unpack_from("<I", self.raw, start)
        if not 1 <= count <= 256 or size < 36 + 4 * count:
            return None
        filters, = struct.unpack_from("<I", self.raw, start + 32 + 4 * count)
        if filters not in (0, count) or size != 36 + 4 * (count + filters):
            return None
        children = struct.unpack_from(f"<{count}I", self.raw, start + 4)
        return children if all(map(self.has_block, children)) else None

    def _exclusive(self, block, parent):
        """Disallow any second owner, including a possible unknown shape container."""
        token = struct.pack("<I", block)
        for i, kind in enumerate(self.types):
            if i in (parent, block) or not kind.startswith("bhk") or kind == "bhkCapsuleShape":
                continue
            start = self.offsets[i]
            if kind in ("bhkRigidBody", "bhkRigidBodyT", "bhkSimpleShapePhantom"):
                # bhkWorldObject.shape is the first word and the only shape link.
                if self.sizes[i] < 4 or self.raw.startswith(token, start):
                    return False
            elif self.raw.find(token, start, start + self.sizes[i]) != -1 and not self._unrelated_shape_match(i, block):
                return False
        return True

    def _attached(self, block, owner):
        return (self.has_block(owner) and self.types[owner] in ("bhkRigidBody", "bhkRigidBodyT")
                and self.sizes[owner] >= 4 and self.raw.startswith(struct.pack("<I", block), self.offsets[owner])
                and self._exclusive(block, owner))

    def _capsule(self, block):
        return (self.has_block(block) and self.types[block] == "bhkCapsuleShape"
                and self.sizes[block] == 48 and self.offsets[block] + 48 <= len(self.raw))

    def direct_capsule(self, block: int, owner: int) -> bool:
        return self._capsule(block) and self._attached(block, owner)

    def capsule_list(self, block: int, owner: int, children, edits) -> bool:
        """Check the exact ordered chain from the rigid body to each edited leaf."""
        return (self._list_children(block) == tuple(children) and len(set(children)) == len(children)
                and self._attached(block, owner) and all(map(self._capsule, children))
                and all(i in children and self._exclusive(i, block) for i in edits))

    def write_capsule(self, block, before, after, scale):
        """Patch requested scalar fields only, avoiding a unit conversion of sibling axes."""
        offset = self.offsets[block]
        if before.material != after.material:
            struct.pack_into("<I", self.raw, offset, int(after.material))
        if before.radius != after.radius:
            for field in (4, 28, 44):
                struct.pack_into("<f", self.raw, offset + field, float(after.radius) / scale)
        for pos, a, b in ((16, before.p1, after.p1), (32, before.p2, after.p2)):
            for axis, (old, new) in enumerate(zip(a, b)):
                if old != new:
                    struct.pack_into("<f", self.raw, offset + pos + 4 * axis, float(new) / scale)

    # ---- shared NiAVObject prefix and shape bounds --------------------------------------
    def transform_offset(self, block: int) -> int:
        """Start of an SSE NiAVObject's translation, rotation and uniform scale."""
        start = self.offsets[block]
        end = start + self.sizes[block]
        if start + self.SHAPE_HEAD > end or end > len(self.raw):
            raise ValueError(t("nodes.layout"))
        extra = struct.unpack_from("<I", self.raw, start + 4)[0]
        if start + self.SHAPE_HEAD + 4 * extra > end:
            raise ValueError(t("nodes.layout"))
        return start + 16 + 4 * extra

    def _bounds_offset(self, block: int) -> int:
        if block not in self.offsets:
            raise KeyError(t("model.noBlock", block=block, count=self.block_count))
        if self.types[block] not in self.SHAPE_TYPES:
            raise ValueError(t("model.notAShape", block=block, kind=self.types[block]))
        if self.bs_version < 100:
            raise ValueError(t("model.oldBethesda", version=self.bs_version))
        return self.transform_offset(block) + self.SHAPE_HEAD - 16

    def read_bounds(self, block: int) -> tuple[tuple[float, float, float], float]:
        """The centre and radius of the shape's bounding sphere, as they lie in the file."""
        off = self._bounds_offset(block)
        x, y, z, r = struct.unpack_from("<4f", self.raw, off)
        return (x, y, z), r

    def write_bounds(self, block: int, centre, radius: float) -> None:
        """A new bounding sphere for the shape - the same place, the same count of bytes."""
        off = self._bounds_offset(block)
        struct.pack_into("<4f", self.raw, off, float(centre[0]), float(centre[1]),
                         float(centre[2]), float(radius))

    def save(self, path) -> Path:
        from .environment import write_new_file
        return write_new_file(path, bytes(self.raw))
