class _Layout:
    """Offsets of the fields read here, for one size of pointer.

    A packfile is the objects as they lay in the memory of the machine that wrote it, so a
    32-bit and a 64-bit file of one version differ only by the width of a pointer and the
    padding that follows from it.
    """

    def __init__(self, ptr: int):
        self.ptr = ptr
        ref = 2 * ptr                                  # hkReferencedObject: vtable, two counters
        arr = ptr + 8                                  # hkArray: data, size, capacity and flags
        self.skeleton_bones = ref + ptr + arr          # past m_name and m_parentIndices
        self.skeleton_parents = self.skeleton_bones - arr
        self.skeleton_pose = self.skeleton_bones + arr
        self.bone_size = 2 * ptr                       # hkaBone: m_name and a bool, padded
        # hkaSkeletonMapperData holds an hkQsTransform and so starts on 16 bytes whatever the
        # width of a pointer: m_skeletonA, m_skeletonB, m_simpleMappings.
        self.mapper_a = 16
        self.mapper_b = 16 + ptr
        self.mapper_simple = 16 + 2 * ptr
        self.simple_size = 64                          # boneA, boneB, padding, aFromBTransform
        self.simple_transform = 16
        # hkaRagdollInstance: m_rigidBodies, m_constraints, m_boneToRigidBodyMap, m_skeleton.
        self.ragdoll_skeleton = ref + 3 * arr
