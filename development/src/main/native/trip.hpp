#pragma once
#include <array>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace mb {
struct Delta {
    std::uint32_t index;
    std::array<float, 3> xyz;
};
struct Field {
    std::string name;
    std::vector<Delta> rows;
    float scale;
    std::size_t offset;
    std::uint32_t count;
};
struct ShapeFields {
    std::string name;
    std::vector<Field> fields;
};
struct Face {
    std::uint32_t vertices;
    std::vector<std::array<std::uint32_t, 3>> triangles;
    std::vector<Field> fields;
};
// Complete FRTRI003 difference morphs only. No conversion of the stat morph tail.
Face read_face(std::span<const char> bytes, float epsilon = 0);
// Reads the XYZ prefix only. The trailing UV section remains independent.
std::vector<ShapeFields> read_trip(std::span<const char> bytes);
}
