#pragma once
#include "trip.hpp"

namespace mb {
struct Edit {
    std::string shape; // Empty for a single anonymous face
    std::string morph;
    std::uint32_t vertices;
    std::vector<Delta> changes; // Replace listed XYZ values, preserve all other rows
};
struct Patch {
    std::vector<char> data;
    double max_error = 0;
};
Patch patch_tri(std::span<const char> source, std::span<const Edit> edits);
}
