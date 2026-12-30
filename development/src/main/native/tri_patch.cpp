#include "tri_patch.hpp"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <map>
#include <stdexcept>

namespace mb {
namespace {
template<class T> void write(std::vector<char>& data, std::size_t offset, T value) {
    std::memcpy(data.data() + offset, &value, sizeof value);
}

void apply(Patch& result, const Field& field, const Edit& edit, bool body) {
    if (field.scale <= 0 || !edit.vertices || edit.changes.empty())
        throw std::invalid_argument("Missing TRI edit, vertices or positive scale");
    std::map<std::uint32_t, const Delta*> pending;
    for (const auto& row : edit.changes) {
        if (row.index >= edit.vertices || (body && row.index > UINT16_MAX) ||
            !pending.emplace(row.index, &row).second)
            throw std::invalid_argument("Invalid TRI edit index");
    }
    auto& data = result.data;
    auto encode = [&](std::size_t offset, const Delta& row) {
        for (auto component : row.xyz) {
            const float integer = std::nearbyint(component / field.scale);
            if (!std::isfinite(integer) || integer < -32768 || integer > 32767 ||
                (integer == 0 && component != 0))
                throw std::invalid_argument("Value cannot be represented on original TRI grid");
            write(data, offset, static_cast<std::int16_t>(integer));
            offset += 2;
            result.max_error = std::max(result.max_error,
                std::abs(static_cast<double>(integer * field.scale) - component));
        }
    };
    if (!body) {
        if (edit.vertices != field.count) throw std::invalid_argument("Face vertex count mismatch");
        for (const auto& [i, row] : pending) encode(field.offset + 6ull * i, *row);
        return;
    }
    std::vector<bool> seen(std::min(edit.vertices, 65536u));
    auto pos = field.offset;
    for (std::uint32_t i = 0; i < field.count; ++i, pos += 8) {
        std::uint16_t id;
        std::memcpy(&id, data.data() + pos, 2);
        if (id >= seen.size() || seen[id]) throw std::invalid_argument("Invalid source TRI index");
        seen[id] = true;
        if (auto it = pending.find(id); it != pending.end()) {
            encode(pos + 2, *it->second);
            pending.erase(it);
        }
    }
    std::erase_if(pending, [](auto& pair) { return pair.second->xyz == std::array<float, 3>{}; });
    if (pending.empty()) return;
    if (field.count + pending.size() > UINT16_MAX) throw std::invalid_argument("Too many TRIP rows");
    data.insert(data.begin() + pos, 8 * pending.size(), 0);
    write(data, field.offset - 2, static_cast<std::uint16_t>(field.count + pending.size()));
    for (const auto& [i, row] : pending) {
        write(data, pos, static_cast<std::uint16_t>(i));
        encode(pos + 2, *row);
        pos += 8;
    }
}
}

Patch patch_tri(std::span<const char> source, std::span<const Edit> edits) {
    const bool face = source.size() >= 8 && std::string_view(source.data(), 8) == "FRTRI003";
    std::vector<ShapeFields> shapes;
    if (face) shapes.push_back({"", read_face(source).fields});
    else shapes = read_trip(source);
    // Grow records from right to left so offsets into the original stay valid.
    std::map<std::size_t, std::pair<const Field*, const Edit*>, std::greater<>> records;
    for (const auto& edit : edits) {
        const Field* match = nullptr;
        for (const auto& shape : shapes) if (shape.name == edit.shape)
            for (const auto& field : shape.fields) if (field.name == edit.morph) match = &field;
        if (!match || !records.emplace(match->offset, std::make_pair(match, &edit)).second)
            throw std::invalid_argument("Unknown or repeated TRI field");
    }
    Patch result{{source.begin(), source.end()}};
    for (const auto& [offset, record] : records)
        apply(result, *record.first, *record.second, !face);
    if (std::equal(source.begin(), source.end(), result.data.begin(), result.data.end()))
        throw std::invalid_argument("TRI unchanged");
    return result;
}
}
