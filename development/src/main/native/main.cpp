#include "scene.hpp"
#include <iostream>

int wmain(int argc, wchar_t** argv) {
    if ((argc != 3 && argc != 4) || std::wstring_view(argv[1]) != L"scene" ||
        (argc == 4 && std::wstring_view(argv[3]) != L"--weights")) {
        std::cerr << "usage: Morphbench scene file.nif [--weights]\n";
        return 2;
    }
    try {
        std::cout << mb::inspect_scene(argv[2], argc == 4).dump() << '\n';
        return std::cout ? 0 : 1;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
