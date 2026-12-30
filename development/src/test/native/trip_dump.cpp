#include "trip.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <fcntl.h>
#include <io.h>

void emit(auto value) {
    std::cout.write(reinterpret_cast<const char*>(&value), sizeof value);
}
void label(const std::string& text) {
    emit(static_cast<std::uint32_t>(text.size()));
    std::cout << text;
}
int wmain(int argc, wchar_t** argv) {
    if (argc != 2 || _setmode(_fileno(stdout), _O_BINARY) == -1) return 2;
    std::ifstream stream(std::filesystem::path(argv[1]), std::ios::binary | std::ios::ate);
    if (!stream || stream.tellg() < 0) return 2;
    std::vector<char> bytes(static_cast<size_t>(stream.tellg()));
    if (!stream.seekg(0).read(bytes.data(), bytes.size())) return 2;
    try {
        for (const auto& shape : mb::read_trip(bytes)) {
            for (const auto& field : shape.fields) {
                label(shape.name);
                label(field.name);
                emit(static_cast<std::uint32_t>(field.rows.size()));
                for (const auto& row : field.rows) {
                    emit(row.index);
                    for (auto v : row.xyz) emit(v);
                }
            }
        }
    } catch (const std::invalid_argument&) { return 1; }
    return std::cout.flush() ? 0 : 2;
}
