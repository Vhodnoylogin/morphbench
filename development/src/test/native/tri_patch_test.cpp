#include "tri_patch.hpp"
#include "analysis.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
void check(bool ok) {
    if (!ok) throw std::runtime_error("TRI patch check failed");
}
template<class F> void reject(F fn) {
    try { fn(); } catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("Unexpected success");
}
using Buffer = std::vector<char>;
template<class T> void add(Buffer& b, T value) {
    auto bytes = reinterpret_cast<const char*>(&value);
    b.insert(b.end(), bytes, bytes + sizeof(value));
}
Buffer face(short y) {
    Buffer data{'F','R','T','R','I','0','0','3'};
    add(data, std::array<unsigned, 14>{3,1,0,0,0,3,1,2});
    data.resize(64 + 12 * 3);
    add(data, std::array<unsigned, 3>{0,1,2});
    data.resize(data.size() + 8 * 3 + 12);
    for (auto key : {'A', 'B'}) {
        add(data, 2u);
        add(data, key);
        add(data, char{});
        add(data, 1e-6f);
        add(data, std::array<short, 9>{1, key == 'A' ? y : short(2), -3});
    }
    return data;
}
Buffer body(bool changed) {
    Buffer data{'P','I','R','T',1,0,1,'S',2,0};
    for (auto key : {'A', 'B'}) {
        add(data, char(1));
        add(data, key);
        add(data, .125f);
        add(data, short(changed ? 3 : 2));
        add(data, std::array<short, 8>{9,-1,2,short(changed ? -30 : 30),1,0,0,0});
        if (changed) add(data, std::array<short, 4>{3,1,0,0});
    }
    data.insert(data.end(), {'U','V',0,1,2});
    return data;
}
void fixtures() {
    const mb::Field field{"A", {{1,{2,0,0}}, {2,{100,0,0}}, {1,{0,3,4}}}, 1, 0, 3};
    const mb::Point base[]{{0,0,0},{10,11,12}};
    const mb::Layer layers[]{{field,0},{field,1},{field,-.5f}};
    auto moved = mb::deform(base, layers);
    check(moved[0] == base[0] && moved[1] == mb::Point{10,12.5f,14});
    auto diff = mb::compare(base, moved);
    check(diff.changed == 1 && diff.max_distance == 2.5);
    reject([&]{ mb::compare(base, {}); });
    const mb::Point rest[]{{0,0,0},{1,0,0},{1,0,0}};
    const mb::Point after[]{{0,0,0},{2,0,0},{3,0,0}};
    const mb::Triangle faces[]{{0,1,2},{2,1,0},{0,0,0}};
    auto topology = mb::Topology::build(rest, faces);
    auto analysis = mb::analyze(topology, rest, after);
    check(analysis.max_seam_gap == 1 && topology.seams.size() == 1);
    check(analysis.edges.size() == 3 && analysis.edges[0].strain == 1 &&
          analysis.edges[1].strain == 2 && analysis.edges[2].strain == 0);
    auto source = face(2);
    std::vector<mb::Edit> edits{{"", "A", 3, {{0, {1e-6f,-2e-6f,-3e-6f}}}}};
    check(mb::patch_tri(source, edits).data == face(-2));
    for (std::size_t n = 0; n < source.size(); ++n)
        reject([&]{ mb::read_face(std::span(source).first(n)); });
    auto stat = [](short y) {
        auto bytes = face(y);
        bytes[40] = bytes[44] = 1;
        bytes.insert(bytes.begin() + 100, 12, 0);
        bytes[102] = '\x80';
        bytes[103] = char(0x3f);
        add(bytes, 2u);
        add(bytes, 'A');
        add(bytes, char{});
        add(bytes, 1u);
        add(bytes, 2u);
        return bytes;
    };
    const auto partial = mb::read_face(stat(2));
    const auto& last = partial.fields.back();
    check(last.name == "A (mod)" && last.rows.size() == 1 && last.rows[0].index == 2 &&
          last.rows[0].xyz[0] == 1);
    check(mb::patch_tri(stat(2), edits).data == stat(-2));
    edits[0].vertices++;
    reject([&]{ mb::patch_tri(source, edits); });
    source = body(false);
    edits = {{"S", "A", 10, {{9, {-.125f,.25f,-3.75f}}, {3, {.128f,0,0}}}}};
    edits.push_back(edits.front());
    reject([&]{ mb::patch_tri(source, edits); });
    edits.back().morph = "B";
    const auto product = mb::patch_tri(source, edits);
    check(product.data == body(true) && product.max_error > .00299 && product.max_error < .00301);
    for (float v : {1e-7f, 1e6f, std::numeric_limits<float>::quiet_NaN()}) {
        edits.back().changes.back().xyz[0] = v;
        reject([&]{ mb::patch_tri(source, edits); });
    }
    check(source == body(false));
}
void real(const std::filesystem::path& path) {
    std::ifstream input(path, std::ios::binary);
    check(input.good());
    Buffer source(std::istreambuf_iterator<char>(input), {});
    const bool is_face = source.size() >= 8 && std::string_view(source.data(), 8) == "FRTRI003";
    auto decode = [is_face](const Buffer& bytes) {
        if (!is_face) return mb::read_trip(bytes);
        auto face_data = mb::read_face(bytes);
        return std::vector<mb::ShapeFields>{{"", std::move(face_data.fields)}};
    };
    auto shapes = decode(source);
    std::vector<mb::Edit> changes;
    for (const auto& shape : shapes) for (const auto& field : shape.fields) {
        if (field.rows.empty()) continue;
        auto row = field.rows.front();
        for (auto& v : row.xyz) v = 0;
        changes.push_back({shape.name, field.name, is_face ? field.count : 65536, {row}});
    }
    check(!changes.empty());
    auto edited = mb::patch_tri(source, changes);
    auto restored = decode(edited.data);
    std::size_t k = 0;
    for (std::size_t i = 0; i < shapes.size(); ++i)
        for (std::size_t j = 0; j < shapes[i].fields.size(); ++j) {
            auto& field = shapes[i].fields[j];
            if (field.rows.empty()) continue;
            check(restored.at(i).fields.at(j).rows.size() + 1 == field.rows.size());
            changes[k++].changes.front() = field.rows.front();
        }
    check(mb::patch_tri(edited.data, changes).data == source);
    std::cout << changes.size() << " fields restored byte for byte\n";
}
}
int wmain(int argc, wchar_t** argv) {
    fixtures();
    for (int i = 1; i < argc; ++i) real(argv[i]);
}
