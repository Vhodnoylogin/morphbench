#pragma once
#include "commands.hpp"
namespace mb {
nlohmann::json config_fields(const Input& input,bool xml);
std::string edit_config(const Input& input,bool xml,const nlohmann::json& job);
void validate_xml(const Input& input);
}
