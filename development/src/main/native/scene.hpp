#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>

namespace mb {
nlohmann::json inspect_scene(const std::filesystem::path& path, bool weights, bool bodies=false);
}
