#pragma once
#include "files.hpp"
#include <nlohmann/json.hpp>
namespace mb {
nlohmann::json payload(const std::filesystem::path& assets,const std::filesystem::path& nif,const std::filesystem::path& tri);
std::string render_png(const std::filesystem::path&,const std::filesystem::path&,const nlohmann::json&);
std::string viewer_html(const std::filesystem::path& assets,const nlohmann::json& data);
}
