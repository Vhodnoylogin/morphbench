#pragma once
#include <array>
#include <cstddef>
#include <cstring>
#include <span>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace mb::hkx {
struct Bytes {
    std::span<const char> data;
    template<class T> T get(std::size_t offset) const {
        T value;
        std::memcpy(&value, slice(offset, sizeof value).data.data(), sizeof value);
        return value;
    }
    std::string_view text(std::size_t offset) const;
    Bytes slice(std::size_t offset, std::size_t length) const;
};
class Pack {
    std::unordered_map<std::size_t,std::size_t> local, global;
    std::unordered_map<std::string_view,std::vector<std::size_t>> classes;
public:
    Bytes body;
    std::size_t ptr;
    explicit Pack(std::span<const char> source);
    std::span<const std::size_t> objects(std::string_view name) const;
    std::size_t object(std::size_t field) const;
    std::string_view name(std::size_t field) const;
    std::pair<std::size_t,std::size_t> array(std::size_t field, std::size_t stride) const;
};
}
