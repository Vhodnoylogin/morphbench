#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>

namespace nifly { class NifFile; }
namespace mb {
nlohmann::json describe_graph(nifly::NifFile&);
nlohmann::json file_visibility(nifly::NifFile& file);
nlohmann::json inspect_scene(const std::filesystem::path& path, bool weights, bool bodies=false);
}
