#pragma once
#include <array>
#include <span>
#include <string>
#include <vector>

namespace mb::hkx {
using Matrix = std::array<std::array<double,4>,4>;
struct Bone {
    std::string name;
    int parent;
    Matrix local;
};
struct Mapping {
    int animation, ragdoll;
    Matrix offset;
};
struct Rig {
    std::vector<Bone> animation, ragdoll;
    std::vector<Matrix> ragdoll_rotations;
    std::vector<Mapping> mappings;
};
Rig read(std::span<const char> bytes);
}
