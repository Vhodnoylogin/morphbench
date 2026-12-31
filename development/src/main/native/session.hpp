#pragma once
#include <functional>
#include <stop_token>
#include "viewer.hpp"

namespace mb {
void serve(const std::filesystem::path&,const std::vector<Model>&,unsigned short,
           std::stop_token={},std::function<void(unsigned short)> ready={},
           const std::vector<std::filesystem::path>& packages={},const std::filesystem::path& store={});
int window(const std::filesystem::path& viewer,const std::filesystem::path& probe);
}
namespace mb { std::string skeleton_export(const Model&,const nlohmann::json&,const nlohmann::json&); }
