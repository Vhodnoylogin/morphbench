#include "deform.hpp"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace mb {
std::vector<Point> deform(std::span<const Point> base, std::span<const Layer> layers) {
    std::vector<Point> result(base.begin(), base.end());
    std::vector<std::size_t> touched;
    std::size_t generation = 0;
    for (const auto& [field, amount] : layers) {
        if (!std::isfinite(amount)) throw std::invalid_argument("Nonfinite morph amount");
        if (amount == 0 || field.rows.empty()) continue;
        if (touched.empty()) touched.resize(base.size());
        ++generation;
        // Traverse backwards: the last row wins for repeated indices within one layer.
        for (auto it = field.rows.rbegin(); it != field.rows.rend(); ++it) {
            auto index = it->index;
            if (index >= base.size() || touched[index] == generation) continue;
            touched[index] = generation;
            for (int axis = 0; axis < 3; ++axis) {
                const float shift = it->xyz[axis] * amount;
                auto& v = result[index][axis];
                v += shift;
                if (!std::isfinite(v)) throw std::overflow_error("Nonfinite morph coordinate");
            }
        }
    }
    return result;
}

Difference compare(std::span<const Point> before, std::span<const Point> after) {
    if (before.size() != after.size()) throw std::invalid_argument("Unequal vertex counts");
    Difference diff;
    double maximum = 0, sum = 0;
    for (std::size_t i = 0; i < before.size(); ++i) {
        double squared = 0;
        for (int axis = 0; axis < 3; ++axis) {
            const double shift = double(after[i][axis]) - before[i][axis];
            squared += shift * shift;
        }
        if (!std::isfinite(squared)) throw std::invalid_argument("Nonfinite coordinate");
        diff.changed += squared > 0;
        sum += squared;
        maximum = std::max(maximum, squared);
    }
    diff.max_distance = std::sqrt(maximum);
    if (!before.empty()) diff.rms_distance = std::sqrt(sum / before.size());
    return diff;
}
}
