#pragma once
#include "addon.hpp"

namespace mb {
class AddonStore {
    using json=nlohmann::json;
    std::filesystem::path folder;
    json state;
    std::map<std::string,Addon> entries;
    void save(json next,const Input* archive=nullptr);
public:
    AddonStore(const std::filesystem::path&,const std::vector<std::filesystem::path>&);
    json list() const;
    json upload(std::string bytes,bool update);
    json toggle(const json& request);
    const Addon& enabled(const std::string& id) const;
};
}
