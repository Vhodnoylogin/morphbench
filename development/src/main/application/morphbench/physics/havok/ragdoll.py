r"""Where the game stands the bodies of a skeleton: the ragdoll bones of skeleton.hkx.

A body in skeleton.nif hangs on a node, and the obvious reading - the one this workbench made
until the game showed otherwise - is that the body stands where the node stands. The game does
not put it there. The ragdoll is a skeleton of its own, one bone per body, kept in
skeleton.hkx beside the .nif, and the animation drives it through a mapping between the two
skeletons (`hkaSkeletonMapper`). Every pair in that mapping carries a transform from the
ragdoll bone to the animation bone, `aFromB`, and a body stands at

    the node of its animation bone  x  aFromB

For most bones of a human skeleton the two frames coincide or nearly so. For the hands and the
feet they do not - 39 and 30 degrees on XP32's female skeleton, with a shift of a few units
along the spine besides - and on the werewolf the head is turned through a right angle. A
capsule fitted or drawn in the frame of the node shows up in the game turned and shifted by
exactly that much, and a picture drawn in that same frame cannot show it.

The container - sections, fixup tables, which object is of which class - is read by PyNifly
(`pyn.havok_packfile`, its reader of the Havok blobs of Fallout 4), so there is no second
reading of the format here. Nothing in PyNifly decodes the three classes this module needs,
so their fields are read here: the skeleton (names and animation reference pose), the mapper (the pairs
and their transforms) and the ragdoll instance (which skeleton is the ragdoll). They are laid
out as hk_2010.2.0-r1 lays them, the version every edition of Skyrim ships, and the offsets
are worked out from the size of a pointer. The 64-bit files of Special Edition and VR are
checked against the game. The 32-bit files of the original edition are checked against the
skeletons BodySlide ships for it (`res\skeleton_*_sk.hkx`): they read whole, and the ragdoll of
the female one equals that of XP32's 64-bit skeleton_female.hkx to the last digit.
"""
from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path

import numpy as np

from ...config import Config
from ...common.environment import file_exists
from ...common.i18n import t
from ...common.model import load_nifly
from .packfile import VERSION, _Layout, _Packfile

