#pragma once
#include "files.hpp"
#include <nlohmann/json.hpp>

namespace mb {
nlohmann::json inspect_rig(const Input&);
nlohmann::json inspect_tri(const Input&);
std::string apply_edits(Input input, const nlohmann::json& request, bool nif);
}
