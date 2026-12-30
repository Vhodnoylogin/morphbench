#include "trip.hpp"
#include <bit>
#include <cmath>
#include <cstring>
#include <stdexcept>
#include <string_view>
#include <unordered_set>
#include <windows.h>

namespace mb {
namespace {
[[noreturn]] void invalid() { throw std::invalid_argument("Invalid TRIP XYZ data"); }

std::string decode(std::string_view text) {
    if (text.empty() || text.find('\0') != text.npos) invalid();
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(),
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
    std::vector<Delta> rows() {
        const float scale = take<float>();
        auto n = take<std::uint16_t>();
        if (!std::isfinite(scale) || data.size() / 8 < n) invalid();
        std::vector<Delta> result;
        result.reserve(n);
        for (; n; --n) {
            Delta row{take<std::uint16_t>(), {}};
            bool nonzero = false;
            for (auto& component : row.xyz) {
                component = take<std::int16_t>() * scale;
                if (!std::isfinite(component)) invalid();
                nonzero |= component != 0;
            }
            if (nonzero) result.push_back(row);
        }
        return result;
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
            shape.fields.push_back({reader.name(names), reader.rows()});
        result.push_back(std::move(shape));
    }
    return result;
}
}
