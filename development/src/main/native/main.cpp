#include "scene.hpp"
#include "files.hpp"
#include <iostream>

namespace {
int usage() {
    std::cerr << "usage: Morphbench scene file.nif [--weights] [--out new.json]\n";
    return 2;
}
}

int wmain(int argc, wchar_t** argv) {
    if (argc < 3 || std::wstring_view(argv[1]) != L"scene") return usage();
    try {
        bool weights = false;
        std::filesystem::path out;
        for (int i = 3; i < argc; ++i) {
            std::wstring_view arg = argv[i];
            if (arg == L"--weights" && !weights) weights = true;
            else if (arg == L"--out" && out.empty() && i+1 < argc && *argv[i+1]) out = argv[++i];
            else return usage();
        }
        auto report = mb::inspect_scene(argv[2], weights).dump() + "\n";
        if (!out.empty()) mb::write_new(out, report);
        else std::cout << report;
        return std::cout ? 0 : 1;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
