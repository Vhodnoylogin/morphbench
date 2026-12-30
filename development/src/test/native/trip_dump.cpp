#include "analysis.hpp"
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
int deform_batch(const std::vector<mb::ShapeFields>& shapes) {
    static_assert(sizeof(mb::Point) == 12);
    if (_setmode(_fileno(stdin), _O_BINARY) == -1) return 2;
    for (const auto& shape : shapes) {
        label(shape.name);
        std::uint32_t n = 0;
        if (!std::cin.read(reinterpret_cast<char*>(&n), sizeof n) || n > 65536) return 2;
        std::vector<mb::Point> base(n);
        if (!std::cin.read(reinterpret_cast<char*>(base.data()), n * sizeof(mb::Point))) return 2;
        std::uint32_t count = 0;
        if (!std::cin.read(reinterpret_cast<char*>(&count), sizeof count) || count > 1000000) return 2;
        std::vector<mb::Triangle> faces(count);
        if (!std::cin.read(reinterpret_cast<char*>(faces.data()), count * sizeof(mb::Triangle))) return 2;
        auto topology = mb::Topology::build(base, faces);
        for (float amount : {0.f, 1.f, -.5f, .45f}) {
            std::vector<mb::Layer> layers;
            for (const auto& field : shape.fields) layers.push_back({field, amount});
            auto moved = mb::deform(base, layers);
            std::cout.write(reinterpret_cast<const char*>(moved.data()), n * sizeof(mb::Point));
            auto result = mb::analyze(topology, base, moved);
            emit(result.max_seam_gap);
            emit(static_cast<std::uint32_t>(result.edges.size()));
            for (const auto& edge : result.edges) {
                emit(edge.a);
                emit(edge.b);
                emit(edge.strain);
            }
        }
    }
    return std::cout.flush() ? 0 : 2;
}

int wmain(int argc, wchar_t** argv) {
    if ((argc < 2 || argc > 4) || _setmode(_fileno(stdout), _O_BINARY) == -1) return 2;
    std::ifstream stream(std::filesystem::path(argv[1]), std::ios::binary | std::ios::ate);
    if (!stream || stream.tellg() < 0) return 2;
    std::vector<char> bytes(static_cast<size_t>(stream.tellg()));
    if (!stream.seekg(0).read(bytes.data(), bytes.size())) return 2;
    try {
        std::vector<mb::ShapeFields> shapes;
        if (bytes.size() >= 8 && std::string_view(bytes.data(), 8) == "FRTRI003")
            shapes.push_back({"", mb::read_face(bytes, argc == 4 ? std::stof(argv[3]) : 0.f).fields});
        else shapes = mb::read_trip(bytes);
        if (argc >= 3 && std::wstring_view(argv[2]) == L"--deform") return deform_batch(shapes);
        for (const auto& shape : shapes) {
            for (const auto& field : shape.fields) {
                label(shape.name);
                label(field.name);
                emit(static_cast<std::uint32_t>(field.rows.size()));
                for (const auto& row : field.rows) {
                    emit(static_cast<std::uint16_t>(row.index));
                    for (auto v : row.xyz) emit(v);
                }
            }
        }
    } catch (const std::invalid_argument&) { return 1; }
    return std::cout.flush() ? 0 : 2;
}
