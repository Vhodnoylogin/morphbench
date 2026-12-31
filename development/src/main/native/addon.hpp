#pragma once
#include "files.hpp"
#include <map>
#include <nlohmann/json.hpp>

namespace mb {
struct Addon {
    nlohmann::json meta;
    std::map<std::string,std::string> files;
};
std::string asset_type(std::string name);
Addon read_addon(const Input& input);
}
