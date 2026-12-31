#pragma once
#include <nlohmann/json.hpp>
#include <string_view>
#include <optional>

namespace mb {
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
void ppb_document(nlohmann::json& doc);
}
