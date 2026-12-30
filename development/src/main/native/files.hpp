#pragma once
#include <filesystem>
#include <string>

namespace mb {
struct Input {
    std::string bytes, sha256;
};
Input read_input(const std::filesystem::path& path);
bool inside_mo2();
void write_new(const std::filesystem::path& path, std::string_view bytes);
}
