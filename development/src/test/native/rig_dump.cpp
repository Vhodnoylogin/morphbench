#include "rig.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <nlohmann/json.hpp>

int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    std::ifstream in(std::filesystem::path(argv[1]), std::ios::binary);
    if (!in) return 2;
    std::vector<char> bytes(std::istreambuf_iterator<char>(in), {});
    try {
        auto rig = mb::hkx::read(bytes);
        nlohmann::json result;
        for (const auto& b : rig.animation) {
            result["animation_pose"][b.name] = b.local;
            auto& parent = result["animation_parents"][b.name];
            if (b.parent >= 0) parent = rig.animation[b.parent].name;
        }
        for (const auto& p : rig.mappings) {
            const auto& name = rig.animation[p.animation].name;
            result["offsets"][name] = p.offset;
            result["ragdoll_bones"][name] = rig.ragdoll[p.ragdoll].name;
        }
        for (std::size_t i=0; i<rig.ragdoll.size(); ++i)
            result["ragdoll_rotations"][rig.ragdoll[i].name] = rig.ragdoll_rotations[i];
        std::cout << result.dump();
    } catch (const std::exception& e) {
        std::cerr << e.what();
        return 1;
    }
}
