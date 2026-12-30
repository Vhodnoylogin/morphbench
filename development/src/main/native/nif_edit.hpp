#pragma once
#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace mb::patch {
using Id = std::uint32_t;
using Axis = std::array<std::optional<double>, 3>;
struct Capsule {
    Id body, leaf;
    std::vector<Id> children; // Empty for direct shapes, otherwise exact ordered children.
    Axis a{}, b{};
    std::optional<double> radius;
    std::optional<Id> material;
};
struct Node {
    Id block;
    std::string name;
    Axis translation{};
    std::array<double, 3> turnDegrees{};
    std::optional<double> scale;
};
// All distances are in game units. A failed edit never publishes partial bytes.
std::string edit(std::string bytes, double unitsPerHavok,
                 const std::vector<Capsule>& capsules, const std::vector<Node>& nodes);
}
