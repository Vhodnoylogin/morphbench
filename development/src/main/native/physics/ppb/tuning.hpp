#pragma once
#include <nlohmann/json.hpp>
#include <string_view>
#include <optional>

namespace mb {
inline constexpr std::pair<std::string_view,double> ppb_defaults[]={
    {"capMirrorL",1},{"capMirrorComputedTol",0.05},{"capAutoFit",0},{"pelvisFollow",2},
    {"bodyFollowThighTop",1},{"bodyFollowWaist",1},{"bodyFollowShoulder",1},
    {"rigWorld",0},{"rigWorldRoom",0},{"pcwOthers",0},{"pcwCreatures",0},{"rigWorldPlayerBody",0}
};
struct PpbKey {
    std::string_view slot,parameter;
    size_t index;
    bool paired;
};
std::optional<PpbKey> ppb_key(std::string_view);
struct Assignment {
    std::string_view key;
    std::optional<PpbKey> capsule;
    std::optional<double> value;
    size_t line,begin,end;
};
std::vector<Assignment> ppb_scan(std::string_view text);
std::string ppb_source(const nlohmann::json& scene,std::string_view node);
void ppb_document(nlohmann::json& doc);
}
