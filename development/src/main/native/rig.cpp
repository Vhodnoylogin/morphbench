#include "rig.hpp"
#include "pack.hpp"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <stdexcept>

namespace mb::hkx {
namespace {
enum class Space { animation, rotation, mapping, inverse };
[[noreturn]] void invalid() { throw std::invalid_argument("Invalid skeleton or mapper"); }

Matrix transform(Bytes bytes, std::size_t offset, Space space) {
    const auto v = bytes.get<std::array<float,12>>(offset);
    double x = v[4], y = v[5], z = v[6], w = v[7];
    const auto n = x*x + y*y + z*z + w*w;
    if (!std::isfinite(n) || n <= 1e-12) invalid();
    if (space != Space::rotation || std::abs(n-1) > 1e-5) {
        const auto length = std::sqrt(n);
        x /= length; y /= length; z /= length; w /= length;
    }
    Matrix r{{
        {1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w), 0},
        {2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w), 0},
        {2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y), 0},
        {0,0,0,1}
    }};
    if (space == Space::rotation) return r;
    auto m = r;
    for (int i = 0; i < 3; ++i) {
        if (!std::isfinite(v[i]) || !std::isfinite(v[8+i]) || v[8+i] <= 0) invalid();
        for (int j = 0; j < 3; ++j) {
            if (space == Space::inverse) {
                m[i][j] = r[j][i] / v[8+i];
                m[i][3] -= m[i][j] * v[j];
            } else {
                // FSMP converts animation transforms to one uniform NiTransform scale.
                m[i][j] *= v[space == Space::animation ? 8 : 8+j];
                m[i][3] = v[i];
            }
        }
    }
    return m;
}

std::vector<Bone> skeleton(const Pack& pack, std::size_t at, std::vector<Matrix>* rotations) {
    const auto ptr = pack.ptr, stride = ptr+8, first = at+3*ptr;
    const auto [parents,n] = pack.array(first,2);
    const auto [names,bones] = pack.array(first+stride,2*ptr);
    const auto [poses,count] = pack.array(first+2*stride,48);
    if (!n || n != bones || n != count || n > 32768) invalid();
    std::vector<Bone> result;
    result.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
        const auto parent = pack.body.get<std::int16_t>(parents+2*i);
        if (parent < -1 || parent >= static_cast<int>(i)) invalid();
        auto name = pack.name(names+2*ptr*i);
        if (name.empty()) invalid();
        const auto offset = poses+48*i;
        auto local = transform(pack.body,offset,rotations ? Space::mapping : Space::animation);
        result.push_back({std::string(name), parent, local});
        if (rotations) {
            const auto rotation = transform(pack.body,offset,Space::rotation);
            auto world = rotation;
            if (parent >= 0) {
                const auto& p = rotations->at(parent);
                for (int row = 0; row < 3; ++row)
                    for (int col = 0; col < 3; ++col) {
                        world[row][col] = 0;
                        for (int k = 0; k < 3; ++k) world[row][col] += p[row][k]*rotation[k][col];
                    }
            }
            rotations->push_back(world);
        }
    }
    return result;
}
}

Rig read(std::span<const char> bytes) {
    Pack pack(bytes);
    const auto ptr = pack.ptr;
    const auto instances = pack.objects("hkaRagdollInstance");
    if (instances.empty()) invalid();
    auto target = [&](std::size_t instance) {return pack.object(instance + 2*ptr + 3*(ptr+8));};
    const auto rag = target(instances.front());
    for (auto entry : instances) if (target(entry) != rag) invalid();
    const auto ids = pack.objects("hkaSkeleton");
    std::size_t anim = SIZE_MAX, mapper = SIZE_MAX;
    bool inverse = true;
    for (auto entry : pack.objects("hkaSkeletonMapper")) {
        const auto a = pack.object(entry+16), b = pack.object(entry+16+ptr);
        if (a == b || (a != rag && b != rag)) continue;
        const auto other = a == rag ? b : a;
        if (anim != SIZE_MAX && anim != other) invalid();
        if (mapper == SIZE_MAX || (inverse && b == rag)) {
            anim = other;
            mapper = entry;
            inverse = a == rag;
        }
    }
    if (std::find(ids.begin(),ids.end(),anim) == ids.end() ||
        std::find(ids.begin(),ids.end(),rag) == ids.end()) invalid();
    Rig result;
    result.animation = skeleton(pack,anim,nullptr);
    result.ragdoll = skeleton(pack,rag,&result.ragdoll_rotations);
    const auto [pairs,n] = pack.array(mapper+16+ptr*2,64);
    for (std::size_t i = 0; i < n; ++i) {
        const auto pos = pairs + i*64;
        auto a = pack.body.get<std::int16_t>(pos), b = pack.body.get<std::int16_t>(pos+2);
        if (inverse) std::swap(a,b);
        if (a < 0 || b < 0 || std::size_t(a) >= result.animation.size() ||
            std::size_t(b) >= result.ragdoll.size()) invalid();
        auto offset = transform(pack.body,pos+16,inverse ? Space::inverse : Space::mapping);
        result.mappings.push_back({a,b,offset});
    }
    return result;
}
}
