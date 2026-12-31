#pragma once
#include <nlohmann/json.hpp>
#include <string>

namespace mb {
bool ppb_key(std::string_view key);
std::string ppb_source(const nlohmann::json& scene,std::string_view node);
std::string fsmp_xml(const nlohmann::json& rows,const nlohmann::json& config);
nlohmann::json cbpc_files(const nlohmann::json& rows,const nlohmann::json& config);
}
