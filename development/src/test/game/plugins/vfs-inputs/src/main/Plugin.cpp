#include "AutotestPlugin.h"
#include "Files.h"

namespace {
// Fixed fixture paths only. The caller cannot supply a filename.
constexpr const char* assets[] = {
    R"(meshes\actors\character\character assets\malehands_0.nif)",
    R"(meshes\actors\character\character assets\malehands_1.nif)",
    R"(meshes\actors\character\character assets\skeleton.nif)",
    R"(meshes\actors\character\character assets\skeleton.hkx)",
    R"(meshes\actors\character\character assets female\skeleton_female.nif)",
    R"(meshes\actors\character\character assets female\skeleton_female.hkx)"
};
constexpr const char* settings[] = {
    R"(SKSE\Plugins\hdtSkinnedMeshConfigs\MorphBench\MBHand.xml)",
    R"(SKSE\Plugins\hdtSkinnedMeshConfigs\configs.json)",
    R"(SKSE\Plugins\CBPCollisionConfig.txt)",
    R"(SKSE\Plugins\CBPCMasterConfig.txt)",
    R"(SKSE\Plugins\CBPConfig.txt)",
    R"(SKSE\Plugins\CBPCSystem.ini)",
    R"(SKSE\Plugins\CBPCPlayerCollisionEventConfig.txt)"
};

// Use Skyrim's resource stream as well as the process's loose Data view.
// This is a fresh resolution. It does not inspect earlier cache entries.
mbvfs::Json resource(const char* name)
{
    RE::BSResourceNiBinaryStream stream(name);
    if (!stream.good() || !stream.stream)
        return mbvfs::error("resource_unavailable");
    const auto size = stream.stream->totalSize;
    if (!size || size > mbvfs::maxBytes)
        return mbvfs::error("size_rejected");
    std::vector<unsigned char> bytes(size);
    if (!stream.read(bytes.data(), size))
        return mbvfs::error("resource_read_failed");
    return mbvfs::digest(bytes);
}

struct Inputs {
    static const char* Read(mbvfs::Json& out)
    {
        const auto* player = RE::PlayerCharacter::GetSingleton();
        const auto* cell = player ? player->GetParentCell() : nullptr;
        if (!cell || !cell->IsAttached()) return "cell_unavailable";
        wchar_t exe[1024]{};
        auto n = GetModuleFileNameW(nullptr, exe, std::size(exe));
        if (!n || n >= std::size(exe)) return "game_path_unavailable";
        const auto data = std::filesystem::path(exe).parent_path() / L"Data";
        out["playerCell"] = cell->GetFormID();
        out["gamePid"] = GetCurrentProcessId();
        auto& rows = out["files"] = mbvfs::Json::array();
        for (auto path : assets)
            rows.push_back({{"path", path}, {"loose", mbvfs::loose(data / path)}, {"resource", resource(path)}});
        for (auto path : settings)
            rows.push_back({{"path", path}, {"loose", mbvfs::loose(data / path)}});
        return nullptr;
    }
};
} // namespace

AUTOTEST_PLUGIN(Inputs)
