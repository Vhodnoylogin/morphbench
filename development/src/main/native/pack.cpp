#include "pack.hpp"
#include <algorithm>
#include <cstring>
#include <stdexcept>
#include <cstdint>

namespace mb::hkx {
namespace {
[[noreturn]] void invalid() { throw std::invalid_argument("Invalid HKX packfile"); }
using u32 = std::uint32_t;
struct Section {
    Bytes bytes;
    std::array<u32,6> limits;
    Section(Bytes file, std::size_t header) {
        auto start = file.get<u32>(header+20);
        limits = file.get<decltype(limits)>(header+24);
        if (!std::is_sorted(limits.begin(), limits.end())) invalid();
        bytes = file.slice(start, limits.back());
    }
    Bytes table(int i) const { return bytes.slice(limits[i], limits[i+1]-limits[i]); }
};
}

Bytes Bytes::slice(std::size_t offset, std::size_t length) const {
    if (offset > data.size() || length > data.size()-offset) invalid();
    return {data.subspan(offset,length)};
}
std::string_view Bytes::text(std::size_t offset) const {
    if (offset >= data.size()) invalid();
    std::string_view tail(data.data()+offset,data.size()-offset);
    auto n = tail.find('\0');
    if (n == tail.npos) invalid();
    return tail.substr(0,n);
}

Pack::Pack(std::span<const char> source) {
    Bytes file{source};
    if (file.get<u32>(0) != 0x57e0e057 || file.get<u32>(4) != 0x10c0c010 ||
        !file.text(40).starts_with("hk_2010.") || file.get<u32>(20) != 3) invalid();
    ptr = file.get<unsigned char>(16);
    if ((ptr != 4 && ptr != 8) || file.get<unsigned char>(17) != 1) invalid();
    std::size_t first = 64;
    if (file.text(first) != "__classnames__") first = 80;
    if (file.text(first) != "__classnames__" || file.text(first+48) != "__types__" ||
        file.text(first+96) != "__data__") invalid();
    Section names(file, first), data(file, first+96);
    body = data.bytes.slice(0,data.limits[0]);
    for (int kind = 0; kind < 3; ++kind) {
        const auto table = data.table(kind);
        const std::size_t width = kind ? 12 : 8;
        for (std::size_t pos = 0; pos < table.data.size(); pos += width) {
            const auto from = table.get<u32>(pos);
            if (from == UINT32_MAX) continue;
            if (from >= body.data.size()) invalid();
            const auto to = table.get<u32>(pos + width - 4);
            if (kind == 2) {
                if (table.get<u32>(pos+4) != 0) invalid();
                classes[names.bytes.text(to)].push_back(from);
            } else {
                if (kind == 1 && table.get<u32>(pos+4) != 2) continue;
                if (to >= body.data.size() || !(kind ? global : local).emplace(from,to).second) invalid();
            }
        }
    }
    for (auto& [type, items] : classes) std::sort(items.begin(), items.end());
}

std::span<const std::size_t> Pack::objects(std::string_view type) const {
    auto it = classes.find(type);
    if (it == classes.end()) return {};
    return it->second;
}
std::size_t Pack::object(std::size_t field) const {
    auto it = global.find(field);
    if (it == global.end()) invalid();
    return it->second;
}
std::string_view Pack::name(std::size_t field) const {
    auto it = local.find(field);
    if (it == local.end()) invalid();
    return body.text(it->second);
}
std::pair<std::size_t,std::size_t> Pack::array(std::size_t field, std::size_t stride) const {
    const auto n = body.get<u32>(field+ptr) & 0x3fffffffu;
    if (!n) return {};
    auto it = local.find(field);
    if (it == local.end() || !stride || n > (body.data.size()-it->second)/stride) invalid();
    return {it->second,n};
}
}
