#pragma once
#include "files.hpp"
#include <nlohmann/json.hpp>
namespace mb {
struct Model;
nlohmann::json payload(const std::filesystem::path& assets,const Model& model);
void mesh_guides(nlohmann::json&,const nlohmann::json&);
std::string render_png(const std::filesystem::path&,const std::filesystem::path&,const nlohmann::json&);
void attach_slots(nlohmann::json&,const std::filesystem::path&,const std::filesystem::path&,const std::filesystem::path&);
struct Model {std::string name; std::filesystem::path nif,tri,skeleton,slots,hkx;};
std::vector<Model> catalog(const std::filesystem::path&,const std::filesystem::path&,const std::filesystem::path&);
std::string selected_name(std::string& path);
std::string viewer_html(const std::filesystem::path& assets,const nlohmann::json& data);
}
