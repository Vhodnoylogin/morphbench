"""Single numbers edited in place inside a NIF file - where PyNifly cannot write them.

The only place in the tool that touches the bytes of a NIF, and it is deliberately tiny.
Parsing the format stays PyNifly's job: what is read here is the header, and only for the
addresses of the blocks. The header lists the length of every block one after another, so
the offset of any one of them comes out of addition, with nothing understood about what is
inside it.

What it is for: writing the bounding sphere of a shape through PyNifly's setter raises no
error and quietly changes nothing. The sphere is a field of fixed size inside the block of
the shape, so the file is copied byte for byte and the numbers are overwritten where they
lie: no block length, no string table and no reference moves. Direct, uniquely owned
capsules use the same strategy to preserve the eight bytes omitted by the native writer.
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

    def _unrelated_shape_match(self, i: int, block: int) -> bool:
        """Disambiguate a raw byte match only for known SSE/VR block layouts."""
        start, size, kind = self.offsets[i], self.sizes[i], self.types[i]
        if self.bs_version != 100 or start + size > len(self.raw):
            return False
        if (kind, size) in (("bhkRagdollConstraint", 169), ("bhkLimitedHingeConstraint", 157)):
            # bhkConstraintCInfo links two entities. The motor-less payload has
            # only numeric joint data after the header, including unaligned matches.
            count, a, b = struct.unpack_from("<3I", self.raw, start)
            return (count == 2 and self.raw[start + size - 1] == 0
                    and all(self.has_block(j) and self.types[j] in ("bhkRigidBody", "bhkRigidBodyT")
                            for j in (a, b)))
        if kind == "bhkListShape" and size >= 44:
            # Sub-shape references precede the material, two 12-byte properties
            # and a counted array of 4-byte filters. Only the first array links shapes.
            count, = struct.unpack_from("<I", self.raw, start)
            if 1 <= count <= 256 and size == 36 + 8 * count:
                filters, = struct.unpack_from("<I", self.raw, start + 32 + 4 * count)
                children = struct.unpack_from(f"<{count}I", self.raw, start + 4)
                return filters == count and block not in children and all(map(self.has_block, children))
        return False

    def direct_capsule(self, block: int, owner: int) -> bool:
        """Check direct shape links, conservatively rejecting possible container links."""
        rigid = ("bhkRigidBody", "bhkRigidBodyT")
        if (not self.has_block(block) or self.types[block] != "bhkCapsuleShape"
                or self.sizes[block] != 48 or not self.has_block(owner)
                or self.types[owner] not in rigid or self.sizes[owner] < 4):
            return False
        token = struct.pack("<I", block)
        if not self.raw.startswith(token, self.offsets[owner]):
            return False
        for i, kind in enumerate(self.types):
            if i == owner or not kind.startswith("bhk") or kind == "bhkCapsuleShape":
                continue
            start = self.offsets[i]
            if kind in rigid:
                # bhkWorldObject.shape is the first word and the only shape link.
                if self.sizes[i] < 4 or self.raw.startswith(token, start):
                    return False
            elif self.raw.find(token, start, start + self.sizes[i]) != -1 and not self._unrelated_shape_match(i, block):
                return False
        return True

    def write_capsule(self, block, props):
        """Only for a checked direct capsule. Keep opaque bytes 8..15 intact."""
        offset = self.offsets[block]
        struct.pack_into("<If", self.raw, offset, props.bhkMaterial, props.bhkRadius)
        struct.pack_into("<8f", self.raw, offset + 16, *props.point1, props.radius1,
                         *props.point2, props.radius2)

    # ---- the bounding sphere of a shape -----------------------------------------------
    def _bounds_offset(self, block: int) -> int:
        if block not in self.offsets:
            raise KeyError(t("model.noBlock", block=block, count=self.block_count))
        if self.types[block] not in self.SHAPE_TYPES:
            raise ValueError(t("model.notAShape", block=block, kind=self.types[block]))
        if self.bs_version < 100:
            raise ValueError(t("model.oldBethesda", version=self.bs_version))
        off = self.offsets[block]
        extra = struct.unpack_from("<I", self.raw, off + 4)[0]
        return off + self.SHAPE_HEAD + 4 * extra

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
