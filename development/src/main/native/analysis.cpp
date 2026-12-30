#include "analysis.hpp"
#include <algorithm>
#include <cmath>
#include <numeric>
#include <stdexcept>

namespace mb {
Topology Topology::build(std::span<const Point> vertices, std::span<const Triangle> triangles) {
    if (vertices.size() > UINT32_MAX) throw std::length_error("Vertex limit exceeded");
    for (auto& vertex : vertices) for (auto v : vertex)
        if (!std::isfinite(v)) throw std::invalid_argument("Nonfinite vertex");
    Topology out;
    out.edges.reserve(3 * triangles.size());
    for (auto& triangle : triangles) for (int i = 0; i < 3; ++i) {
        auto a = triangle[i], b = triangle[(i+1)%3];
        if (a >= vertices.size() || b >= vertices.size()) throw std::out_of_range("Triangle index");
        if (a != b) out.edges.push_back({std::min(a,b), std::max(a,b)});
    }
    auto& edges = out.edges;
    std::sort(edges.begin(), edges.end());
    edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
    std::vector<std::uint32_t> ids(vertices.size());
    std::iota(ids.begin(), ids.end(), 0u);
    std::sort(ids.begin(), ids.end(), [&](auto a, auto b) {
        return vertices[a] == vertices[b] ? a < b : vertices[a] < vertices[b];
    });
    for (auto start = ids.begin(); start != ids.end();) {
        auto end = start + 1;
        while (end != ids.end() && vertices[*start] == vertices[*end]) ++end;
        if (end - start > 1) out.seams.emplace_back(start, end);
        start = end;
    }
    return out;
}

Analysis analyze(const Topology& topology, std::span<const Point> rest, std::span<const Point> moved) {
    if (rest.size() != moved.size()) throw std::invalid_argument("Unequal vertex counts");
    auto distance = [](std::span<const Point> v, std::uint32_t a, std::uint32_t b) {
        if (a >= v.size() || b >= v.size()) throw std::out_of_range("Invalid topology");
        float squared = 0;
        for (int i = 0; i < 3; ++i) {
            const float d = v[a][i] - v[b][i];
            squared += d*d;
        }
        if (!std::isfinite(squared)) throw std::overflow_error("Invalid edge length");
        return std::sqrt(squared);
    };
    Analysis result;
    result.edges.reserve(topology.edges.size());
    for (auto [a,b] : topology.edges) {
        const auto before = distance(rest,a,b), after = distance(moved,a,b);
        result.edges.push_back({a,b,before > 1e-5f ? std::abs(after/before - 1.f) : 0.f});
    }
    for (auto& group : topology.seams)
        for (auto i = group.begin(); i != group.end(); ++i)
            for (auto j = i + 1; j != group.end(); ++j)
                result.max_seam_gap = std::max(result.max_seam_gap, double(distance(moved,*i,*j)));
    return result;
}
}
