#pragma once
#include "files.hpp"
#include <nlohmann/json.hpp>
namespace mb {
nlohmann::json payload(const std::filesystem::path& assets,const std::filesystem::path& nif,const std::filesystem::path& tri);
std::string render_png(const std::filesystem::path&,const std::filesystem::path&,const nlohmann::json&);
void attach_slots(nlohmann::json&,const std::filesystem::path&,const std::filesystem::path&);
struct Model {std::string name; std::filesystem::path nif,tri,skeleton,slots;};
std::vector<Model> catalog(const std::filesystem::path&,const std::filesystem::path&,const std::filesystem::path&);
std::string selected_name(std::string& path);
void serve(const std::filesystem::path&,const std::vector<Model>&,unsigned short);
std::string viewer_html(const std::filesystem::path& assets,const nlohmann::json& data);
}
