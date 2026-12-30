#pragma once
#include <array>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace mb {
struct Delta {
    std::uint16_t index;
    std::array<float, 3> xyz;
};
struct Field {
    std::string name;
    std::vector<Delta> rows;
};
struct ShapeFields {
    std::string name;
    std::vector<Field> fields;
};
// Reads the XYZ prefix only. The trailing UV section remains independent.
std::vector<ShapeFields> read_trip(std::span<const char> bytes);
}
