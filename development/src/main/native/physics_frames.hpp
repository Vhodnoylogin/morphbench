#pragma once
#include "commands.hpp"
namespace mb {
nlohmann::json skeleton_nodes(const nlohmann::json& scene);
nlohmann::json fsmp_joints(const Input& xml);
nlohmann::json havok(nlohmann::json scene,const Input* mapping);
nlohmann::json physics_frames(const nlohmann::json& scene,const Input& hkx,const nlohmann::json& joints,
    const nlohmann::json& mesh=nullptr,const std::filesystem::path& source={});
nlohmann::json contacts(const nlohmann::json& scene,const Input& txt,double weight);
}
