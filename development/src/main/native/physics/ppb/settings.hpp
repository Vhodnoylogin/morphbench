#pragma once
#include <nlohmann/json.hpp>

namespace mb {
// Resolve only the configured switches. No inference about live actor ownership.
class PpbSettings {
public:
    static nlohmann::json resolve(const nlohmann::json& tuningControls,
                                 const nlohmann::json& settings,
                                 const nlohmann::json& choices);
private:
    using Json=nlohmann::json;
    Json controls=Json::object(), values=Json::object(), notes=Json::array();
    void tune(const Json& records);
    void apply_ini(const std::string& filename,const Json& text,bool choice);
    Json result(bool hasSettings);
};
}