class RagdollMap:
    """The ragdoll of a skeleton, as much of it as the bodies need: for every bone of the
    animation that drives a ragdoll bone, where that ragdoll bone stands in the bone's frame.

    Keyed by the name of the animation bone - the name the node carries in skeleton.nif - so a
    body finds its frame by the node it hangs on. A bone missing here drives no ragdoll bone.
    """

    def __init__(self, path, offsets: dict[str, np.ndarray],
                 ragdoll_bones: dict[str, str] | None = None):
        self.path = Path(path)
        self.offsets = {name: np.asarray(m, dtype=np.float64).reshape(4, 4)
                        for name, m in offsets.items()}
        self.ragdoll_bones = dict(ragdoll_bones or {})
        self.source_sha256: str | None = None
        self.animation_pose: dict[str, np.ndarray] | None = None
        self.animation_parents: dict[str, str | None] | None = None
        self.ragdoll_rotations: dict[str, np.ndarray] | None = None

    @staticmethod
    def beside(skeleton) -> Path | None:
        """The .hkx of the same name in the skeleton's folder, matched with no regard to case;
        None when there is none. The folder is listed rather than asked about one name: under
        MO2 it is virtual, and a listing is what always sees its files."""
        skeleton = Path(skeleton)
        want = (skeleton.stem + ".hkx").lower()
        try:
            for name in os.listdir(skeleton.parent):
                if name.lower() == want:
                    return skeleton.parent / name
        except OSError:
            pass
        return None

    @classmethod
    def from_hkx(cls, path, cfg: Config | None = None) -> "RagdollMap":
        """Read the ragdoll out of a skeleton.hkx. Refuses with a sentence - ValueError - when
        the file is not a skeleton of this kind; FileNotFoundError when there is no file."""
        path = Path(path)
        if not file_exists(path):
            raise FileNotFoundError(t("ragdoll.noFile", file=path))
        load_nifly(cfg or Config())
        try:
            from pyn import havok_packfile as havok  # noqa: WPS433 - the library is external
        except ImportError:
            raise ValueError(t("ragdoll.noReader")) from None
        with open(path, "rb") as fh:
            pack = _Packfile(path, fh.read(), havok)
        ragdolls = [s for s in map(pack.ragdoll_skeleton, pack.objects("hkaRagdollInstance"))
                    if s is not None]
        if not ragdolls:
            raise ValueError(t("ragdoll.noRagdoll", file=path))
        ragdoll = ragdolls[0]
        mappers = [pack.mapper(rel) for rel in pack.objects("hkaSkeletonMapper")]
        # The mapper the game drives the ragdoll with has the animation for A and the ragdoll
        # for B, and its aFromB is the ragdoll bone in the frame of the animation bone. A file
        # with only the opposite mapper says the same thing inverted.
        candidates = [(a, pairs, False) for a, b, pairs in mappers if b == ragdoll and a not in (None, ragdoll)]
        candidates.extend((b, pairs, True) for a, b, pairs in mappers if a == ragdoll and b not in (None, ragdoll))
        if not candidates:
            raise ValueError(t("ragdoll.noMapper", file=path))
        anim, pairs, inverted = candidates[0]
        names = pack.bones(anim)
        rag_names = pack.bones(ragdoll)
        result = cls(path, *cls._pairs(path, pairs, names, rag_names, inverted))
        result.source_sha256 = hashlib.sha256(pack.data).hexdigest()
        if (len(set(ragdolls)) == 1 and {item[0] for item in candidates} == {anim}
                and {anim, ragdoll} <= set(pack.objects("hkaSkeleton"))):
            result.animation_pose, result.animation_parents = pack.reference_pose(anim, names)
            # Existing offset lookups retain their behaviour. Only an unambiguous
            # one-to-one mapper can identify both live bodies for PPB prediction.
            if (len(rag_names) <= 1024 and len(result.ragdoll_bones) == len(pairs)
                    and len(set(result.ragdoll_bones.values())) == len(pairs)):
                result.ragdoll_rotations, _ = pack.reference_pose(ragdoll, rag_names, rotations=True)
        return result

    @staticmethod
    def _pairs(path, pairs, anim: list[str], rag: list[str], inverted: bool):
        offsets, names = {}, {}
        for bone_a, bone_b, m in pairs:
            ai, ri = (bone_b, bone_a) if inverted else (bone_a, bone_b)
            if not (0 <= ai < len(anim) and 0 <= ri < len(rag)):
                raise ValueError(t("ragdoll.badPair", file=path, a=bone_a, b=bone_b))
            offsets[anim[ai]] = np.linalg.inv(m) if inverted else m
            names[anim[ai]] = rag[ri]
        return offsets, names

    # ---- questions --------------------------------------------------------------------
    def offset(self, bone: str) -> np.ndarray | None:
        """Where the ragdoll bone driven by this bone stands in the bone's frame; None when
        the bone drives none."""
        return self.offsets.get(bone)

    def departure(self, bone: str) -> dict | None:
        """How far the ragdoll bone departs from the node: the angle of the turn in degrees
        and the length of the shift in game units. None when the bone drives no ragdoll."""
        m = self.offsets.get(bone)
        if m is None:
            return None
        rot = m[:3, :3] / (np.cbrt(abs(np.linalg.det(m[:3, :3]))) or 1.0)
        cos = max(-1.0, min(1.0, (float(np.trace(rot)) - 1.0) / 2.0))
        return {"ragdollBone": self.ragdoll_bones.get(bone),
                "turn": round(math.degrees(math.acos(cos)), 1),
                "shift": round(float(np.linalg.norm(m[:3, 3])), 2)}

    def __len__(self) -> int:
        return len(self.offsets)

    def __repr__(self) -> str:
        return "RagdollMap(%r, bones=%d)" % (self.path.name, len(self.offsets))
