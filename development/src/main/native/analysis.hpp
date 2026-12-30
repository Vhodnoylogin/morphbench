#pragma once
#include "deform.hpp"

namespace mb {
using Triangle = std::array<std::uint32_t, 3>;
struct EdgeChange {
    std::uint32_t a, b;
    float strain;
};
struct Topology {
    std::vector<std::array<std::uint32_t, 2>> edges;
    std::vector<std::vector<std::uint32_t>> seams;
    static Topology build(std::span<const Point> vertices, std::span<const Triangle> triangles);
};
struct Analysis {
    std::vector<EdgeChange> edges;
    double max_seam_gap = 0;
};
Analysis analyze(const Topology&, std::span<const Point> rest, std::span<const Point> moved);
}
