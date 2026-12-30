#include "trip.hpp"
#include <bit>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <stdexcept>
#include <string_view>
#include <unordered_set>
#include <windows.h>

namespace mb {
namespace {
[[noreturn]] void invalid() { throw std::invalid_argument("Invalid TRI XYZ data"); }

std::string decode(std::string_view text, bool legacy = false) {
    if (text.empty() || text.find('\0') != text.npos) invalid();
    if (!legacy && MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(),
                            static_cast<int>(text.size()), nullptr, 0)) return std::string(text);
    // Legacy BodySlide names use ISO-8859-15.
    std::string result;
    for (unsigned char c : text) {
        constexpr std::string_view changed = "\xA4\xA6\xA8\xB4\xB8\xBC\xBD\xBE";
        const auto i = changed.find(static_cast<char>(c));
        unsigned point = i == changed.npos ? c : U"€ŠšŽžŒœŸ"[i];
        if (point < 128) result += static_cast<char>(point);
        else {
            if (point >= 2048) result += static_cast<char>(0xe0 | (point >> 12));
            result += static_cast<char>((point >= 2048 ? 0x80 : 0xc0) | ((point >> 6) & 63));
            result += static_cast<char>(0x80 | (point & 63));
        }
    }
    return result;
}

struct Reader {
    std::span<const char> data;
    template<class T> T take() {
        static_assert(std::endian::native == std::endian::little);
        if (data.size() < sizeof(T)) invalid();
        T value;
        std::memcpy(&value, data.data(), sizeof value);
        data = data.subspan(sizeof value);
        return value;
    }
    std::string name(std::unordered_set<std::string>& seen) {
        auto n = take<std::uint8_t>();
        if (n > data.size()) invalid();
        auto value = decode({data.data(), n});
        data = data.subspan(n);
        if (!seen.insert(value).second) invalid();
        return value;
    }
    void skip(std::size_t n) {
        if (n > data.size()) invalid();
        data = data.subspan(n);
    }
    Field field(std::string name, std::size_t size, std::uint32_t vertices = 0) {
        const auto scale = take<float>();
        const auto n = vertices ? vertices : take<std::uint16_t>();
        if (!std::isfinite(scale) || data.size() / (vertices ? 6 : 8) < n) invalid();
        Field field{std::move(name), {}, scale, size - data.size(), n};
        field.rows.reserve(n);
        for (std::uint32_t i = 0; i < n; ++i) {
            Delta row{vertices ? i : take<std::uint16_t>(), {}};
            bool nonzero = false;
            for (auto& component : row.xyz) {
                component = take<std::int16_t>() * scale;
                if (!std::isfinite(component)) invalid();
                nonzero |= component != 0;
            }
            if (nonzero) field.rows.push_back(row);
        }
        return field;
    }
};
}

std::vector<ShapeFields> read_trip(std::span<const char> bytes) {
    Reader reader{bytes};
    auto magic = reader.take<std::uint32_t>();
    if (magic != 0x54524950 && magic != 0x54524900) invalid();
    std::vector<ShapeFields> result;
    std::unordered_set<std::string> shapes;
    for (auto count = reader.take<std::uint16_t>(); count; --count) {
        ShapeFields shape{reader.name(shapes), {}};
        std::unordered_set<std::string> names;
        for (auto n = reader.take<std::uint16_t>(); n; --n)
            shape.fields.push_back(reader.field(reader.name(names), bytes.size()));
        result.push_back(std::move(shape));
    }
    return result;
}

Face read_face(std::span<const char> bytes, float epsilon) {
    if (!std::isfinite(epsilon) || epsilon < 0) invalid();
    Reader reader{bytes};
    if (bytes.size() < 64 || std::string_view(bytes.data(), 8) != "FRTRI003") invalid();
    reader.skip(8);
    const auto h = reader.take<std::array<std::uint32_t, 14>>();
    const std::size_t n = h[0], faces = h[1];
    if (!n || h[2] || h[3] || h[4] || h[5] != n || h[6] != 1 ||
        h[10] || h[11] || h[12] || h[13]) invalid();
    Face face;
    Reader basis = reader;
    reader.skip(12 * n);
    Reader extra = reader;
    reader.skip(12ull * h[9]);
    if (faces > reader.data.size() / 12) invalid();
    face.triangles.reserve(faces);
    for (std::size_t i = 0; i < faces; ++i) {
        auto triangle = reader.take<std::array<std::uint32_t, 3>>();
        for (auto index : triangle) if (index >= n) invalid();
        face.triangles.push_back(triangle);
    }
    reader.skip(8 * n + 12 * faces);
    face.vertices = h[0];
    std::unordered_set<std::string> names;
    auto label = [&]() {
        const auto length = reader.take<std::uint32_t>();
        if (length < 2 || length > reader.data.size() || reader.data[length - 1]) invalid();
        auto name = decode({reader.data.data(), length - 1}, true);
        reader.skip(length);
        return name;
    };
    auto append = [&](Field field) {
        if (!names.insert(field.name).second) invalid();
        if (epsilon > 0) std::erase_if(field.rows, [epsilon](const auto& row) {
            auto [x, y, z] = row.xyz;
            return std::sqrt(x*x + y*y + z*z) <= epsilon;
        });
        face.fields.push_back(std::move(field));
    };
    for (auto count = h[7]; count; --count)
        append(reader.field(label(), bytes.size(), h[0]));
    // Stat morph coordinates are absolute, stored in a shared pool before topology.
    auto remaining = h[9];
    for (auto count = h[8]; count; --count) {
        auto name = label();
        const auto size = reader.take<std::uint32_t>();
        if (size > remaining || size > n || size > reader.data.size() / 4) invalid();
        if (!size) continue;
        remaining -= size;
        while (names.contains(name)) name += " (mod)";
        Field stat{std::move(name), {}, 0, 0, size};
        std::unordered_set<std::uint32_t> used;
        for (std::uint32_t i = 0; i < size; ++i) {
            const auto index = reader.take<std::uint32_t>();
            if (index >= n || !used.insert(index).second) invalid();
            auto source = basis;
            source.skip(12ull * index);
            Delta row{index, {}};
            bool changed = false;
            for (float& v : row.xyz) {
                v = extra.take<float>() - source.take<float>();
                if (!std::isfinite(v)) invalid();
                changed |= v != 0;
            }
            if (changed) stat.rows.push_back(row);
        }
        std::sort(stat.rows.begin(), stat.rows.end(), [](auto& a, auto& b) { return a.index < b.index; });
        append(std::move(stat));
    }
    return face;
}
}
