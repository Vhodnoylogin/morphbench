#pragma once
#include "commands.hpp"
namespace mb {
nlohmann::json config_fields(const Input& input,bool xml,bool ppb=false);
std::string edit_config(const Input& input,bool xml,const nlohmann::json& job,bool ppb=false);
nlohmann::json import_document(const nlohmann::json&);
void validate_xml(const Input& input);
}
