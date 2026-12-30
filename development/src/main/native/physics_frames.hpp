#pragma once
#include "commands.hpp"
namespace mb {
nlohmann::json fsmp_joints(const Input& xml);
nlohmann::json havok(nlohmann::json scene,const Input* mapping);
nlohmann::json physics_frames(const nlohmann::json& scene,const Input& hkx,const nlohmann::json& joints);
nlohmann::json contacts(const nlohmann::json& scene,const Input& txt,double weight);
}
