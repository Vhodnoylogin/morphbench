#include "commands.hpp"
#include "scene.hpp"
#include <iostream>

namespace {
int usage() {
    std::cerr << "usage: Morphbench scene file.nif [--weights] [--out new.json]\n"
                 "       Morphbench rig|tri input [--out new.json]\n"
                 "       Morphbench edit-nif|edit-tri input request.json --out new-file\n";
    return 2;
}
}

int wmain(int argc, wchar_t** argv) {
    if (argc < 3) return usage();
    const std::wstring_view cmd(argv[1]);
    try {
        if (cmd == L"edit-nif" || cmd == L"edit-tri") {
            if (argc!=6 || std::wstring_view(argv[4])!=L"--out" || !*argv[5]) return usage();
            auto request=nlohmann::json::parse(mb::read_input(argv[3]).bytes);
            auto result=mb::apply_edits(mb::read_input(argv[2]),request,cmd==L"edit-nif");
            mb::write_new(argv[5],result);
            return 0;
        }
        if (cmd!=L"scene" && cmd!=L"rig" && cmd!=L"tri") return usage();
        bool weights = false;
        std::filesystem::path out;
        for (int i = 3; i < argc; ++i) {
            std::wstring_view arg = argv[i];
            if (arg == L"--weights" && !weights && cmd==L"scene") weights = true;
            else if (arg == L"--out" && out.empty() && i+1 < argc && *argv[i+1]) out = argv[++i];
            else return usage();
        }
        auto result=cmd==L"scene" ? mb::inspect_scene(argv[2], weights)
                   : cmd==L"rig" ? mb::inspect_rig(mb::read_input(argv[2]))
                                  : mb::inspect_tri(mb::read_input(argv[2]));
        auto report = result.dump() + "\n";
        if (!out.empty()) mb::write_new(out, report);
        else std::cout << report;
        return std::cout ? 0 : 1;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
