#pragma once
#include "trip.hpp"

namespace mb {
using Point = std::array<float, 3>;
struct Layer {
    const Field& field;
    float amount;
};
struct Difference {
    std::size_t changed = 0;
    double max_distance = 0;
    double rms_distance = 0;
};
std::vector<Point> deform(std::span<const Point> base, std::span<const Layer> layers);
Difference compare(std::span<const Point> before, std::span<const Point> after);
}
