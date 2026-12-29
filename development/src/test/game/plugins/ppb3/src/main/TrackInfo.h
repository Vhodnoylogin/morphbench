#pragma once
// The SDK type for PPB 3's Hkb::TRACK_POSE has byte offsets from Tracks.
#include <RE/H/hkbGeneratorOutput.h>
#include <cstddef>
#include <cmath>
#include <cstring>

namespace ppb_test {
using Output = RE::hkbGeneratorOutput;
using Master = Output::TrackMasterHeader;
using Header = Output::TrackHeader;
constexpr auto poseIndex = static_cast<int>(Output::StandardTracks::kPose);
static_assert(sizeof(Master) == 16 && sizeof(Header) == 16 && poseIndex == 2);

inline bool dense(const Master& m, const Header& h, int expected) noexcept
{
    return expected > 0 && expected <= 1024 && m.numTracks > poseIndex && m.numTracks <= 256 &&
           m.numBytes >= 16 * (m.numTracks + 1) && m.numBytes <= 1048576 &&
           h.numData > 0 && h.numData <= expected && h.capacity == expected && h.elementSizeBytes == 48 &&
           h.type == Output::TrackType::kQsTransform && static_cast<int>(h.flags) == 0 &&
           h.dataOffset >= 16 * (m.numTracks + 1) && h.dataOffset % 16 == 0 &&
           h.dataOffset + h.capacity * h.elementSizeBytes <= m.numBytes &&
           std::isfinite(h.onFraction) && h.onFraction > 0.f;
}

// At a lower animation LOD the dense channel is a prefix (e.g. 98/126).
// The capacity tail is not pose data, even when its bytes are readable.
inline bool present(const Header& h, int index) noexcept
{
    return index >= 0 && index < h.numData;
}

inline const std::byte* pose(const Output* output, int n, Master& m, Header& h) noexcept
{
    if (!output || !output->tracks) return nullptr;
    m = output->tracks->masterHeader;
    if (m.numTracks <= poseIndex || m.numBytes < 64) return nullptr;
    const auto* block = reinterpret_cast<const std::byte*>(output->tracks);
    std::memcpy(&h, block + sizeof(Master) + poseIndex * sizeof(Header), sizeof(h));
    return dense(m, h, n) ? block + h.dataOffset : nullptr;
}
}
